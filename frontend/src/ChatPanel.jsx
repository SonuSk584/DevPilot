import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import { Send, FileCode } from "lucide-react";
import { streamRun, getJson, sendJson } from "./api";
import { inputCls, primaryBtn } from "./ui";

const SUGGESTIONS = [
  "What does this project do?",
  "How is the code organized?",
  "Where is the main entry point?",
  "How do I run the tests?",
];

export default function ChatPanel({ chatId, defaultRepo, onCreated, onTouched }) {
  const [repo, setRepo] = useState(defaultRepo || "");
  const [msgs, setMsgs] = useState([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const endRef = useRef(null);
  const justCreated = useRef(null);

  // Load a saved chat, or reset for a new one.
  useEffect(() => {
    if (!chatId) {
      setMsgs([]);
      setQ("");
      setRepo(defaultRepo || "");
      return;
    }
    if (justCreated.current === chatId) {
      justCreated.current = null; // we just created it; messages are already on screen
      return;
    }
    let alive = true;
    getJson(`/github/chats/${chatId}`)
      .then(({ chat, messages }) => {
        if (!alive) return;
        setRepo(chat.repo_url);
        setMsgs(messages);
      })
      .catch(() => {});
    return () => { alive = false; };
  }, [chatId]); // eslint-disable-line

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [msgs, status]);

  const patchLast = (fn) =>
    setMsgs((m) => m.map((x, i) => (i === m.length - 1 ? fn(x) : x)));

  async function ask(text) {
    const question = text.trim();
    if (!question || busy) return;
    setBusy(true);
    setStatus("");
    try {
      let id = chatId;
      if (!id) {
        const created = await sendJson("POST", "/github/chats", { repo_url: repo.trim() });
        id = created.id;
        justCreated.current = id;
        onCreated(id);
      }
      setMsgs((m) => [...m, { role: "user", content: question }, { role: "assistant", content: "" }]);
      setQ("");
      await streamRun("/github/chat/stream", { chat_id: id, question }, (event, p) => {
        if (event === "status") setStatus(p.detail);
        else if (event === "token") {
          setStatus("");
          patchLast((x) => ({ ...x, content: x.content + p.text }));
        } else if (event === "sources") patchLast((x) => ({ ...x, sources: p.items }));
        else if (event === "error") patchLast((x) => ({ ...x, content: p.detail, error: true }));
      });
    } catch (e) {
      setMsgs((m) => {
        const last = m[m.length - 1];
        return last?.role === "assistant" && !last.content
          ? m.map((x, i) => (i === m.length - 1 ? { ...x, content: e.message, error: true } : x))
          : [...m, { role: "assistant", content: e.message, error: true }];
      });
    } finally {
      setBusy(false);
      setStatus("");
      onTouched();
    }
  }

  const validRepo = /^https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/?$/i.test(repo.trim());
  const locked = Boolean(chatId);

  return (
    <section className="grid content-start gap-4">
      <div className="glass rounded-2xl p-4">
        <span className="text-xs font-medium uppercase tracking-wider text-muted">
          {locked ? "Repository (locked for this chat)" : "Repository to chat about"}
        </span>
        <input
          className={`${inputCls} mt-1.5`}
          value={repo}
          onChange={(e) => setRepo(e.target.value)}
          placeholder="https://github.com/owner/repo"
          disabled={locked || busy}
        />
      </div>

      <div className="glass min-h-72 rounded-2xl p-5">
        {msgs.length === 0 && (
          <div className="grid gap-3 text-center text-muted">
            <p>Ask anything about this repository. Answers come from its code and README.</p>
            <div className="flex flex-wrap justify-center gap-2">
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  disabled={!validRepo || busy}
                  onClick={() => ask(s)}
                  className="rounded-full border border-white/10 px-3 py-1 text-xs transition hover:border-accent/50 hover:text-fg disabled:opacity-40"
                >
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="grid gap-4">
          {msgs.map((m, i) => (
            <div key={i} className={m.role === "user" ? "justify-self-end" : ""}>
              {m.role === "user" ? (
                <p className="rounded-2xl bg-accent/15 px-4 py-2 text-[15px]">{m.content}</p>
              ) : (
                <div className={`md text-[14.5px] leading-relaxed ${m.error ? "text-bad" : "text-fg/90"}`}>
                  {m.content ? <ReactMarkdown>{m.content}</ReactMarkdown> : <span className="text-muted">Thinking…</span>}
                  {m.sources?.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {m.sources.map((s, j) => (
                        <span key={j} className="inline-flex items-center gap-1 rounded-full bg-white/5 px-2 py-0.5 font-mono text-[11px] text-muted">
                          <FileCode size={11} /> {s.file}:{s.lines}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
          {status && <p className="text-sm text-muted">{status}</p>}
          <div ref={endRef} />
        </div>
      </div>

      <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="flex gap-2">
        <input
          className={inputCls}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={validRepo ? "Ask about the repository…" : "Enter a GitHub URL first"}
          disabled={!validRepo || busy}
        />
        <button className={primaryBtn} disabled={!validRepo || busy || !q.trim()}>
          <Send size={16} />
        </button>
      </form>
    </section>
  );
}