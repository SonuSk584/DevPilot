import shutil
import time
from pathlib import Path

from app.service.github_publish import MAX_FILES, _git
from app.service.rag.repository_indexer import index_repository

MAX_AGE = 24 * 3600


def ensure_chat_repo(owner: str, repo: str, token: str | None, root: Path) -> str:
    """Shallow clone + index once, reuse for 24 hours."""
    base = root / ".devpilot" / "chat"
    dest = base / f"{owner}__{repo}"
    stamp = base / f"{owner}__{repo}.stamp"
    if dest.exists() and stamp.exists() and time.time() - stamp.stat().st_mtime < MAX_AGE:
        return str(dest)

    shutil.rmtree(dest, ignore_errors=True)
    base.mkdir(parents=True, exist_ok=True)
    _git(["clone", "--depth", "1", f"https://github.com/{owner}/{repo}.git", str(dest)], token=token)
    files = _git(["ls-files"], cwd=dest).splitlines()
    if len(files) > MAX_FILES:
        shutil.rmtree(dest, ignore_errors=True)
        raise ValueError(f"Repository has {len(files)} files. The limit is {MAX_FILES}.")
    index_repository(str(dest))
    stamp.write_text(str(time.time()))
    return str(dest)


def repo_overview(path: str) -> tuple[str, str]:
    p = Path(path)
    files = _git(["ls-files"], cwd=p).splitlines()
    tree = "\n".join(files[:150])
    if len(files) > 150:
        tree += f"\n... and {len(files) - 150} more files"
    readme = ""
    for name in ("README.md", "readme.md", "README.rst", "README"):
        f = p / name
        if f.is_file():
            readme = f.read_text(encoding="utf-8", errors="ignore")[:2000]
            break
    return tree, readme