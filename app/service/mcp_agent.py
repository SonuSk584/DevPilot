import subprocess
from groq import BadRequestError
from langchain_core.messages import (
    AIMessage, AnyMessage, HumanMessage, SystemMessage,
    ToolMessage, RemoveMessage,
)
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from app.mcp.registry import get_mcp_tools
from app.service.llm import get_llm

MAX_MCP_ROUNDS = 4

AGENT_MCP_TOOLS = {
    "repository_analyst": {
        "github__search_code", "github__get_file_contents",
        "github__search_repositories", "github__search_commits",
        "github__list_commits", "terminal__list_directory",
        "terminal__read_file", "terminal__git_status",
        "terminal__run_diagnostic",
    },
    "planner": {
        "github__search_code", "github__get_file_contents",
        "github__search_repositories", "github__search_commits",
        "github__list_commits",
    },
    "coder": {"terminal__run_diagnostic"},
    "reviewer": {
        "github__search_code", "github__get_file_contents",
        "github__list_commits", "terminal__list_directory",
        "terminal__read_file", "terminal__git_status",
        "terminal__run_diagnostic",
    },
    "verification": {"terminal__run_diagnostic", "terminal__git_status"},
}

TOOL_POLICY = (
    "TOOL RULES: Call a tool ONLY if the information you need is not already "
    "in the context. If you already have enough, do NOT call any tool; reply "
    "with a short summary of what is relevant. Never guess tool arguments "
    "such as repository owner or name. If you don't know them, don't call "
    "the tool."
)


# ---------- GitHub repo detection (stops guessed owner/repo) ----------

def get_repo_hint(project_path: str | None) -> str | None:
    """Return 'owner/repo' from the project's git remote, or None."""
    if not project_path:
        return None
    try:
        url = subprocess.run(
            ["git", "-C", project_path, "config", "--get", "remote.origin.url"],
            capture_output=True, text=True, timeout=5,
        ).stdout.strip()
    except Exception:
        return None
    if "github.com" not in url:
        return None
    path = url.split("github.com")[-1].lstrip(":/").removesuffix(".git")
    return path or None


# ---------- history handling ----------

def strip_tool_history(messages: list[AnyMessage]) -> list[AnyMessage]:
    """Convert tool calls/results to plain text so a no-tools request is valid."""
    cleaned, findings = [], []
    for m in messages:
        if isinstance(m, ToolMessage):
            findings.append(f"[{m.name}]\n{str(m.content)[:1500]}")
        elif isinstance(m, AIMessage):
            if m.content:
                cleaned.append(AIMessage(content=m.content))
        else:
            cleaned.append(m)

    text = "Do not call any tools. Summarize only what is relevant to the task."
    if findings:
        text = ("Tool results gathered so far:\n\n" + "\n\n".join(findings)
                + "\n\n" + text)
    cleaned.append(HumanMessage(content=text))   # always end on a human turn
    return cleaned


async def request_mcp_tools(messages, allowed_tools: set[str]) -> AIMessage:
    tools = await get_mcp_tools()
    selected = [t for t in tools if t.name in allowed_tools]
    if not selected:
        raise RuntimeError(f"No permitted MCP tools found: {allowed_tools}")
    return await get_llm().bind_tools(selected).ainvoke(messages)


async def run_agent_step(
    *, system_text, human_text, history, allowed_tools,
    round_count, disabled, repo_hint=None, workspace_hint=None,
) -> AIMessage:
    tools = set(allowed_tools)

    if repo_hint:
        system_text += f"\nThe GitHub repository for this project is: {repo_hint}."
    else:
        # No real remote -> GitHub tools would only get guessed arguments.
        tools = {t for t in tools if not t.startswith("github__")}
        system_text += "\nThis project has no GitHub remote; do not use GitHub."

    if workspace_hint:
        system_text += (
            f"\nTerminal tool paths are relative to a shared root. This "
            f"project's files are under '{workspace_hint}'. Example: "
            f"'{workspace_hint}/main.py'. Use '{workspace_hint}' as the path "
            f"for list_directory and git_status."
        )

    # NEW: tell the model exactly which tools exist and that it is read-only.
    if tools:
        system_text += (
            f"\nAVAILABLE TOOLS (the only ones that exist): "
            f"{', '.join(sorted(tools))}. You can only read and inspect. "
            "You cannot write, create or edit files, and you must not write "
            "any code. Implementation is done later by another agent. Your "
            "only job is to gather facts."
        )

    messages = [
        SystemMessage(content=system_text + "\n\n" + TOOL_POLICY),
        HumanMessage(content=human_text),
    ]

    if disabled or round_count >= MAX_MCP_ROUNDS or not tools:
        # No tools bound -> history must not contain tool calls.
        return await get_llm().ainvoke(strip_tool_history(messages + list(history)))

    # NEW: an invalid tool call must not crash the run; research is optional.
    try:
        return await request_mcp_tools(messages + list(history), tools)
    except BadRequestError as exc:
        text = str(exc)
        if "tool_use_failed" not in text and "request.tools" not in text:
            raise
        print(f"[MCP] invalid tool call, continuing without tools: {text[:200]}")
        try:
            return await get_llm().ainvoke(
                strip_tool_history(messages + list(history))
            )
        except BadRequestError:
            return AIMessage(content="No additional research was gathered.")


# ---------- research collection / phase reset ----------

def collect_research(state) -> str:
    parts = []
    for m in state.get("messages", []):
        if isinstance(m, ToolMessage):
            parts.append(f"[{m.name}]\n{str(m.content)[:1500]}")
        elif isinstance(m, AIMessage) and not m.tool_calls and m.content:
            parts.append(f"Summary:\n{m.content}")
    return "\n\n".join(parts)


def end_research_phase() -> dict:
    """Wipe tool history and counters so the next agent starts clean."""
    return {
        "messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES)],
        "mcp_round_count": 0,
        "mcp_tool_call_count": 0,
        "mcp_disabled": False,
    }