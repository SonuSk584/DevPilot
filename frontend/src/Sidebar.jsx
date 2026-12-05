import { useEffect, useState } from "react";
import { Plus, MessageSquare, Trash2, GitPullRequest, LogOut } from "lucide-react";
import Logo from "./Logo";

const DOT = {
  awaiting_human_approval: "bg-accent",
  completed: "bg-ok",
  rejected: "bg-muted",
  stopped: "bg-warn",
  error: "bg-bad",
  running: "bg-accent animate-pulse",
};

const short = (u) => (u || "").replace("https://github.com/", "");

function Heading({ children }) {
  return (
    <p className="px-3 pb-1.5 pt-4 text-[11px] font-medium uppercase tracking-wider text-muted">
      {children}
    </p>
  );
}

export default function Sidebar({
  user, view, runs, chats, activeRun, activeChat, open, onClose,
  onNewBuild, onNewChat, onOpenRun, onOpenChat, onDeleteChat, onSignOut,
}) {
  // Current time in seconds, refreshed every minute so a stuck "running"
  // build flips to "interrupted" without calling Date.now() during render.
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now() / 1000), 60000);
    return () => clearInterval(t);
  }, []);

  const nav = (active) =>
    `flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition ${
      active ? "bg-white/10 text-fg" : "text-muted hover:bg-white/5 hover:text-fg"
    }`;

  return (
    <>
      {open && <div className="fixed inset-0 z-20 bg-black/60 md:hidden" onClick={onClose} />}
      <aside
        className={`fixed top-0 z-30 flex h-screen w-72 shrink-0 flex-col border-r border-white/5 bg-[#0a0d12]/95 backdrop-blur transition-transform md:sticky md:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex items-center gap-2.5 px-4 pb-2 pt-5">
          <Logo size={28} />
          <span className="font-display text-lg font-bold tracking-tight">
            Dev<span className="text-gradient">Pilot</span>
          </span>
        </div>

        <div className="grid gap-1 px-2 pt-2">
          <button className={nav(false)} onClick={onNewBuild}>
            <Plus size={16} /> New build
          </button>
          <button className={nav(false)} onClick={onNewChat}>
            <Plus size={16} /> New chat
          </button>
        </div>

        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-2 pb-2">
          <Heading>Builds</Heading>
          {runs.length === 0 && <p className="px-3 text-xs text-muted">No builds yet.</p>}
          {runs.map((r) => {
            const stale = r.status === "running" && now - r.updated > 900;
            const status = stale ? "interrupted" : r.status;
            const openable = !["running", "error"].includes(status) && status !== "interrupted";
            return (
              <button
                key={r.thread_id}
                disabled={!openable}
                onClick={() => onOpenRun(r.thread_id)}
                className={`group flex items-start gap-2.5 rounded-lg px-3 py-2 text-left transition disabled:opacity-60 ${
                  view === "build" && r.thread_id === activeRun ? "bg-white/10" : "enabled:hover:bg-white/5"
                }`}
              >
                <span className={`mt-1.5 size-2 shrink-0 rounded-full ${DOT[status] ?? "bg-muted"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm">{r.task}</span>
                  <span className="block truncate font-mono text-[11px] text-muted">{short(r.repo_url)}</span>
                </span>
                {r.pr_url && (
                  <a
                    href={r.pr_url}
                    target="_blank"
                    rel="noreferrer"
                    title="Open pull request"
                    onClick={(e) => e.stopPropagation()}
                    className="mt-0.5 shrink-0 text-muted hover:text-accent"
                  >
                    <GitPullRequest size={14} />
                  </a>
                )}
              </button>
            );
          })}

          <Heading>Chats</Heading>
          {chats.length === 0 && <p className="px-3 text-xs text-muted">No chats yet.</p>}
          {chats.map((c) => (
            <div
              key={c.id}
              onClick={() => onOpenChat(c.id)}
              className={`group flex cursor-pointer items-start gap-2.5 rounded-lg px-3 py-2 transition ${
                view === "chat" && c.id === activeChat ? "bg-white/10" : "hover:bg-white/5"
              }`}
            >
              <MessageSquare size={14} className="mt-1 shrink-0 text-muted" />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm">{c.title}</span>
                <span className="block truncate font-mono text-[11px] text-muted">{short(c.repo_url)}</span>
              </span>
              <button
                title="Delete chat"
                onClick={(e) => {
                  e.stopPropagation();
                  onDeleteChat(c.id);
                }}
                className="shrink-0 text-muted opacity-0 transition hover:text-bad group-hover:opacity-100"
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>

        <div className="flex items-center gap-2.5 border-t border-white/5 p-3">
          <img src={user.avatar} className="size-8 rounded-full ring-2 ring-accent/40" alt="" />
          <span className="min-w-0 flex-1 truncate text-sm">{user.login}</span>
          <button title="Sign out" onClick={onSignOut} className="text-muted transition hover:text-fg">
            <LogOut size={16} />
          </button>
        </div>
      </aside>
    </>
  );
}