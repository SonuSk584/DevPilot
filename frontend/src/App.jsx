import { useEffect, useRef, useState } from "react";
import { streamRun } from "./api";

const STAGES = [
  { id: "plan", label: "Plan" },
  { id: "analyze", label: "Analyze" },
  { id: "code", label: "Code" },
  { id: "test", label: "Test" },
  { id: "review", label: "Review" },
  { id: "approve", label: "Approve" },
];

const QUIPS = {
  plan: ["Reading your task twice…", "Drawing a plan on a napkin…", "Asking the repo some questions…"],
  analyze: ["Squinting at your code…", "Counting your imports…", "Mapping where changes belong…"],
  code: ["Typing very fast, very carefully…", "Negotiating with the linter…", "Writing code, then rereading it…"],
  test: ["Running tests in a tiny sandbox…", "Poking the endpoints…", "Hoping for green…"],
  review: ["A second pair of eyes is looking…", "Checking the diff line by line…", "Being picky, on purpose…"],
  approve: ["Waiting on you."],
};

// A node update arrives when it FINISHES, so map it to the stage that starts next.
const NEXT = {
  planner: "analyze",
  repository_analyst: "code",
  patch_engine: "test",
  diff_manager: "test",
  code_executor: "review",
  reviewer: "approve",
};
const RETRY = new Set(["attempt_recorder", "retry_intelligence", "repository_reindex"]);

const NAMES = {
  setup: "Workspace", planner_mcp: "Planner research", planner: "Planner",
  repository_analyst_mcp: "Analyst research", repository_analyst: "Analyst",
  coder_mcp: "Coder research", coder: "Coder", mcp_tool_executor: "Tools",
  patch_engine: "Patch", diff_manager: "Diff", code_executor: "Tests",
  reviewer_mcp: "Reviewer research", reviewer: "Reviewer",
  attempt_recorder: "Retry", retry_intelligence: "Retry analysis",
  repository_reindex: "Re-index", human_approval: "Approval",
};

const fmt = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

const inputCls =
  "w-full rounded-xl border border-line bg-panel px-3.5 py-3 text-[15px] text-fg " +
  "placeholder:text-muted/70 focus:border-accent focus:outline-none disabled:opacity-60";
const primaryBtn =
  "rounded-xl bg-accent px-5 py-2.5 font-semibold text-[#07121c] transition " +
  "hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-45";
const ghostBtn =
  "rounded-xl border border-line px-5 py-2.5 font-semibold text-fg transition " +
  "hover:bg-panel disabled:cursor-not-allowed disabled:opacity-45";

function Pipeline({ stage, retries }) {
  const active = STAGES.findIndex((s) => s.id === stage);
  return (
    <div className="mt-9 flex flex-wrap items-center gap-2">
      {STAGES.map((s, i) => {
        const done = i < active;
        const current = i === active;
        return (
          <div key={s.id} className="flex min-w-20 flex-1 items-center gap-2">
            <span
              className={[
                "size-2.5 shrink-0 rounded-full",
                done
                  ? "bg-ok"
                  : current
                  ? "bg-accent animate-pulse-ring motion-reduce:animate-none"
                  : "bg-line",
              ].join(" ")}
            />
            <span className={done ? "text-fg" : current ? "text-accent" : "text-muted"}>
              {s.label}
            </span>
            {i < STAGES.length - 1 && <span className="h-px flex-1 bg-line" />}
          </div>
        );
      })}
      {retries > 0 && <span className="ml-2 text-sm text-warn">↻ retry {retries}</span>}
    </div>
  );
}

function Waiting({ stage, elapsed }) {
  const [i, setI] = useState(0);
  useEffect(() => {
    setI(0);
    const t = setInterval(() => setI((n) => n + 1), 3200);
    return () => clearInterval(t);
  }, [stage]);
  const quips = QUIPS[stage] ?? QUIPS.plan;

  return (
    <div className="pt-10 text-center">
      <div className="inline-flex h-9 items-end gap-1.5">
        {[0, 1, 2, 3].map((n) => (
          <i
            key={n}
            className="w-2 rounded-sm bg-accent animate-bars motion-reduce:animate-none"
            style={{ animationDelay: `${n * 0.12}s`, height: 8 }}
          />
        ))}
      </div>
      <p key={i} className="mt-3.5 text-[17px] animate-fade-up motion-reduce:animate-none">
        {quips[i % quips.length]}
      </p>
      <p className="mt-0.5 text-[13px] tabular-nums text-muted">{fmt(elapsed)} elapsed</p>
    </div>
  );
}

function LivePanel({ live }) {
  const ref = useRef(null);
  useEffect(() => {
    if (ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [live]);

  return (
    <div className="mt-6 rounded-xl border border-line bg-panel p-3">
      <div className="mb-2 flex items-center gap-2 text-xs text-muted">
        <span className="size-2 rounded-full bg-accent animate-pulse-ring motion-reduce:animate-none" />
        {live.node ? `${NAMES[live.node] ?? live.node} · live` : "Waiting for the next agent…"}
      </div>
      <div
        ref={ref}
        className="h-40 overflow-y-auto whitespace-pre-wrap break-words font-mono text-[12.5px] leading-5"
      >
        {live.think && <p className="mb-2 italic text-muted">{live.think}</p>}
        {live.out && <p className="text-fg/90">{live.out}</p>}
      </div>
    </div>
  );
}

function ActivityLog({ log }) {
  return (
    <div className="mt-6 max-h-56 overflow-y-auto rounded-xl border border-line bg-panel p-3 font-mono text-[12.5px]">
      {[...log].reverse().map((e, i) => (
        <div key={log.length - i} className="flex gap-3 py-0.5 animate-fade-up motion-reduce:animate-none">
          <span className="w-10 shrink-0 text-muted tabular-nums">{fmt(e.t)}</span>
          <span className="w-36 shrink-0 text-accent">{NAMES[e.node] ?? e.node}</span>
          <span className="text-fg/80">{e.detail || "done"}</span>
        </div>
      ))}
    </div>
  );
}

function Diff({ text }) {
  return (
    <pre className="overflow-x-auto rounded-xl border border-line bg-[#0a0c0f] py-3 font-mono text-[12.5px] leading-6">
      {(text || "No changes.").split("\n").map((line, i) => {
        const add = line.startsWith("+") && !line.startsWith("+++");
        const del = line.startsWith("-") && !line.startsWith("---");
        const hunk = line.startsWith("@@");
        const cls = add
          ? "bg-ok/10 text-ok"
          : del
          ? "bg-bad/10 text-bad"
          : hunk
          ? "text-accent"
          : "text-fg/80";
        return (
          <div key={i} className={`whitespace-pre px-3.5 ${cls}`}>
            {line || " "}
          </div>
        );
      })}
    </pre>
  );
}

function Card({ title, open, children }) {
  return (
    <details open={open} className="rounded-xl border border-line bg-panel px-4 py-2.5">
      <summary className="cursor-pointer font-semibold">{title}</summary>
      <div className="mt-2 space-y-2 text-[14.5px] text-fg/90">{children}</div>
    </details>
  );
}

function Results({ data, onDecide, busy }) {
  const [feedback, setFeedback] = useState("");
  const [asking, setAsking] = useState(false);
  const approval = data.status === "awaiting_human_approval";
  const blocker = data.message?.toUpperCase().startsWith("BLOCKER:");
  const review = data.review_result;
  const border = data.status === "completed" || approval ? "border-ok" : "border-bad";

  return (
    <section className="mt-7 grid gap-3.5">
      <div className={`rounded-xl border bg-panel px-4 py-3 ${border}`}>
        {blocker ? "The planner stopped: " : ""}
        {data.message}
      </div>

      {data.plan && !blocker && (
        <Card title="Plan" open={approval}>
          <p>{data.plan.task_summary}</p>
          <ol className="list-decimal space-y-1 pl-5">
            {data.plan.steps.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ol>
        </Card>
      )}

      {review && (
        <Card title={`Review · ${review.approved ? "approved" : "changes requested"}`} open={approval}>
          <p>{review.summary}</p>
          {review.findings?.map((f, i) => (
            <p key={i}>
              <b className="mr-1.5 text-xs uppercase text-warn">{f.severity}</b>
              {f.issue}
            </p>
          ))}
        </Card>
      )}

      {data.approval_request?.diff && (
        <>
          <h3 className="mt-2 text-[15px] font-medium text-muted">
            Proposed changes · {data.approval_request.total_changed_files} file(s)
          </h3>
          <Diff text={data.approval_request.diff} />
        </>
      )}

      {approval && (
        <div className="flex flex-wrap items-start gap-2.5">
          {asking ? (
            <>
              <textarea
                className={`${inputCls} basis-full`}
                rows={3}
                placeholder="What should change?"
                value={feedback}
                maxLength={2000}
                onChange={(e) => setFeedback(e.target.value)}
              />
              <button
                className={primaryBtn}
                disabled={busy || !feedback.trim()}
                onClick={() => onDecide("request_changes", feedback)}
              >
                Send feedback
              </button>
              <button className={ghostBtn} onClick={() => setAsking(false)}>
                Back
              </button>
            </>
          ) : (
            <>
              <button className={primaryBtn} disabled={busy} onClick={() => onDecide("approve", "")}>
                Approve
              </button>
              <button className={ghostBtn} disabled={busy} onClick={() => setAsking(true)}>
                Request changes
              </button>
              <button
                className={`${ghostBtn} text-bad`}
                disabled={busy}
                onClick={() => onDecide("reject", "")}
              >
                Reject
              </button>
            </>
          )}
        </div>
      )}
    </section>
  );
}

export default function App() {
  const [repo, setRepo] = useState("sample-project");
  const [task, setTask] = useState("");
  const [phase, setPhase] = useState("idle"); // idle | running | done | error
  const [stage, setStage] = useState("plan");
  const [retries, setRetries] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [log, setLog] = useState([]);
  const [live, setLive] = useState({ node: "", think: "", out: "" });
  const startedAt = useRef(0);
  const got = useRef(false);

  useEffect(() => {
    if (phase !== "running") return;
    const t = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [phase]);

  const clearLive = () => setLive({ node: "", think: "", out: "" });

  async function run(path, body, fresh) {
    setPhase("running");
    setError("");
    got.current = false;
    clearLive();
    if (fresh) {
      setStage("plan");
      setRetries(0);
      setData(null);
      setElapsed(0);
      setLog([]);
      startedAt.current = Date.now();
    } else {
      setStage("code");
    }

    try {
      await streamRun(path, body, (event, payload) => {
        if (event === "token") {
          setLive((l) => {
            const key = payload.kind === "think" ? "think" : "out";
            const base = l.node === payload.node ? l : { node: payload.node, think: "", out: "" };
            return { ...base, [key]: (base[key] + payload.text).slice(-2500) };
          });
        } else if (event === "stage") {
          clearLive();
          setLog((l) => [
            ...l,
            {
              t: Math.round((Date.now() - startedAt.current) / 1000),
              node: payload.node,
              detail: payload.detail,
            },
          ]);
          if (RETRY.has(payload.node)) {
            setStage("code");
            if (payload.node === "attempt_recorder") setRetries((n) => n + 1);
          } else if (NEXT[payload.node]) {
            setStage(NEXT[payload.node]);
          }
        } else if (event === "result") {
          got.current = true;
          clearLive();
          setData(payload);
          setPhase("done");
        } else if (event === "error") {
          got.current = true;
          clearLive();
          setError(payload.detail);
          setPhase("error");
        }
      });
      if (!got.current) {
        setError("The connection closed before a result arrived.");
        setPhase("error");
      }
    } catch (e) {
      clearLive();
      setError(e.message);
      setPhase("error");
    }
  }

  const start = (e) => {
    e.preventDefault();
    run("/run-devpilot/stream", { repository_name: repo, task }, true);
  };
  const decide = (decision, feedback) =>
    run(`/run-devpilot/${data.thread_id}/approval/stream`, { decision, feedback }, false);

  const running = phase === "running";
  const shownStage = running
    ? stage
    : data?.status === "awaiting_human_approval"
    ? "approve"
    : stage;

  return (
    <main className="mx-auto max-w-3xl px-5 pb-24 pt-12">
      <header>
        <h1 className="text-[28px] font-semibold tracking-tight">DevPilot</h1>
        <p className="mb-7 mt-1 text-muted">Describe a change. The agents do the rest.</p>
      </header>

      <form onSubmit={start} className="grid gap-2.5">
        <input
          className={inputCls}
          value={repo}
          onChange={(e) => setRepo(e.target.value)}
          placeholder="repository name"
          pattern="[a-zA-Z0-9_\-]+"
          required
          disabled={running}
        />
        <textarea
          className={`${inputCls} resize-y`}
          rows={4}
          value={task}
          onChange={(e) => setTask(e.target.value)}
          disabled={running}
          placeholder="e.g. Add an optional description field to the Task model…"
          minLength={5}
          maxLength={2000}
          required
        />
        <button className={`${primaryBtn} justify-self-start`} disabled={running || !task.trim()}>
          {running ? "Working…" : "Run DevPilot"}
        </button>
      </form>

      {running && <LivePanel live={live} />}
      {(running || data) && <Pipeline stage={shownStage} retries={retries} />}
      {running && <Waiting stage={stage} elapsed={elapsed} />}
      {log.length > 0 && <ActivityLog log={log} />}

      {phase === "error" && (
        <div className="mt-6 rounded-xl border border-bad bg-panel px-4 py-3">{error}</div>
      )}
      {data && !running && <Results data={data} onDecide={decide} busy={running} />}
    </main>
  );
}