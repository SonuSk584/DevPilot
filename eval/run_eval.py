"""DevPilot evaluation harness.

Runs a fixed set of tasks (eval/tasks.json) against a RUNNING DevPilot backend,
auto-approves at the human step, and reports:

    Ran N fixed tasks, X reached an approved PR, median Y coder attempts.

Success definition (put this in the README so the number is credible):
  * task expects a PR   -> run status "completed" AND a pull request URL exists
  * task expects BLOCKER -> planner stops with a "BLOCKER:" plan (no PR)

Setup
  1. Start the backend:   uvicorn app.main:app --reload --reload-dir app
  2. Sign in once in the browser, copy the `dp_session` cookie value
     (DevTools -> Application -> Cookies).
  3. export EVAL_SESSION_COOKIE=<value>
     export EVAL_REPO_URL=https://github.com/<you>/devpilot-demo
  4. python eval/run_eval.py            (all tasks)
     python eval/run_eval.py --only readme-usage   (one task)

Groq's free tier is rate limited, so the runner sleeps between tasks and
retries a task after a pause when the backend reports a 413/429.
"""
import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

import httpx

API = os.getenv("EVAL_API", "http://localhost:8000/api/v1")
COOKIE = os.getenv("EVAL_SESSION_COOKIE", "")
REPO_URL = os.getenv("EVAL_REPO_URL", "")
HERE = Path(__file__).resolve().parent

PAUSE_BETWEEN_TASKS = 45      # seconds, keeps the free tier happy
RATE_LIMIT_WAIT = 65          # seconds before retrying after a 413/429
MAX_RATE_LIMIT_RETRIES = 2


# ---------- SSE parsing ----------

def iter_sse(lines):
    """Yield (event, data_dict) from an iterable of SSE text lines."""
    event, data = "message", []
    for line in lines:
        if line == "":
            if data:
                try:
                    yield event, json.loads("\n".join(data))
                except json.JSONDecodeError:
                    pass
            event, data = "message", []
        elif line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data.append(line[5:].lstrip())


def consume(events):
    """Reduce an SSE event stream to (final_result, error_detail, coder_runs)."""
    result, error, coder_runs = None, None, 0
    for event, data in events:
        if event == "stage" and data.get("node") == "coder":
            coder_runs += 1
        elif event == "result":
            result = data
        elif event == "error":
            error = data.get("detail", "unknown error")
    return result, error, coder_runs


# ---------- one task ----------

def classify(result, error):
    """Turn a final payload into a short outcome label."""
    if error:
        return "rate_limited" if "rate limited" in error.lower() else "error"
    if result is None:
        return "no_result"
    status = result.get("status")
    if status == "completed":
        if (result.get("pull_request") or {}).get("url"):
            return "pr_opened"
        return "publish_failed" if result.get("publish_error") else "completed_no_pr"
    if status == "stopped" and str(result.get("message", "")).strip().upper().startswith("BLOCKER:"):
        return "blocked"
    return status or "unknown"


def post_stream(client, path, body):
    with client.stream("POST", f"{API}{path}", json=body) as resp:
        if resp.status_code != 200:
            return None, f"HTTP {resp.status_code}", 0
        return consume(iter_sse(resp.iter_lines()))


def run_once(client, task_text):
    result, error, coder_runs = post_stream(
        client, "/github/run/stream", {"repo_url": REPO_URL, "task": task_text}
    )
    if result and result.get("status") == "awaiting_human_approval":
        thread_id = result["thread_id"]
        result, error, more = post_stream(
            client, f"/github/run/{thread_id}/approval/stream",
            {"decision": "approve", "feedback": ""},
        )
        coder_runs += more
    return result, error, coder_runs


def run_task(client, task):
    started = time.time()
    for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
        result, error, coder_runs = run_once(client, task["task"])
        outcome = classify(result, error)
        if outcome != "rate_limited" or attempt == MAX_RATE_LIMIT_RETRIES:
            break
        print(f"   rate limited, waiting {RATE_LIMIT_WAIT}s then retrying...")
        time.sleep(RATE_LIMIT_WAIT)
    expected = task.get("expect", "pr")
    success = outcome == ("pr_opened" if expected == "pr" else "blocked")
    return {
        "id": task["id"],
        "difficulty": task.get("difficulty", "n/a"),
        "expect": expected,
        "outcome": outcome,
        "success": success,
        "coder_runs": coder_runs,
        "pr_url": ((result or {}).get("pull_request") or {}).get("url"),
        "detail": error or (result or {}).get("publish_error") or (result or {}).get("message", ""),
        "seconds": round(time.time() - started),
    }


# ---------- report ----------

def by_difficulty(pr_rows):
    """Pass rate and median attempts per difficulty level (PR tasks only)."""
    out = {}
    for level in ("easy", "medium", "hard"):
        group = [r for r in pr_rows if r.get("difficulty") == level]
        if not group:
            continue
        ok = [r for r in group if r["success"]]
        attempts = [r["coder_runs"] for r in ok if r["coder_runs"]]
        out[level] = {
            "passed": len(ok),
            "total": len(group),
            "median_attempts": statistics.median(attempts) if attempts else None,
        }
    return out


def summarize(rows):
    pr_rows = [r for r in rows if r["expect"] == "pr"]
    blocker_rows = [r for r in rows if r["expect"] == "blocker"]
    pr_ok = [r for r in pr_rows if r["success"]]
    attempts = [r["coder_runs"] for r in pr_ok if r["coder_runs"]]
    return {
        "tasks_run": len(rows),
        "pr_tasks": len(pr_rows),
        "reached_pr": len(pr_ok),
        "median_attempts": statistics.median(attempts) if attempts else None,
        "blocker_tasks": len(blocker_rows),
        "blocked_correctly": sum(r["success"] for r in blocker_rows),
        "by_difficulty": by_difficulty(pr_rows),
    }


def markdown(summary, rows):
    med = summary["median_attempts"]
    med = "n/a" if med is None else f"{med:g}"
    pct = round(100 * summary["reached_pr"] / summary["pr_tasks"]) if summary["pr_tasks"] else 0
    lines = [
        "| Tasks run | Reached approved PR | Median coder attempts | Blocker detected |",
        "|---|---|---|---|",
        f"| {summary['tasks_run']} | {summary['reached_pr']}/{summary['pr_tasks']} ({pct}%) "
        f"| {med} | {summary['blocked_correctly']}/{summary['blocker_tasks']} |",
        "",
    ]
    if summary.get("by_difficulty"):
        lines += ["| Difficulty | Passed | Median coder attempts |", "|---|---|---|"]
        for level, d in summary["by_difficulty"].items():
            m = "n/a" if d["median_attempts"] is None else f"{d['median_attempts']:g}"
            lines.append(f"| {level} | {d['passed']}/{d['total']} | {m} |")
        lines.append("")
    lines += [
        "| Task | Difficulty | Outcome | Coder attempts | Time (s) |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        mark = "PASS" if r["success"] else "FAIL"
        lines.append(f"| {r['id']} | {r.get('difficulty', 'n/a')} | {mark} ({r['outcome']}) "
                     f"| {r['coder_runs']} | {r['seconds']} |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--only", help="run a single task id")
    args = ap.parse_args()

    if not COOKIE or not REPO_URL:
        sys.exit("Set EVAL_SESSION_COOKIE and EVAL_REPO_URL first (see the top of this file).")

    tasks = json.loads((HERE / "tasks.json").read_text(encoding="utf-8"))
    if args.only:
        tasks = [t for t in tasks if t["id"] == args.only]
        if not tasks:
            sys.exit(f"No task with id {args.only!r}")

    rows = []
    with httpx.Client(cookies={"dp_session": COOKIE}, timeout=httpx.Timeout(900, connect=10)) as client:
        for i, task in enumerate(tasks, 1):
            print(f"[{i}/{len(tasks)}] {task['id']} ...")
            row = run_task(client, task)
            rows.append(row)
            print(f"   {'PASS' if row['success'] else 'FAIL'}: {row['outcome']} "
                  f"({row['coder_runs']} coder runs, {row['seconds']}s)")
            if not row["success"]:
                print(f"   reason: {row['detail']}")
            if i < len(tasks):
                time.sleep(PAUSE_BETWEEN_TASKS)

    summary = summarize(rows)
    (HERE / "results.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    table = markdown(summary, rows)
    (HERE / "RESULTS.md").write_text(table + "\n", encoding="utf-8")
    print("\n" + table)


if __name__ == "__main__":
    main()