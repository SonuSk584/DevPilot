import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from fastapi.encoders import jsonable_encoder

from app.core.config import settings

DB = Path(__file__).resolve().parents[2] / "data" / "devpilot_app.db"
DB.parent.mkdir(parents=True, exist_ok=True)
SESSION_TTL = 30 * 24 * 3600


@contextmanager
def _db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


with _db() as _c:
    _c.executescript("""
    CREATE TABLE IF NOT EXISTS sessions(
        sid TEXT PRIMARY KEY, token TEXT, login TEXT, avatar TEXT, created REAL);
    CREATE TABLE IF NOT EXISTS runs(
        thread_id TEXT PRIMARY KEY, login TEXT, repo_url TEXT, task TEXT,
        status TEXT, result TEXT, created REAL, updated REAL);
    CREATE INDEX IF NOT EXISTS runs_login ON runs(login, updated);
    """)


def _fernet() -> Fernet:
    key = settings.SESSION_KEY.get_secret_value()
    if not key:
        raise RuntimeError("SESSION_KEY is not set in .env")
    return Fernet(key.encode())


with _db() as _c:
    _c.executescript("""
    CREATE TABLE IF NOT EXISTS chats(
        id TEXT PRIMARY KEY, login TEXT, repo_url TEXT, title TEXT,
        created REAL, updated REAL);
    CREATE INDEX IF NOT EXISTS chats_login ON chats(login, updated);
    CREATE TABLE IF NOT EXISTS chat_messages(
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT, role TEXT,
        content TEXT, sources TEXT, created REAL);
    CREATE INDEX IF NOT EXISTS cm_chat ON chat_messages(chat_id, id);
    """)


# ---------- chats ----------

def create_chat(chat_id: str, login: str, repo_url: str) -> dict:
    now = time.time()
    with _db() as c:
        c.execute("INSERT INTO chats VALUES (?,?,?,?,?,?)",
                  (chat_id, login, repo_url, "New chat", now, now))
    return {"id": chat_id, "repo_url": repo_url, "title": "New chat", "updated": now}


def list_chats(login: str, limit: int = 100) -> list[dict]:
    with _db() as c:
        rows = c.execute(
            "SELECT id, repo_url, title, updated FROM chats "
            "WHERE login=? ORDER BY updated DESC LIMIT ?", (login, limit)).fetchall()
    return [dict(r) for r in rows]


def get_chat(chat_id: str, login: str):
    with _db() as c:
        row = c.execute("SELECT id, repo_url, title, updated FROM chats "
                        "WHERE id=? AND login=?", (chat_id, login)).fetchone()
    return dict(row) if row else None


def get_messages(chat_id: str) -> list[dict]:
    with _db() as c:
        rows = c.execute("SELECT role, content, sources FROM chat_messages "
                         "WHERE chat_id=? ORDER BY id", (chat_id,)).fetchall()
    return [{"role": r["role"], "content": r["content"],
             "sources": json.loads(r["sources"]) if r["sources"] else None}
            for r in rows]


def add_message(chat_id: str, role: str, content: str, sources=None) -> None:
    now = time.time()
    with _db() as c:
        c.execute("INSERT INTO chat_messages(chat_id, role, content, sources, created) "
                  "VALUES (?,?,?,?,?)",
                  (chat_id, role, content, json.dumps(sources) if sources else None, now))
        c.execute("UPDATE chats SET updated=? WHERE id=?", (now, chat_id))


def set_chat_title(chat_id: str, title: str) -> None:
    with _db() as c:
        c.execute("UPDATE chats SET title=? WHERE id=? AND title='New chat'",
                  (title[:60], chat_id))


def delete_chat(chat_id: str, login: str) -> None:
    with _db() as c:
        c.execute("DELETE FROM chat_messages WHERE chat_id IN "
                  "(SELECT id FROM chats WHERE id=? AND login=?)", (chat_id, login))
        c.execute("DELETE FROM chats WHERE id=? AND login=?", (chat_id, login))


# ---------- sessions ----------

def create_session(sid: str, token: str, login: str, avatar: str) -> None:
    enc = _fernet().encrypt(token.encode()).decode()
    with _db() as c:
        c.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?)",
                  (sid, enc, login, avatar, time.time()))


def get_session(sid: str):
    if not sid:
        return None
    with _db() as c:
        row = c.execute("SELECT * FROM sessions WHERE sid=? AND created>?",
                        (sid, time.time() - SESSION_TTL)).fetchone()
    if not row:
        return None
    try:
        token = _fernet().decrypt(row["token"].encode()).decode()
    except InvalidToken:
        return None
    return {"token": token, "login": row["login"], "avatar": row["avatar"]}


def delete_session(sid: str) -> None:
    with _db() as c:
        c.execute("DELETE FROM sessions WHERE sid=?", (sid,))


# ---------- runs ----------

def save_run(thread_id, login, repo_url, task, status, result=None) -> None:
    now = time.time()
    blob = json.dumps(jsonable_encoder(result)) if result is not None else None
    with _db() as c:
        c.execute("""
            INSERT INTO runs(thread_id, login, repo_url, task, status, result, created, updated)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(thread_id) DO UPDATE SET
                status=excluded.status,
                result=COALESCE(excluded.result, runs.result),
                updated=excluded.updated
        """, (thread_id, login, repo_url, task, status, blob, now, now))


def list_runs(login: str, limit: int = 50) -> list[dict]:
    with _db() as c:
        rows = c.execute(
            "SELECT thread_id, repo_url, task, status, result, updated FROM runs "
            "WHERE login=? ORDER BY updated DESC LIMIT ?", (login, limit)).fetchall()
    out = []
    for r in rows:
        result = json.loads(r["result"]) if r["result"] else {}
        out.append({
            "thread_id": r["thread_id"], "repo_url": r["repo_url"],
            "task": r["task"], "status": r["status"], "updated": r["updated"],
            "pr_url": (result.get("pull_request") or {}).get("url"),
        })
    return out


def get_run(thread_id: str, login: str):
    with _db() as c:
        row = c.execute("SELECT * FROM runs WHERE thread_id=? AND login=?",
                        (thread_id, login)).fetchone()
    if not row:
        return None
    return {"status": row["status"],
            "result": json.loads(row["result"]) if row["result"] else None}