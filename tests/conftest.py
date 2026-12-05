"""Shared test setup.

Tests never call an LLM, GitHub or Docker. Dummy settings are placed in the
environment BEFORE the app is imported, so `Settings()` loads without a .env.
"""
import os
import sqlite3
import subprocess

import pytest
from cryptography.fernet import Fernet

_DEFAULTS = {
    "GROQ_API_KEY": "test-groq-key",
    "GROQ_MODEL": "openai/gpt-oss-120b",
    "GITHUB_TOKEN": "test-github-token",
    "OPENROUTER_API_KEY": "test-openrouter-key",
    "GITHUB_CLIENT_ID": "test-client-id",
    "GITHUB_CLIENT_SECRET": "test-client-secret",
    "FRONTEND_URL": "http://localhost:5173",
    "SESSION_KEY": Fernet.generate_key().decode(),
    "LANGSMITH_TRACING": "false",
}
for _k, _v in _DEFAULTS.items():
    os.environ.setdefault(_k, _v)


@pytest.fixture
def git():
    """Run a git command with a fixed identity and return its stdout."""

    def run(*args, cwd):
        result = subprocess.run(
            ["git", "-c", "user.name=tester", "-c", "user.email=t@example.com",
             "-c", "init.defaultBranch=main", *args],
            cwd=cwd, check=True, capture_output=True, text=True,
        )
        return result.stdout.strip()

    return run


@pytest.fixture
def db(tmp_path, monkeypatch):
    """Point the app store at a fresh temporary SQLite file with the real schema."""
    from app.core import store

    src = sqlite3.connect(store.DB)
    ddl = [
        row[0]
        for row in src.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
        )
    ]
    src.close()

    path = tmp_path / "test_app.db"
    conn = sqlite3.connect(path)
    for statement in ddl:
        conn.execute(statement)
    conn.commit()
    conn.close()

    monkeypatch.setattr(store, "DB", path)
    return path
