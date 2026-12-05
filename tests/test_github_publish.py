import asyncio
import base64
import subprocess

import httpx
import pytest

from app.service import github_publish as gp


# ---------- URL validation (SSRF guard) ----------

@pytest.mark.parametrize("url,expected", [
    ("https://github.com/octocat/hello-world", ("octocat", "hello-world")),
    ("https://github.com/octocat/hello-world/", ("octocat", "hello-world")),
    ("https://github.com/octocat/hello-world.git", ("octocat", "hello-world")),
    ("  https://github.com/octocat/hello  ", ("octocat", "hello")),
    ("https://github.com/a_b/c.d-e", ("a_b", "c.d-e")),
])
def test_parse_repo_url_accepts_valid_urls(url, expected):
    assert gp.parse_repo_url(url) == expected


@pytest.mark.parametrize("url", [
    "",
    None,
    "http://github.com/octocat/hello",           # not https
    "file:///etc/passwd",
    "ssh://git@github.com/octocat/hello.git",
    "git@github.com:octocat/hello.git",
    "https://evil.com/octocat/hello",
    "https://github.com.evil.com/octocat/hello",  # look-alike host
    "https://github.com/octocat",                 # no repo
    "https://github.com/octocat/hello/tree/main", # extra path
    "https://github.com/octocat/hello?x=1",
    "https://localhost/octocat/hello",
    "https://169.254.169.254/latest/meta-data",
])
def test_parse_repo_url_rejects_everything_else(url):
    with pytest.raises(ValueError):
        gp.parse_repo_url(url)


# ---------- GitHub API checks (HTTP mocked) ----------

def _mock_http(monkeypatch, handler):
    real = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(gp.httpx, "AsyncClient", factory)


def _fetch(owner="o", repo="r", token=None):
    return asyncio.run(gp.fetch_repo(owner, repo, token))


def test_fetch_repo_returns_info_and_sends_token(monkeypatch):
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"private": False, "size": 10, "default_branch": "main"})

    _mock_http(monkeypatch, handler)
    info = _fetch(token="tok")

    assert info["default_branch"] == "main"
    assert seen["path"] == "/repos/o/r"
    assert seen["auth"] == "Bearer tok"


@pytest.mark.parametrize("status,body,message", [
    (404, {}, "not found"),
    (403, {}, "rate limit"),
    (429, {}, "rate limit"),
    (500, {}, "returned 500"),
    (200, {"private": True, "size": 1}, "public"),
    (200, {"private": False, "size": 10**9}, "too large"),
])
def test_fetch_repo_rejects_bad_repositories(monkeypatch, status, body, message):
    _mock_http(monkeypatch, lambda request: httpx.Response(status, json=body))
    with pytest.raises(ValueError, match=message):
        _fetch()


# ---------- git helper: the token must never leak ----------

def test_git_scrubs_token_from_errors(monkeypatch):
    token = "ghp_supersecret"
    b64 = base64.b64encode(f"x-access-token:{token}".encode()).decode()

    class Failed:
        returncode = 1
        stdout = ""
        stderr = f"fatal: header {b64} and raw {token}"

    monkeypatch.setattr(gp.subprocess, "run", lambda *a, **k: Failed())

    with pytest.raises(RuntimeError) as exc:
        gp._git(["status"], token=token)

    assert token not in str(exc.value)
    assert b64 not in str(exc.value)


def test_git_never_puts_the_plain_token_on_the_command_line(monkeypatch):
    token = "ghp_supersecret"
    captured = {}

    class Ok:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        return Ok()

    monkeypatch.setattr(gp.subprocess, "run", fake_run)
    gp._git(["push"], token=token)

    joined = " ".join(captured["cmd"])
    assert token not in joined
    assert "x-access-token" not in joined      # only the base64 form is passed
    assert "http.extraheader" in joined


def test_git_timeout_becomes_runtime_error(monkeypatch):
    def boom(*a, **k):
        raise subprocess.TimeoutExpired(cmd="git", timeout=1)

    monkeypatch.setattr(gp.subprocess, "run", boom)
    with pytest.raises(RuntimeError, match="timed out"):
        gp._git(["status"])


# ---------- commit and push against a local bare remote ----------

def _make_repo(tmp_path, git):
    src = tmp_path / "src"
    src.mkdir()
    git("init", "-q", cwd=src)
    (src / "a.txt").write_text("1")
    git("add", "-A", cwd=src)
    git("commit", "-qm", "init", cwd=src)
    bare = tmp_path / "bare.git"
    git("init", "--bare", "-q", str(bare), cwd=tmp_path)
    return src, bare


def test_commit_and_push_creates_branch_on_remote(tmp_path, git):
    src, bare = _make_repo(tmp_path, git)
    (src / "a.txt").write_text("2")

    gp._commit_and_push(str(src), "devpilot/test", "Change a", "octocat", "tok", str(bare))

    assert "devpilot/test" in git("branch", "--list", cwd=bare)
    assert git("log", "-1", "--format=%an", "devpilot/test", cwd=bare) == "octocat"


def test_commit_and_push_refuses_empty_changes(tmp_path, git):
    src, bare = _make_repo(tmp_path, git)
    with pytest.raises(RuntimeError, match="No changes"):
        gp._commit_and_push(str(src), "devpilot/empty", "Nothing", "octocat", "tok", str(bare))


# ---------- cleanup safety ----------

def test_cleanup_deletes_folders_inside_devpilot(tmp_path):
    inside = tmp_path / ".devpilot" / "workspaces" / "run1"
    inside.mkdir(parents=True)
    (inside / "f.txt").write_text("x")

    gp.cleanup(tmp_path, str(inside))

    assert not inside.exists()


def test_cleanup_refuses_to_delete_outside_devpilot(tmp_path):
    root = tmp_path / "root"
    (root / ".devpilot").mkdir(parents=True)
    outside = tmp_path / "precious"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")

    gp.cleanup(root, str(outside), str(root))   # neither is inside .devpilot

    assert (outside / "keep.txt").exists()
    assert root.exists()


def test_cleanup_ignores_empty_paths(tmp_path):
    gp.cleanup(tmp_path, None, "")   # must not raise
