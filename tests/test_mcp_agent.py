"""Tests for app/service/mcp_agent.py. No LLM, MCP server or network is used.

The LLM and the MCP tool registry are replaced with fakes. Async code is run
with asyncio.run so no pytest-asyncio plugin is needed.
"""
import asyncio
import re
from types import SimpleNamespace

import httpx
import pytest
from groq import BadRequestError
from langchain_core.messages import (
    AIMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage,
)
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from app.service import mcp_agent
from app.service.mcp_agent import (
    AGENT_MCP_TOOLS, MAX_MCP_ROUNDS, collect_research, end_research_phase,
    get_repo_hint, run_agent_step, strip_tool_history,
)


def tool_call_ai(content=""):
    return AIMessage(
        content=content,
        tool_calls=[{"name": "terminal__read_file", "args": {"path": "a.py"}, "id": "c1"}],
    )


def tool_result(name="terminal__read_file", content="file body"):
    return ToolMessage(content=content, name=name, tool_call_id="c1")


# ------------------------------------------------- read-only safety property

FORBIDDEN = re.compile(r"write|delete|create|push|merge", re.IGNORECASE)


def test_no_agent_is_granted_a_mutating_tool():
    """Agents are read-only; publishing happens in plain code after approval."""
    offenders = {
        agent: sorted(t for t in tools if FORBIDDEN.search(t))
        for agent, tools in AGENT_MCP_TOOLS.items()
    }
    assert {a: t for a, t in offenders.items() if t} == {}


def test_tool_names_are_namespaced_github_or_terminal():
    for agent, tools in AGENT_MCP_TOOLS.items():
        for tool in tools:
            assert tool.startswith(("github__", "terminal__")), (agent, tool)


def test_every_expected_agent_has_a_tool_allowlist():
    assert {"planner", "repository_analyst", "coder", "reviewer"} <= set(AGENT_MCP_TOOLS)
    assert all(AGENT_MCP_TOOLS[a] for a in AGENT_MCP_TOOLS)


def test_planner_cannot_touch_the_local_filesystem():
    assert not any(t.startswith("terminal__") for t in AGENT_MCP_TOOLS["planner"])


# ------------------------------------------------------ strip_tool_history

def test_strip_removes_tool_messages_and_tool_calls():
    msgs = [HumanMessage(content="task"), tool_call_ai(), tool_result()]
    cleaned = strip_tool_history(msgs)
    assert not any(isinstance(m, ToolMessage) for m in cleaned)
    assert not any(getattr(m, "tool_calls", None) for m in cleaned)


def test_strip_always_ends_on_a_human_turn():
    for msgs in ([], [AIMessage(content="thinking")], [tool_call_ai(), tool_result()]):
        assert isinstance(strip_tool_history(msgs)[-1], HumanMessage)


def test_strip_folds_findings_into_final_message():
    cleaned = strip_tool_history([tool_call_ai(), tool_result(content="def main(): pass")])
    last = cleaned[-1].content
    assert "Tool results gathered so far" in last
    assert "[terminal__read_file]" in last
    assert "def main(): pass" in last
    assert "Do not call any tools" in last


def test_strip_without_findings_only_adds_instruction():
    cleaned = strip_tool_history([HumanMessage(content="hi")])
    assert len(cleaned) == 2
    assert cleaned[-1].content.startswith("Do not call any tools")
    assert "Tool results" not in cleaned[-1].content


def test_strip_truncates_long_tool_output_to_1500_chars():
    cleaned = strip_tool_history([tool_result(content="x" * 5000)])
    assert cleaned[-1].content.count("x") == 1500


def test_strip_drops_empty_ai_messages_but_keeps_text_ones_as_plain_ai():
    cleaned = strip_tool_history([
        AIMessage(content=""),
        tool_call_ai(content="Let me look"),
    ])
    ai = [m for m in cleaned if isinstance(m, AIMessage)]
    assert len(ai) == 1
    assert ai[0].content == "Let me look"
    assert not ai[0].tool_calls


def test_strip_preserves_system_and_human_messages_in_order():
    sys_m, hum = SystemMessage(content="sys"), HumanMessage(content="task")
    cleaned = strip_tool_history([sys_m, hum])
    assert cleaned[:2] == [sys_m, hum]


def test_strip_does_not_mutate_input():
    msgs = [tool_call_ai(), tool_result()]
    strip_tool_history(msgs)
    assert len(msgs) == 2 and isinstance(msgs[1], ToolMessage)


# -------------------------------------------------------- collect_research

def test_collect_research_empty_state():
    assert collect_research({}) == ""
    assert collect_research({"messages": []}) == ""


def test_collect_research_formats_tool_results_and_final_summary():
    state = {"messages": [
        HumanMessage(content="ignored"),
        tool_call_ai(),
        tool_result(content="print('hi')"),
        AIMessage(content="The repo has one file."),
    ]}
    text = collect_research(state)
    assert "[terminal__read_file]\nprint('hi')" in text
    assert "Summary:\nThe repo has one file." in text
    assert "ignored" not in text


def test_collect_research_skips_ai_messages_that_made_tool_calls():
    text = collect_research({"messages": [tool_call_ai(content="calling a tool")]})
    assert text == ""


def test_collect_research_truncates_tool_output():
    text = collect_research({"messages": [tool_result(content="y" * 4000)]})
    assert text.count("y") == 1500


# ------------------------------------------------------ end_research_phase

def test_end_research_phase_wipes_messages_and_resets_counters():
    update = end_research_phase()
    assert len(update["messages"]) == 1
    removal = update["messages"][0]
    assert isinstance(removal, RemoveMessage)
    assert removal.id == REMOVE_ALL_MESSAGES
    assert update["mcp_round_count"] == 0
    assert update["mcp_tool_call_count"] == 0
    assert update["mcp_disabled"] is False


# ---------------------------------------------------------- get_repo_hint

@pytest.mark.parametrize("remote, expected", [
    ("https://github.com/octocat/hello.git", "octocat/hello"),
    ("https://github.com/octocat/hello", "octocat/hello"),
    ("git@github.com:octocat/hello.git", "octocat/hello"),
    ("https://x-access-token:abc@github.com/octocat/hello.git", "octocat/hello"),
])
def test_repo_hint_parses_github_remotes(tmp_path, git, remote, expected):
    git("init", cwd=tmp_path)
    git("remote", "add", "origin", remote, cwd=tmp_path)
    assert get_repo_hint(str(tmp_path)) == expected


def test_repo_hint_ignores_non_github_remote(tmp_path, git):
    git("init", cwd=tmp_path)
    git("remote", "add", "origin", "https://gitlab.com/o/r.git", cwd=tmp_path)
    assert get_repo_hint(str(tmp_path)) is None


def test_repo_hint_none_without_remote(tmp_path, git):
    git("init", cwd=tmp_path)
    assert get_repo_hint(str(tmp_path)) is None


def test_repo_hint_none_for_missing_path_or_empty_input(tmp_path):
    assert get_repo_hint(None) is None
    assert get_repo_hint("") is None
    assert get_repo_hint(str(tmp_path / "does-not-exist")) is None


# ------------------------------------------------------- run_agent_step

class FakeLLM:
    """Records what it is asked and returns a canned reply (or raises)."""

    def __init__(self, reply=None, bound_errors=None, plain_errors=None):
        self.reply = reply or AIMessage(content="ok")
        self.bound_errors = list(bound_errors or [])
        self.plain_errors = list(plain_errors or [])
        self.bound_tools = None
        self.bound_calls = []
        self.plain_calls = []

    def bind_tools(self, tools):
        self.bound_tools = list(tools)
        outer = self

        class Bound:
            async def ainvoke(self, messages):
                outer.bound_calls.append(messages)
                if outer.bound_errors:
                    raise outer.bound_errors.pop(0)
                return outer.reply

        return Bound()

    async def ainvoke(self, messages):
        self.plain_calls.append(messages)
        if self.plain_errors:
            raise self.plain_errors.pop(0)
        return self.reply


def bad_request(message):
    response = httpx.Response(400, request=httpx.Request("POST", "https://api.groq.com/x"))
    return BadRequestError(message, response=response, body=None)


@pytest.fixture
def wire(monkeypatch):
    """Install a fake LLM and a fake MCP registry; returns a setup function."""

    def install(llm, tool_names=None):
        names = tool_names if tool_names is not None else [
            "github__search_code", "github__get_file_contents",
            "terminal__read_file", "terminal__list_directory",
            "terminal__git_status", "terminal__run_diagnostic",
        ]
        registry = [SimpleNamespace(name=n) for n in names]

        async def fake_get_tools():
            return registry

        monkeypatch.setattr(mcp_agent, "get_llm", lambda: llm)
        monkeypatch.setattr(mcp_agent, "get_mcp_tools", fake_get_tools)
        return llm

    return install


def step(**overrides):
    kwargs = dict(
        system_text="You are an agent.", human_text="Do the task.", history=[],
        allowed_tools=AGENT_MCP_TOOLS["repository_analyst"],
        round_count=0, disabled=False, repo_hint="octocat/hello", workspace_hint=None,
    )
    kwargs.update(overrides)
    return asyncio.run(run_agent_step(**kwargs))


def system_text_of(messages):
    return next(m.content for m in messages if isinstance(m, SystemMessage))


def test_step_binds_only_allowed_tools_and_returns_reply(wire):
    llm = wire(FakeLLM(reply=AIMessage(content="found it")))
    out = step(allowed_tools={"terminal__read_file", "github__search_code"})
    assert out.content == "found it"
    assert {t.name for t in llm.bound_tools} == {"terminal__read_file", "github__search_code"}
    assert llm.plain_calls == []


def test_step_never_binds_tools_outside_the_allowlist(wire):
    llm = wire(FakeLLM())
    step(allowed_tools={"terminal__read_file"})
    assert [t.name for t in llm.bound_tools] == ["terminal__read_file"]


def test_step_prompt_names_repo_tools_and_read_only_rule(wire):
    llm = wire(FakeLLM())
    step(allowed_tools={"terminal__read_file"}, repo_hint="octocat/hello")
    text = system_text_of(llm.bound_calls[0])
    assert "octocat/hello" in text
    assert "terminal__read_file" in text
    assert "only read and inspect" in text
    assert mcp_agent.TOOL_POLICY in text


def test_step_adds_workspace_hint_when_given(wire):
    llm = wire(FakeLLM())
    step(workspace_hint="demo-run-1")
    assert "'demo-run-1'" in system_text_of(llm.bound_calls[0])


def test_step_without_repo_hint_drops_github_tools(wire):
    llm = wire(FakeLLM())
    step(repo_hint=None)
    names = {t.name for t in llm.bound_tools}
    assert names and not any(n.startswith("github__") for n in names)
    assert "no GitHub remote" in system_text_of(llm.bound_calls[0])


def test_step_with_only_github_tools_and_no_repo_runs_without_tools(wire):
    llm = wire(FakeLLM())
    step(allowed_tools=AGENT_MCP_TOOLS["planner"], repo_hint=None)
    assert llm.bound_tools is None
    assert len(llm.plain_calls) == 1


def test_step_disabled_runs_without_tools_and_strips_history(wire):
    llm = wire(FakeLLM())
    history = [tool_call_ai(), tool_result()]
    step(disabled=True, history=history)
    assert llm.bound_tools is None
    sent = llm.plain_calls[0]
    assert not any(isinstance(m, ToolMessage) for m in sent)
    assert not any(getattr(m, "tool_calls", None) for m in sent)
    assert isinstance(sent[-1], HumanMessage)


def test_step_stops_using_tools_after_max_rounds(wire):
    llm = wire(FakeLLM())
    step(round_count=MAX_MCP_ROUNDS, history=[tool_call_ai(), tool_result()])
    assert llm.bound_tools is None
    assert not any(isinstance(m, ToolMessage) for m in llm.plain_calls[0])


def test_step_still_uses_tools_just_below_max_rounds(wire):
    llm = wire(FakeLLM())
    step(round_count=MAX_MCP_ROUNDS - 1)
    assert llm.bound_tools is not None


def test_step_raises_when_registry_has_no_permitted_tools(wire):
    wire(FakeLLM(), tool_names=["something__else"])
    with pytest.raises(RuntimeError, match="No permitted MCP tools"):
        step()


def test_step_recovers_from_invalid_tool_call(wire):
    llm = wire(FakeLLM(
        reply=AIMessage(content="fallback answer"),
        bound_errors=[bad_request("tool_use_failed: bad json")],
    ))
    out = step(history=[tool_call_ai(), tool_result()])
    assert out.content == "fallback answer"
    assert not any(isinstance(m, ToolMessage) for m in llm.plain_calls[0])


def test_step_recovers_from_request_tools_error(wire):
    wire(FakeLLM(bound_errors=[bad_request("Error in request.tools[0]")]))
    assert step().content == "ok"


def test_step_reraises_unrelated_bad_requests(wire):
    wire(FakeLLM(bound_errors=[bad_request("context length exceeded")]))
    with pytest.raises(BadRequestError):
        step()


def test_step_gives_placeholder_when_fallback_also_fails(wire):
    wire(FakeLLM(
        bound_errors=[bad_request("tool_use_failed")],
        plain_errors=[bad_request("Tool choice is none")],
    ))
    assert step().content == "No additional research was gathered."
