
import os
import subprocess
import sys
from pathlib import Path

from fastmcp import FastMCP
from typing import Literal


mcp = FastMCP("DevPilot Terminal")

WORKSPACE_ROOT = Path(
    os.getenv(
        "DEVPILOT_TERMINAL_ROOT",
        "/home/sonu/DEV AI/devpilot-workspace",
    )
).resolve()

MAX_FILE_SIZE = 100_000
MAX_OUTPUT_SIZE = 12_000
COMMAND_TIMEOUT = 10


def resolve_workspace_path(path: str) -> Path:
    """Resolve a path while preventing workspace escapes."""

    target = (WORKSPACE_ROOT / path).resolve()

    if not target.is_relative_to(WORKSPACE_ROOT):
        raise ValueError("Access outside the configured workspace is forbidden.")

    return target


def truncate_output(value: str) -> str:
    if len(value) > MAX_OUTPUT_SIZE:
        return value[:MAX_OUTPUT_SIZE] + "\n...[output truncated]"
    return value


def _dir_hint(directory: Path) -> str:
    if not directory.is_dir():
        return ""
    names = sorted(p.name for p in directory.iterdir())[:20]
    return f" Entries in '{directory.name}': {', '.join(names) or 'none'}."


@mcp.tool
def list_directory(path: str = ".") -> str:
    """List files and directories. `path` is relative to the terminal root.
    Use the project path given in your instructions, e.g.
    '.devpilot/workspaces/<project>'."""

    target = resolve_workspace_path(path)

    if not target.is_dir():
        raise ValueError(
            f"Not a directory: {path}.{_dir_hint(target.parent)}"
        )

    entries = sorted(target.iterdir(), key=lambda item: item.name)

    return "\n".join(
        f"{'[DIR] ' if item.is_dir() else '[FILE] '}{item.name}"
        for item in entries
    ) or "Directory is empty."


@mcp.tool
def read_file(path: str) -> str:
    """Read a UTF-8 text file. `path` is relative to the terminal root and
    must include the project folder, e.g.
    '.devpilot/workspaces/<project>/main.py'.
    If unsure, call list_directory first."""

    target = resolve_workspace_path(path)

    if not target.is_file():
        raise ValueError(
            f"File not found: {path}.{_dir_hint(target.parent)}"
        )

    if target.stat().st_size > MAX_FILE_SIZE:
        raise ValueError("File exceeds the maximum permitted size.")

    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("Only UTF-8 text files are supported.") from exc


@mcp.tool
def git_status(path: str = ".") -> str:
    """Show git status (read-only). `path` is relative to the terminal root
    and should be the project folder, e.g. '.devpilot/workspaces/<project>'."""

    target = resolve_workspace_path(path)

    if not target.is_dir():
        raise ValueError(f"Not a directory: {path}.")

    result = subprocess.run(
        ["git", "status", "--short", "--branch"],
        cwd=target, capture_output=True, text=True,
        timeout=COMMAND_TIMEOUT, check=False,
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr or "Git status failed.")

    return truncate_output(result.stdout)


@mcp.tool
def run_diagnostic(check: Literal["python_version", "git_version"]) -> str:
    """Run a read-only diagnostic. Only 'python_version' and
    'git_version' exist."""

    commands = {
        "python_version": [sys.executable, "--version"],
        "git_version": ["git", "--version"],
    }

    result = subprocess.run(
        commands[check], cwd=WORKSPACE_ROOT, capture_output=True,
        text=True, timeout=COMMAND_TIMEOUT, check=False,
    )

    output = result.stdout + result.stderr

    if result.returncode != 0:
        raise RuntimeError(output or "Diagnostic failed.")

    return truncate_output(output)


if __name__ == "__main__":
    mcp.run(transport="stdio")
