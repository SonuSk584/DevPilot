import { useCallback, useEffect, useRef, useState } from "react";
import {
  Compass, Search, Code, FlaskConical, ShieldCheck, CheckCheck,
  GitPullRequest, Sparkles, Clock, Menu,
} from "lucide-react";
import { streamRun, API, getJson, sendJson } from "./api";
import ChatPanel from "./ChatPanel";
import Sidebar from "./Sidebar";
import Logo from "./Logo";

const STAGES = [
  { id: "plan", label: "Plan", icon: Compass },
  { id: "analyze", label: "Analyze", icon: Search },
  { id: "code", label: "Code", icon: Code },
  { id: "test", label: "Test", icon: FlaskConical },
  { id: "review", label: "Review", icon: ShieldCheck },
  { id: "approve", label: "Approve", icon: CheckCheck },
];

const QUIPS = {
  plan: ["Reading your task twice…", "Drawing a plan on a napkin…", "Asking the repo some questions…"],
  analyze: ["Squinting at your code…", "Counting your imports…", "Mapping where changes belong…"],
  code: ["Typing very fast, very carefully…", "Negotiating with the linter…", "Writing code, then rereading it…"],
  test: ["Running tests in a tiny sandbox…", "Poking the endpoints…", "Hoping for green…"],
  review: ["A second pair of eyes is looking…", "Checking the diff line by line…", "Being picky, on purpose…"],
  approve: ["Waiting on you."],
};

const EXAMPLES = [
  "Add a /health endpoint and a test for it",
  "Add input validation to the create endpoint",
  "Add an optional description field with tests",
];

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
  "w-full rounded-xl border border-white/10 bg-black/30 px-4 py-3 text-[15px] text-fg " +
  "placeholder:text-muted/60 transition focus:border-accent/70 focus:outline-none " +
  "focus:ring-4 focus:ring-accent/10 disabled:opacity-60";
const primaryBtn =
  "btn-primary inline-flex items-center justify-center gap-2 rounded-xl px-5 py-2.5 font-semibold " +
  "transition disabled:cursor-not-allowed disabled:opacity-45";
const ghostBtn =
  "inline-flex items-center justify-center gap-2 rounded-xl border border-white/10 px-5 py-2.5 " +
  "font-semibold text-fg transition hover:bg-white/5 disabled:cursor-not-allowed disabled:opacity-45";

/* ---------- brand ---------- */

function GithubIcon({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z" />
    </svg>
  );
}

function Backdrop() {
  return (
    <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="bg-grid absolute inset-0" />
      <div className="animate-aurora absolute -left-40 -top-40 size-[34rem] rounded-full bg-accent/20 blur-[120px]" />
      <div className="animate-aurora absolute -right-40 top-1/3 size-[30rem] rounded-full bg-accent2/20 blur-[120px] [animation-delay:-7s]" />
    </div>
  );
}

/* ---------- login ---------- */

function LoginScreen() {
  const chips = ["Plan", "Code", "Test", "Review", "Pull request"];
  return (
    <>
      <Backdrop />
      <main className="mx-auto flex min-h-screen max-w-xl flex-col items-center justify-center px-5 text-center">
        <div className="animate-float mb-6">
          <Logo size={64} />
        </div>
        <h1 className="animate-fade-up text-5xl font-bold tracking-tight">
          Dev<span className="text-gradient">Pilot</span>
        </h1>
        <p className="animate-fade-up mb-8 mt-4 max-w-md text-lg text-muted [animation-delay:120ms]">
          Describe a change. A team of AI agents plans, codes, tests and reviews it, then opens a
          pull request for you.
        </p>

        <div className="mb-8 flex flex-wrap justify-center gap-2">
          {chips.map((c, i) => (
            <span
              key={c}
              style={{ animationDelay: `${240 + i * 90}ms` }}
              className="animate-fade-up glass rounded-full px-3.5 py-1 text-sm text-muted"
            >
              {c}
            </span>
          ))}
        </div>

        <a
          className={`${primaryBtn} animate-fade-up px-6 py-3 text-base [animation-delay:700ms]`}
          href={`${API}/auth/github/login`}
        >
          <GithubIcon /> Continue with GitHub
        </a>
        <p className="mt-4 text-xs text-muted">We only request access to your public repositories.</p>
      </main>
    </>
  );
}

/* ---------- running UI ---------- */

function Pipeline({ stage, retries }) {
  const active = stage === "done" ? STAGES.length : STAGES.findIndex((s) => s.id === stage);
  const pct = Math.min(100, Math.max(0, (active / (STAGES.length - 1)) * 100));

  return (
    <div className="glass animate-fade-up mt-6 rounded-2xl px-4 py-5">
      <div className="relative">
        <div className="absolute left-[8.33%] right-[8.33%] top-5 h-0.5 rounded bg-line">
          <div
            className="h-full rounded transition-all duration-700"
            style={{ width: `${pct}%`, background: "linear-gradient(90deg,#7cc4ff,#a78bfa)" }}
          />
        </div>
        <div className="relative grid grid-cols-6">
          {STAGES.map((s, i) => {
            const Icon = s.icon;
            const done = i < active;
            const current = i === active;
            return (
              <div key={s.id} className="flex flex-col items-center gap-2">
                <span
                  className={[
                    "grid size-10 place-items-center rounded-full border transition-all duration-500",
                    done
                      ? "border-ok/50 bg-ok/15 text-ok"
                      : current
                      ? "animate-pulse-ring border-accent bg-accent/15 text-accent"
                      : "border-line bg-panel text-muted",
                  ].join(" ")}
                >
                  <Icon size={18} />
                </span>
                <span
                  className={`text-xs font-medium sm:text-sm ${
                    done ? "text-fg" : current ? "text-accent" : "text-muted"
                  }`}
                >
                  {s.label}
                </span>
              </div>
            );
          })}
        </div>
      </div>
      {retries > 0 && (
        <p className="mt-4 text-center text-sm text-warn">↻ Retrying the change (attempt {retries + 1})</p>
      )}
    </div>
  );
}

function Waiting({ stage, elapsed }) {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setI((n) => n + 1), 3200);
    return () => clearInterval(t);
  }, []);
  const quips = QUIPS[stage] ?? QUIPS.plan;

  return (
    <div className="pt-10 text-center">
      <div className="inline-flex h-9 items-end gap-1.5">
        {[0, 1, 2, 3, 4].map((n) => (
          <i
            key={n}
            className="animate-bars w-1.5 rounded-sm"
            style={{
              animationDelay: `${n * 0.12}s`,
              height: 8,
              background: "linear-gradient(#7cc4ff,#a78bfa)",
            }}
          />
        ))}
      </div>
      <p key={i} className="animate-fade-up mt-4 font-display text-lg">
        {quips[i % quips.length]}
      </p>
      <p className="mt-1 inline-flex items-center gap-1.5 text-[13px] tabular-nums text-muted">
        <Clock size={13} /> {fmt(elapsed)} elapsed
      </p>
    </div>
  );
}

function LivePanel({ live }) {
  const ref = useRef(null);
  useEffect(() => {
    if (ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [live]);

  return (
    <div className="glass animate-fade-up flex h-72 flex-col overflow-hidden rounded-2xl">
      <div className="flex items-center gap-2 border-b border-white/5 px-4 py-2.5">
        <span className="size-2.5 rounded-full bg-[#ff6b6b]/80" />
        <span className="size-2.5 rounded-full bg-warn/80" />
        <span className="size-2.5 rounded-full bg-ok/80" />
        <span className="ml-2 text-xs text-muted">
          {live.node ? `${NAMES[live.node] ?? live.node} · live` : "waiting for the next agent"}
        </span>
      </div>
      <div
        ref={ref}
        className="min-h-0 flex-1 overflow-y-auto whitespace-pre-wrap break-words px-4 py-3 font-mono text-[12.5px] leading-5"
      >
        {live.think && <p className="mb-2 italic text-muted">{live.think}</p>}
        {live.out && <span className="text-fg/90">{live.out}</span>}
        <span className="animate-blink ml-0.5 inline-block h-3.5 w-1.5 translate-y-0.5 bg-accent" />
      </div>
    </div>
  );
}

function ActivityLog({ log }) {
  return (
    <div className="glass animate-fade-up h-72 overflow-y-auto rounded-2xl p-4 font-mono text-[12.5px]">
      {[...log].reverse().map((e, i) => (
        <div key={i} className="animate-fade-up flex items-start gap-3 py-1">
          <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-accent/70" />
          <span className="w-10 shrink-0 tabular-nums text-muted">{fmt(e.t)}</span>
          <span className="w-28 shrink-0 text-accent">{NAMES[e.node] ?? e.node}</span>
          <span className="min-w-0 break-words text-fg/80">{e.detail || "done"}</span>
        </div>
      ))}
    </div>
  );
}

/* ---------- results ---------- */

function Diff({ text }) {
  return (
    <pre className="glass overflow-x-auto rounded-2xl py-3 font-mono text-[12.5px] leading-6">
      {(text || "No changes.").split("\n").map((line, i) => {
        const add = line.startsWith("+") && !line.startsWith("+++");
        const del = line.startsWith("-") && !line.startsWith("---");
        const hunk = line.startsWith("@@");
        const file = line.startsWith("diff --git");
        const cls = add
          ? "border-l-2 border-ok bg-ok/10 text-ok"
          : del
          ? "border-l-2 border-bad bg-bad/10 text-bad"
          : hunk
          ? "border-l-2 border-transparent text-accent2"
          : file
          ? "border-l-2 border-transparent pt-2 font-semibold text-fg"
          : "border-l-2 border-transparent text-fg/70";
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
    <details open={open} className="glass group rounded-2xl px-5 py-3">
      <summary className="cursor-pointer list-none font-display font-semibold">
        <span className="mr-2 inline-block text-muted transition group-open:rotate-90">›</span>
        {title}
      </summary>
      <div className="mt-3 space-y-2 text-[14.5px] leading-relaxed text-fg/90">{children}</div>
    </details>
  );
}

function Results({ data, onDecide, busy }) {
  const [feedback, setFeedback] = useState("");
  const [asking, setAsking] = useState(false);
  const approval = data.status === "awaiting_human_approval";
  const completed = data.status === "completed";
  const blocker = data.message?.toUpperCase().startsWith("BLOCKER:");
  const review = data.review_result;
  const tone = completed || approval ? "ok" : "bad";

  return (
    <section className="mt-8 grid gap-4">
      <div
        className={`glass animate-fade-up flex items-center gap-3 rounded-2xl px-5 py-4 ${
          tone === "ok" ? "border-ok/40" : "border-bad/40"
        }`}
      >
        <span
          className={`animate-pop grid size-9 shrink-0 place-items-center rounded-full ${
            tone === "ok" ? "bg-ok/15 text-ok" : "bg-bad/15 text-bad"
          }`}
        >
          {completed ? <CheckCheck size={18} /> : approval ? <Sparkles size={18} /> : "!"}
        </span>
        <p>
          {blocker ? "The planner stopped: " : ""}
          {data.message}
        </p>
      </div>

      {data.pull_request && (
        <a
          href={data.pull_request.url}
          target="_blank"
          rel="noreferrer"
          className={`${primaryBtn} justify-self-start`}
        >
          <GitPullRequest size={18} /> View pull request
        </a>
      )}
      {data.publish_error && (
        <div className="glass rounded-2xl border-bad/40 px-5 py-3 text-sm">{data.publish_error}</div>
      )}

      {data.plan && !blocker && (
        <Card title="Plan" open={approval}>
          <p>{data.plan.task_summary}</p>
          <ol className="list-decimal space-y-1 pl-5 text-fg/80">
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
              <b className="mr-1.5 rounded bg-warn/10 px-1.5 py-0.5 text-xs uppercase text-warn">
                {f.severity}
              </b>
              {f.issue}
            </p>
          ))}
        </Card>
      )}

      {data.approval_request?.diff && (
        <>
          <h3 className="mt-2 font-display text-[15px] font-medium text-muted">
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
                Approve & open PR
              </button>
              <button className={ghostBtn} disabled={busy} onClick={() => setAsking(true)}>
                Request changes
              </button>
              <button
                className={`${ghostBtn} text-bad hover:bg-bad/10`}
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

/* ---------- app ---------- */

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
  const [user, setUser] = useState(undefined);
  const [mode, setMode] = useState("local");
  const [view, setView] = useState("build"); // build | chat
  const [menu, setMenu] = useState(false);
  const [runs, setRuns] = useState([]);
  const [chats, setChats] = useState([]);
  const [chatId, setChatId] = useState(null);
  const startedAt = useRef(0);
  const got = useRef(false);

  const isGithub = /^https:\/\/github\.com\//i.test(repo.trim());
  const running = phase === "running";

  const refreshRuns = useCallback(
    () => getJson("/github/runs").then(setRuns).catch(() => {}),
    []
  );
  const refreshChats = useCallback(
    () => getJson("/github/chats").then(setChats).catch(() => {}),
    []
  );

  useEffect(() => {
    fetch(`${API}/auth/me`, { credentials: "include" })
      .then((r) => (r.ok ? r.json() : null))
      .then(setUser)
      .catch(() => setUser(null));
  }, []);

  // After sign-in: load the sidebar lists and reopen a run that is waiting for approval.
  useEffect(() => {
    if (!user) return;
    refreshChats();
    getJson("/github/runs")
      .then((list) => {
        setRuns(list);
        const open = list.find((r) => r.status === "awaiting_human_approval");
        if (open) openRun(open.thread_id);
      })
      .catch(() => {});
  }, [user]); // eslint-disable-line

  useEffect(() => {
    if (phase === "done" || phase === "error") refreshRuns();
  }, [phase, refreshRuns]);

  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [running]);

  const clearLive = () => setLive({ node: "", think: "", out: "" });

  async function signOut() {
    await fetch(`${API}/auth/logout`, { method: "POST", credentials: "include" });
    setUser(null);
  }

  // ----- sidebar actions -----
  function newBuild() {
    if (running) return;
    setView("build");
    setData(null);
    setLog([]);
    setError("");
    setTask("");
    setPhase("idle");
    setMenu(false);
  }

  async function openRun(id) {
    if (running) return;
    try {
      const result = await getJson(`/github/runs/${id}`);
      setMode("github");
      setData(result);
      setLog([]);
      setError("");
      setPhase("done");
      setView("build");
      setMenu(false);
    } catch {
      refreshRuns();
    }
  }

  function newChat() {
    setChatId(null);
    setView("chat");
    setMenu(false);
  }

  function openChat(id) {
    setChatId(id);
    setView("chat");
    setMenu(false);
  }

  async function deleteChat(id) {
    await sendJson("DELETE", `/github/chats/${id}`).catch(() => {});
    if (id === chatId) setChatId(null);
    refreshChats();
  }

  // ----- running a build -----
  async function run(path, body, fresh) {
    setPhase("running");
    setError("");
    got.current = false;
    clearLive();
    if (fresh) {
      setStage("plan");
      setRetries(0);
      setData(null);
      setLog([]);
    } else {
      setStage("code");
    }
    // Restart the clock on every run or retry so log timestamps are correct.
    setElapsed(0);
    startedAt.current = Date.now();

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
      if (/sign in with github/i.test(e.message)) setUser(null);
      setError(e.message);
      setPhase("error");
    }
  }

  const start = (e) => {
    e.preventDefault();
    if (isGithub) {
      setMode("github");
      run("/github/run/stream", { repo_url: repo.trim(), task }, true);
    } else {
      setMode("local");
      run("/run-devpilot/stream", { repository_name: repo.trim(), task }, true);
    }
  };

  const decide = (decision, feedback) =>
    run(
      mode === "github"
        ? `/github/run/${data.thread_id}/approval/stream`
        : `/run-devpilot/${data.thread_id}/approval/stream`,
      { decision, feedback },
      false
    );

  const shownStage = running
    ? stage
    : data?.status === "completed"
    ? "done"
    : data?.status === "awaiting_human_approval"
    ? "approve"
    : stage;

  if (user === undefined) {
    return (
      <>
        <Backdrop />
        <div className="grid min-h-screen place-items-center">
          <div className="animate-float">
            <Logo size={48} />
          </div>
        </div>
      </>
    );
  }
  if (user === null) return <LoginScreen />;

  return (
    <>
      <Backdrop />
      <div className="flex min-h-screen">
        <Sidebar
          user={user}
          view={view}
          runs={runs}
          chats={chats}
          activeRun={data?.thread_id}
          activeChat={chatId}
          open={menu}
          onClose={() => setMenu(false)}
          onNewBuild={newBuild}
          onNewChat={newChat}
          onOpenRun={openRun}
          onOpenChat={openChat}
          onDeleteChat={deleteChat}
          onSignOut={signOut}
        />

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-3 px-5 pt-5 md:hidden">
            <button className="glass rounded-lg p-2" onClick={() => setMenu(true)} aria-label="Menu">
              <Menu size={18} />
            </button>
            <Logo size={26} />
          </div>

          <main className="mx-auto max-w-5xl px-5 pb-24 pt-8 md:pt-12">
            {/* BUILD */}
            <div className={view === "build" ? "" : "hidden"}>
              <h2 className="text-2xl font-bold tracking-tight">New build</h2>
              <p className="mb-6 mt-1 text-sm text-muted">
                Describe a change. The agents do the rest.
              </p>

              {/* 1. task box */}
              <form onSubmit={start} className="glass animate-fade-up grid gap-3 rounded-2xl p-5">
                <label className="grid gap-1.5">
                  <span className="text-xs font-medium uppercase tracking-wider text-muted">Repository</span>
                  <div className="relative">
                    <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-muted">
                      <GithubIcon size={16} />
                    </span>
                    <input
                      className={`${inputCls} pl-10`}
                      value={repo}
                      onChange={(e) => setRepo(e.target.value)}
                      placeholder="repository name, or https://github.com/owner/repo"
                      required
                      disabled={running}
                    />
                  </div>
                </label>

                <label className="grid gap-1.5">
                  <span className="text-xs font-medium uppercase tracking-wider text-muted">Task</span>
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
                </label>

                {!running && !task && (
                  <div className="flex flex-wrap gap-2">
                    {EXAMPLES.map((ex) => (
                      <button
                        type="button"
                        key={ex}
                        onClick={() => setTask(ex)}
                        className="rounded-full border border-white/10 px-3 py-1 text-xs text-muted transition hover:border-accent/50 hover:text-fg"
                      >
                        {ex}
                      </button>
                    ))}
                  </div>
                )}

                <button className={`${primaryBtn} justify-self-start`} disabled={running || !task.trim()}>
                  <Sparkles size={16} />
                  {running ? "Working…" : "Run DevPilot"}
                </button>
              </form>

              {/* 2. progress bar */}
              {(running || data) && <Pipeline stage={shownStage} retries={retries} />}

              {/* 3. live feed + activity log, side by side */}
              {(running || log.length > 0) && (
                <div className={`mt-6 grid gap-4 ${running ? "md:grid-cols-2" : ""}`}>
                  {running && <LivePanel live={live} />}
                  {log.length > 0 && <ActivityLog log={log} />}
                </div>
              )}

              {/* 4. waiting animation */}
              {running && <Waiting key={stage} stage={stage} elapsed={elapsed} />}

              {phase === "error" && (
                <div className="glass animate-fade-up mt-6 rounded-2xl border-bad/40 px-5 py-4 text-bad">
                  {error}
                </div>
              )}
              {data && !running && <Results data={data} onDecide={decide} busy={running} />}
            </div>

            {/* CHAT */}
            <div className={view === "chat" ? "" : "hidden"}>
              <h2 className="text-2xl font-bold tracking-tight">Chat with a repo</h2>
              <p className="mb-6 mt-1 text-sm text-muted">
                Ask questions about any public repository.
              </p>
              <ChatPanel
                chatId={chatId}
                defaultRepo={isGithub ? repo.trim() : ""}
                onCreated={(id) => {
                  setChatId(id);
                  refreshChats();
                }}
                onTouched={refreshChats}
              />
            </div>
          </main>
        </div>
      </div>
    </>
  );
}