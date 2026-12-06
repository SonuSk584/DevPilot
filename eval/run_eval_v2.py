"""DevPilot evaluation harness (v2: resumable, quota-aware).

Runs a fixed set of tasks (eval/tasks.json) against a RUNNING DevPilot backend,
auto-approves at the human step, and reports pass rate and coder attempts.

Success definition (put this in the README so the number is credible):
  * task expects a PR    -> run status "completed" AND a pull request URL exists
  * task expects BLOCKER -> planner stops with a "BLOCKER:" plan (no PR)

Results accumulate in eval/results.json. A task that could not be evaluated
because of a Groq rate limit is "not evaluated", NOT a failure, and is retried
by --resume. The free Groq tier allows about 200,000 tokens per day, so a full
run usually needs more than one day.

Setup
  1. Start the backend:   uvicorn app.main:app --reload --reload-dir app
  2. Sign in once in the browser, copy the `dp_session` cookie value.
  3. export EVAL_SESSION_COOKIE=<value>
     export EVAL_REPO_URL=https://github.com/<you>/<demo-repo>

Usage
  python eval/run_eval.py                       run every task (overwrites old rows)
  python eval/run_eval.py --resume              run only tasks without a conclusive result
  python eval/run_eval.py --only readme-usage   run one task
"""
import argparse
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

API = os.getenv("EVAL_API", "http://localhost:8000/api/v1")
COOKIE = os.getenv("EVAL_SESSION_COOKIE", "")
REPO_URL = os.getenv("EVAL_REPO_URL", "")
HERE = Path(__file__).resolve().parent

PAUSE_BETWEEN_TASKS = 45      # seconds, keeps the per-minute limit happy
RATE_LIMIT_WAIT = 65          # seconds before retrying after a per-minute 413/429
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
        return "rate_limited" if "rate limited" in error.lower() or "daily token" in error.lower() else "error"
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


def is_daily_limit(error):
    return bool(error) and "daily token" in error.lower()


def run_task(client, task):
    started = time.time()
    for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
        result, error, coder_runs = run_once(client, task["task"])
        outcome = classify(result, error)
        if outcome != "rate_limited" or is_daily_limit(error) or attempt == MAX_RATE_LIMIT_RETRIES:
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
        "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


# ---------- results store ----------

def needs_run(row):
    """True when a task has no conclusive result yet."""
    if row is None:
        return True
    if row["outcome"] == "rate_limited":
        return True
    return row["outcome"] == "error" and not row.get("coder_runs")


def load_rows():
    path = HERE / "results.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {r["id"]: r for r in data.get("rows", [])}
    except (json.JSONDecodeError, KeyError):
        return {}


def ordered(rows_by_id, tasks):
    return [rows_by_id[t["id"]] for t in tasks if t["id"] in rows_by_id]


# ---------- report ----------

def by_difficulty(pr_rows):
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


def summarize(rows, total_tasks=None):
    """Counts only conclusive rows. Rate-limited rows are 'not evaluated'."""
    evaluated = [r for r in rows if r["outcome"] != "rate_limited"]
    pr_rows = [r for r in evaluated if r["expect"] == "pr"]
    blocker_rows = [r for r in evaluated if r["expect"] == "blocker"]
    pr_ok = [r for r in pr_rows if r["success"]]
    attempts = [r["coder_runs"] for r in pr_ok if r["coder_runs"]]
    total = total_tasks if total_tasks is not None else len(rows)
    return {
        "tasks_total": total,
        "tasks_evaluated": len(evaluated),
        "not_evaluated": total - len(evaluated),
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
        "| Tasks evaluated | Reached approved PR | Median coder attempts | Blocker detected |",
        "|---|---|---|---|",
        f"| {summary['tasks_evaluated']}/{summary['tasks_total']} "
        f"| {summary['reached_pr']}/{summary['pr_tasks']} ({pct}%) "
        f"| {med} | {summary['blocked_correctly']}/{summary['blocker_tasks']} |",
        "",
    ]
    if summary["not_evaluated"]:
        lines += [f"{summary['not_evaluated']} task(s) not evaluated yet (rate limited or not run).", ""]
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
        mark = "PASS" if r["success"] else ("SKIPPED" if r["outcome"] == "rate_limited" else "FAIL")
        lines.append(f"| {r['id']} | {r.get('difficulty', 'n/a')} | {mark} ({r['outcome']}) "
                     f"| {r['coder_runs']} | {r['seconds']} |")
    return "\n".join(lines)


def save(rows_by_id, tasks):
    rows = ordered(rows_by_id, tasks)
    summary = summarize(rows, total_tasks=len(tasks))
    (HERE / "results.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    table = markdown(summary, rows)
    (HERE / "RESULTS.md").write_text(table + "\n", encoding="utf-8")
    return table


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--only", help="run a single task id")
    ap.add_argument("--resume", action="store_true",
                    help="skip tasks that already have a conclusive result")
    args = ap.parse_args()

    if not COOKIE or not REPO_URL:
        sys.exit("Set EVAL_SESSION_COOKIE and EVAL_REPO_URL first (see the top of this file).")
    if "YOUR_USERNAME" in REPO_URL or "<" in REPO_URL:
        sys.exit(f"EVAL_REPO_URL still contains a placeholder: {REPO_URL}")

    all_tasks = json.loads((HERE / "tasks.json").read_text(encoding="utf-8"))
    rows_by_id = load_rows()

    todo = all_tasks
    if args.only:
        todo = [t for t in all_tasks if t["id"] == args.only]
        if not todo:
            sys.exit(f"No task with id {args.only!r}")
    elif args.resume:
        todo = [t for t in all_tasks if needs_run(rows_by_id.get(t["id"]))]
        print(f"{len(all_tasks) - len(todo)} task(s) already done, {len(todo)} to run.")
        if not todo:
            print(save(rows_by_id, all_tasks))
            return

    quick_fails = 0
    stopped_early = None
    with httpx.Client(cookies={"dp_session": COOKIE}, timeout=httpx.Timeout(900, connect=10)) as client:
        for i, task in enumerate(todo, 1):
            print(f"[{i}/{len(todo)}] {task['id']} ...")
            row = run_task(client, task)
            print(f"   {'PASS' if row['success'] else 'FAIL'}: {row['outcome']} "
                  f"({row['coder_runs']} coder runs, {row['seconds']}s)")
            if not row["success"]:
                print(f"   reason: {row['detail']}")

            if row["outcome"] == "rate_limited":
                # Not a real result: keep any earlier conclusive row, stop the run.
                old = rows_by_id.get(task["id"])
                if old is None or old["outcome"] == "rate_limited":
                    rows_by_id[task["id"]] = row
                stopped_early = ("The Groq token limit was reached. Wait for it to recover "
                                 "(the daily limit refills gradually), then run with --resume.")
                save(rows_by_id, all_tasks)
                break

            rows_by_id[task["id"]] = row
            save(rows_by_id, all_tasks)

            quick_fails = quick_fails + 1 if (row["outcome"] == "error" and row["coder_runs"] == 0) else 0
            if quick_fails >= 2:
                stopped_early = "Two setup errors in a row. Fix the cause above, then rerun with --resume."
                break
            if i < len(todo):
                time.sleep(PAUSE_BETWEEN_TASKS)

    print("\n" + save(rows_by_id, all_tasks))
    if stopped_early:
        print("\nSTOPPED: " + stopped_early)


if __name__ == "__main__":
    main()