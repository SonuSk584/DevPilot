import asyncio
import base64
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

import httpx

API = "https://api.github.com"
URL_RE = re.compile(
    r"^https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
MAX_REPO_KB = 100_000   # about 100 MB
MAX_FILES = 400


def parse_repo_url(url: str) -> tuple[str, str]:
    m = URL_RE.match((url or "").strip())
    if not m:
        raise ValueError("Use a URL like https://github.com/owner/repo")
    return m.group(1), m.group(2)


def _headers(token: str | None) -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _git(args: list[str], cwd=None, token: str | None = None, timeout: int = 180) -> str:
    """Run git. The token is passed for this one command only, never saved in .git/config."""
    cmd = ["git"]
    b64 = ""
    if token:
        b64 = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        cmd += ["-c", f"http.extraheader=AUTHORIZATION: basic {b64}"]
    cmd += args
    try:
        r = subprocess.run(
            cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("git timed out")
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).strip()
        if token:
            msg = msg.replace(token, "***").replace(b64, "***")
        raise RuntimeError(msg[:400] or "git command failed")
    return r.stdout.strip()


async def fetch_repo(owner: str, repo: str, token: str | None) -> dict:
    async with httpx.AsyncClient(timeout=20, headers=_headers(token)) as c:
        r = await c.get(f"{API}/repos/{owner}/{repo}")
    if r.status_code == 404:
        raise ValueError("Repository not found, or it is private.")
    if r.status_code in (403, 429):
        raise ValueError("GitHub rate limit reached. Try again later.")
    if r.status_code != 200:
        raise ValueError(f"GitHub returned {r.status_code}.")
    info = r.json()
    if info.get("private"):
        raise ValueError("Only public repositories are supported for now.")
    if info.get("size", 0) > MAX_REPO_KB:
        raise ValueError("Repository is too large for DevPilot (limit about 100 MB).")
    return info


def _prepare_sync(owner: str, repo: str, token: str | None, root: Path) -> dict:
    uid = uuid.uuid4().hex[:12]
    source = root / ".devpilot" / "sources" / f"{repo}-{uid}"
    workspace = root / ".devpilot" / "workspaces" / f"{repo}-{uid}"
    source.parent.mkdir(parents=True, exist_ok=True)
    workspace.parent.mkdir(parents=True, exist_ok=True)
    try:
        _git(
            ["clone", "--depth", "1", f"https://github.com/{owner}/{repo}.git", str(source)],
            token=token,
        )
        files = _git(["ls-files"], cwd=source).splitlines()
        if len(files) > MAX_FILES:
            raise ValueError(f"Repository has {len(files)} files. The limit is {MAX_FILES}.")
        shutil.copytree(source, workspace)
        head = _git(["rev-parse", "HEAD"], cwd=source)
    except Exception:
        shutil.rmtree(source, ignore_errors=True)
        shutil.rmtree(workspace, ignore_errors=True)
        raise
    return {
        "workspace_path": str(workspace),
        "original_project_path": str(source),
        "workspace_id": uid,
        "original_head_commit": head,
    }


async def prepare_workspace(owner: str, repo: str, token: str | None, root: Path) -> dict:
    return await asyncio.to_thread(_prepare_sync, owner, repo, token, root)


def _commit_and_push(source: str, branch: str, title: str, login: str,
                     token: str, push_url: str) -> None:
    _git(["checkout", "-b", branch], cwd=source)
    _git(["add", "-A"], cwd=source)
    if not _git(["status", "--porcelain"], cwd=source):
        raise RuntimeError("No changes to commit.")
    _git(
        ["-c", f"user.name={login}",
         "-c", f"user.email={login}@users.noreply.github.com",
         "commit", "-m", title],
        cwd=source,
    )
    _git(["push", push_url, f"{branch}:{branch}"], cwd=source, token=token)


async def publish_pr(repo_url: str, source_dir: str, task: str, summary: str,
                     token: str, login: str) -> dict:
    owner, repo = parse_repo_url(repo_url)
    info = await fetch_repo(owner, repo, token)
    base = info["default_branch"]

    async with httpx.AsyncClient(timeout=30, headers=_headers(token)) as c:
        if owner.lower() == login.lower():
            head_owner, push_repo = owner, repo
        else:
            r = await c.post(f"{API}/repos/{owner}/{repo}/forks")
            if r.status_code not in (200, 201, 202):
                raise RuntimeError(f"Could not fork the repository ({r.status_code}).")
            fork = r.json()
            head_owner, push_repo = fork["owner"]["login"], fork["name"]
            for _ in range(30):                      # forks are created asynchronously
                if (await c.get(f"{API}/repos/{head_owner}/{push_repo}")).status_code == 200:
                    break
                await asyncio.sleep(2)
            else:
                raise RuntimeError("The fork was not ready in time. Try again.")

        slug = re.sub(r"[^a-z0-9]+", "-", task.lower()).strip("-")[:30] or "change"
        branch = f"devpilot/{slug}-{uuid.uuid4().hex[:6]}"
        title = f"DevPilot: {task[:60]}"
        await asyncio.to_thread(
            _commit_and_push, source_dir, branch, title, login, token,
            f"https://github.com/{head_owner}/{push_repo}.git",
        )

        pr = await c.post(
            f"{API}/repos/{owner}/{repo}/pulls",
            json={
                "title": title,
                "head": f"{head_owner}:{branch}",
                "base": base,
                "body": (
                    f"**Task:** {task}\n\n**Summary:** {summary}\n\n"
                    "_Generated by DevPilot and approved by a human before this PR was opened._"
                ),
            },
        )
        if pr.status_code != 201:
            raise RuntimeError(pr.json().get("message", "Could not open the pull request."))
        return {"url": pr.json()["html_url"], "branch": branch}


def cleanup(root: Path, *paths) -> None:
    """Delete temporary folders, refusing anything outside <root>/.devpilot."""
    base = (root / ".devpilot").resolve()
    for p in paths:
        if not p:
            continue
        path = Path(p).resolve()
        if path.is_relative_to(base):
            shutil.rmtree(path, ignore_errors=True)