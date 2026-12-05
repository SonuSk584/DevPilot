"""Tests for app/core/store.py: encrypted sessions, runs, chats and ownership.

Every test uses the `db` fixture (fresh temp SQLite file, real schema), so the
developer's real data/devpilot_app.db is never touched.
"""
import sqlite3
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from pydantic import BaseModel, SecretStr

from app.core import store


@pytest.fixture
def clock(monkeypatch):
    """Deterministic, strictly increasing time so ordering tests never tie."""
    state = {"now": 1_000_000.0}

    def tick():
        state["now"] += 1
        return state["now"]

    monkeypatch.setattr(store, "time", SimpleNamespace(time=tick))
    return state


def raw(db, sql, *args):
    conn = sqlite3.connect(db)
    try:
        rows = conn.execute(sql, args).fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()


# ---------------------------------------------------------------- sessions

def test_session_round_trip(db):
    store.create_session("sid1", "gho_secret", "octocat", "http://a/avatar.png")
    assert store.get_session("sid1") == {
        "token": "gho_secret", "login": "octocat", "avatar": "http://a/avatar.png",
    }


def test_session_token_is_encrypted_at_rest(db):
    store.create_session("sid1", "gho_secret", "octocat", "")
    (stored,) = raw(db, "SELECT token FROM sessions WHERE sid='sid1'")[0]
    assert "gho_secret" not in stored
    assert stored != "gho_secret"
    assert stored.startswith("gAAAA")  # Fernet token prefix


def test_unknown_or_empty_session_returns_none(db):
    assert store.get_session("nope") is None
    assert store.get_session("") is None
    assert store.get_session(None) is None


def test_expired_session_returns_none(db):
    store.create_session("old", "tok", "octocat", "")
    raw(db, "UPDATE sessions SET created=? WHERE sid='old'",
        store.time.time() - store.SESSION_TTL - 10)
    assert store.get_session("old") is None


def test_session_just_inside_ttl_is_valid(db):
    store.create_session("fresh", "tok", "octocat", "")
    raw(db, "UPDATE sessions SET created=? WHERE sid='fresh'",
        store.time.time() - store.SESSION_TTL + 60)
    assert store.get_session("fresh") is not None


def test_session_with_corrupt_token_returns_none(db):
    store.create_session("sid1", "tok", "octocat", "")
    raw(db, "UPDATE sessions SET token='not-a-fernet-token' WHERE sid='sid1'")
    assert store.get_session("sid1") is None


def test_session_encrypted_with_another_key_returns_none(db, monkeypatch):
    store.create_session("sid1", "tok", "octocat", "")
    other = SimpleNamespace(SESSION_KEY=SecretStr(Fernet.generate_key().decode()))
    monkeypatch.setattr(store, "settings", other)
    assert store.get_session("sid1") is None


def test_missing_session_key_raises(db, monkeypatch):
    monkeypatch.setattr(store, "settings", SimpleNamespace(SESSION_KEY=SecretStr("")))
    with pytest.raises(RuntimeError, match="SESSION_KEY"):
        store.create_session("sid1", "tok", "octocat", "")


def test_delete_session(db):
    store.create_session("sid1", "tok", "octocat", "")
    store.delete_session("sid1")
    assert store.get_session("sid1") is None


def test_delete_unknown_session_is_harmless(db):
    store.delete_session("does-not-exist")


def test_create_session_with_same_sid_replaces_it(db):
    store.create_session("sid1", "tok-a", "alice", "")
    store.create_session("sid1", "tok-b", "bob", "")
    assert store.get_session("sid1")["login"] == "bob"
    assert raw(db, "SELECT COUNT(*) FROM sessions")[0][0] == 1


# -------------------------------------------------------------------- runs

def test_run_round_trip(db):
    store.save_run("t1", "alice", "https://github.com/a/r", "fix bug", "running")
    assert store.get_run("t1", "alice") == {"status": "running", "result": None}


def test_get_run_enforces_ownership(db):
    store.save_run("t1", "alice", "https://github.com/a/r", "task", "done", {"x": 1})
    assert store.get_run("t1", "mallory") is None
    assert store.get_run("t1", "alice")["result"] == {"x": 1}


def test_get_run_unknown_returns_none(db):
    assert store.get_run("missing", "alice") is None


def test_save_run_updates_status_and_keeps_existing_result(db):
    store.save_run("t1", "alice", "u", "task", "awaiting_approval", {"plan": "p"})
    store.save_run("t1", "alice", "u", "task", "done")  # result=None -> keep old
    run = store.get_run("t1", "alice")
    assert run["status"] == "done"
    assert run["result"] == {"plan": "p"}


def test_save_run_overwrites_result_when_new_one_given(db):
    store.save_run("t1", "alice", "u", "task", "a", {"v": 1})
    store.save_run("t1", "alice", "u", "task", "b", {"v": 2})
    assert store.get_run("t1", "alice")["result"] == {"v": 2}


def test_save_run_keeps_created_timestamp_on_update(db, clock):
    store.save_run("t1", "alice", "u", "task", "running")
    (created1, updated1), = raw(db, "SELECT created, updated FROM runs")
    store.save_run("t1", "alice", "u", "task", "done")
    (created2, updated2), = raw(db, "SELECT created, updated FROM runs")
    assert created2 == created1
    assert updated2 > updated1


def test_save_run_serialises_pydantic_results(db):
    class Result(BaseModel):
        summary: str
        pull_request: dict

    store.save_run("t1", "alice", "u", "task", "done",
                   Result(summary="ok", pull_request={"url": "https://pr/1"}))
    assert store.get_run("t1", "alice")["result"]["summary"] == "ok"


def test_list_runs_only_returns_own_runs_newest_first(db, clock):
    store.save_run("t1", "alice", "u", "first", "done")
    store.save_run("t2", "bob", "u", "bobs", "done")
    store.save_run("t3", "alice", "u", "second", "done")
    runs = store.list_runs("alice")
    assert [r["thread_id"] for r in runs] == ["t3", "t1"]


def test_list_runs_extracts_pr_url(db):
    store.save_run("t1", "alice", "u", "task", "done",
                   {"pull_request": {"url": "https://github.com/a/r/pull/7"}})
    store.save_run("t2", "alice", "u", "task", "running")
    store.save_run("t3", "alice", "u", "task", "done", {"pull_request": None})
    by_id = {r["thread_id"]: r for r in store.list_runs("alice")}
    assert by_id["t1"]["pr_url"] == "https://github.com/a/r/pull/7"
    assert by_id["t2"]["pr_url"] is None
    assert by_id["t3"]["pr_url"] is None


def test_list_runs_respects_limit(db, clock):
    for i in range(5):
        store.save_run(f"t{i}", "alice", "u", "task", "done")
    assert len(store.list_runs("alice", limit=2)) == 2


def test_list_runs_does_not_leak_full_result(db):
    store.save_run("t1", "alice", "u", "task", "done", {"big": "payload"})
    assert "result" not in store.list_runs("alice")[0]


# ------------------------------------------------------------------- chats

def test_create_and_get_chat(db):
    created = store.create_chat("c1", "alice", "https://github.com/a/r")
    assert created["title"] == "New chat"
    chat = store.get_chat("c1", "alice")
    assert chat["id"] == "c1"
    assert chat["repo_url"] == "https://github.com/a/r"


def test_get_chat_enforces_ownership(db):
    store.create_chat("c1", "alice", "u")
    assert store.get_chat("c1", "mallory") is None
    assert store.get_chat("missing", "alice") is None


def test_list_chats_own_only_newest_first(db, clock):
    store.create_chat("c1", "alice", "u")
    store.create_chat("c2", "bob", "u")
    store.create_chat("c3", "alice", "u")
    assert [c["id"] for c in store.list_chats("alice")] == ["c3", "c1"]


def test_add_message_bumps_chat_to_top(db, clock):
    store.create_chat("c1", "alice", "u")
    store.create_chat("c2", "alice", "u")
    assert [c["id"] for c in store.list_chats("alice")] == ["c2", "c1"]
    store.add_message("c1", "user", "hello")
    assert [c["id"] for c in store.list_chats("alice")] == ["c1", "c2"]


def test_messages_come_back_in_order_with_sources(db):
    store.create_chat("c1", "alice", "u")
    store.add_message("c1", "user", "where is main?")
    store.add_message("c1", "assistant", "in app/main.py",
                      sources=[{"path": "app/main.py", "line": 3}])
    msgs = store.get_messages("c1")
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[0]["sources"] is None
    assert msgs[1]["sources"] == [{"path": "app/main.py", "line": 3}]


def test_messages_are_scoped_to_their_chat(db):
    store.create_chat("c1", "alice", "u")
    store.create_chat("c2", "alice", "u")
    store.add_message("c1", "user", "one")
    store.add_message("c2", "user", "two")
    assert [m["content"] for m in store.get_messages("c1")] == ["one"]


def test_set_chat_title_only_replaces_default_title(db):
    store.create_chat("c1", "alice", "u")
    store.set_chat_title("c1", "First title")
    store.set_chat_title("c1", "Second title")
    assert store.get_chat("c1", "alice")["title"] == "First title"


def test_set_chat_title_truncates_to_60_chars(db):
    store.create_chat("c1", "alice", "u")
    store.set_chat_title("c1", "x" * 200)
    assert len(store.get_chat("c1", "alice")["title"]) == 60


def test_delete_chat_removes_chat_and_messages(db):
    store.create_chat("c1", "alice", "u")
    store.add_message("c1", "user", "hi")
    store.delete_chat("c1", "alice")
    assert store.get_chat("c1", "alice") is None
    assert store.get_messages("c1") == []


def test_delete_chat_by_non_owner_deletes_nothing(db):
    store.create_chat("c1", "alice", "u")
    store.add_message("c1", "user", "hi")
    store.delete_chat("c1", "mallory")
    assert store.get_chat("c1", "alice") is not None
    assert len(store.get_messages("c1")) == 1
