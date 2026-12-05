import { useEffect, useState } from "react";
import { GitPullRequest } from "lucide-react";
import { getJson } from "./api";

const BADGE = {
  awaiting_human_approval: ["Awaiting approval", "bg-accent/15 text-accent"],
  completed: ["Completed", "bg-ok/15 text-ok"],
  rejected: ["Rejected", "bg-white/10 text-muted"],
  stopped: ["Stopped", "bg-warn/15 text-warn"],
  error: ["Error", "bg-bad/15 text-bad"],
  running: ["Running", "bg-accent/15 text-accent"],
  interrupted: ["Interrupted", "bg-white/10 text-muted"],
};

export default function HistoryPanel({ onOpen }) {
  const [runs, setRuns] = useState(null);
  const [now, setNow] = useState(0); // seconds; set when the runs are loaded
  const [err, setErr] = useState("");

  useEffect(() => {
    getJson("/github/runs")
      .then((data) => {
        setRuns(data);
        setNow(Date.now() / 1000);
      })
      .catch((e) => setErr(e.message));
  }, []);

  if (err) return <div className="glass rounded-2xl p-5 text-bad">{err}</div>;
  if (!runs) return <p className="text-muted">Loading…</p>;
  if (!runs.length)
    return <p className="text-center text-muted">No runs yet. Your past runs will appear here.</p>;

  return (
    <ul className="grid gap-3">
      {runs.map((r) => {
        const stale = r.status === "running" && now - r.updated > 900;
        const [label, cls] = BADGE[stale ? "interrupted" : r.status] ?? [r.status, "bg-white/10"];
        const openable = !["running", "error"].includes(r.status);
        return (
          <li key={r.thread_id}>
            <button
              disabled={!openable}
              onClick={() => onOpen(r.thread_id)}
              className="glass w-full rounded-2xl px-5 py-4 text-left transition enabled:hover:border-accent/40 disabled:opacity-60"
            >
              <div className="flex items-center justify-between gap-3">
                <span className="truncate font-mono text-sm text-accent">
                  {r.repo_url.replace("https://github.com/", "")}
                </span>
                <span className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs ${cls}`}>{label}</span>
              </div>
              <p className="mt-1.5 line-clamp-2 text-sm text-fg/90">{r.task}</p>
              <div className="mt-2 flex items-center justify-between text-xs text-muted">
                <span>{new Date(r.updated * 1000).toLocaleString()}</span>
                {r.pr_url && (
                  <a
                    href={r.pr_url}
                    target="_blank"
                    rel="noreferrer"
                    onClick={(e) => e.stopPropagation()}
                    className="inline-flex items-center gap-1 text-accent hover:underline"
                  >
                    <GitPullRequest size={13} /> PR
                  </a>
                )}
              </div>
            </button>
          </li>
        );
      })}
    </ul>
  );
}