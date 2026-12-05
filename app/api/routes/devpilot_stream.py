import asyncio
import json
import time
import uuid
from pathlib import Path
from groq import APIError

from fastapi import APIRouter
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from fastapi import APIRouter, Depends
from app.api.routes.auth import current_user

from app.core.checkpoint import get_checkpointer
from app.graph.workflow import build_devpilot_graph
from app.schemas.devpilot import DevPilotRequest, HumanApprovalRequest
from app.service.respository_ingestion import ingest_repository, WORKSPACE_ROOT
from app.service.workspace_manager import create_workspace
from app.service.rag.repository_indexer import index_repository

router = APIRouter()

HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(jsonable_encoder(data))}\n\n"


def final_payload(snap, thread_id: str) -> dict:
    v = snap.values
    interrupts = [i for t in snap.tasks for i in t.interrupts]
    plan = v.get("plan")
    app_res = v.get("application_result") or {}
    approval = None

    if interrupts:
        status, msg = "awaiting_human_approval", "Changes are ready for human approval."
        approval = interrupts[0].value
    elif plan and plan.task_summary.strip().upper().startswith("BLOCKER:"):
        status, msg = "stopped", plan.task_summary
    elif v.get("human_decision") == "reject":
        status, msg = "rejected", "Changes were rejected."
    elif v.get("human_decision") == "approve":
        ok = app_res.get("status") == "success"
        status = "completed" if ok else "stopped"
        msg = ("Changes applied to the original repository." if ok
               else "Approved, but applying failed: " + app_res.get("message", "unknown error"))
    else:
        status, msg = "stopped", "DevPilot finished without a result to approve."

    return {
        "repository_name": v.get("repository_name", ""),
        "task": v.get("task", ""),
        "thread_id": thread_id,
        "status": status,
        "plan": plan,
        "repository_analysis": v.get("repository_analysis"),
        "code_proposal": v.get("code_proposal"),
        "review_result": v.get("review_result"),
        "revision_count": v.get("revision_count", 0),
        "approval_request": approval,
        "diff_result": v.get("diff_result"),
        "application_result": v.get("application_result"),
        "message": msg,
    }


def error_detail(exc: Exception) -> str:
    status = getattr(exc, "status_code", None)
    if status in (413, 429):
        return f"The LLM provider is rate limited ({status}). Try again in a minute."
    if isinstance(exc, (ValueError, FileNotFoundError, NotADirectoryError)):
        return str(exc) or "Invalid request."
    return "DevPilot execution failed. Check the server log."


def describe(node: str, update) -> str:
    """One short human-readable line about what a node just did."""
    if not isinstance(update, dict):
        return ""
    msgs = update.get("messages") or []
    if not isinstance(msgs, list):
        msgs = []
    for m in reversed(msgs):
        calls = getattr(m, "tool_calls", None)
        if calls:
            return "calling " + ", ".join(c["name"] for c in calls)
    tools = [m.name for m in msgs if getattr(m, "type", "") == "tool" and getattr(m, "name", None)]
    if tools:
        return "got results from " + ", ".join(tools)
    if node == "coder" and update.get("code_proposal"):
        files = [c.file_path for c in update["code_proposal"].changes]
        return "proposed changes to " + ", ".join(files)
    if node == "patch_engine":
        return "patch " + str((update.get("patch_result") or {}).get("status", ""))
    if node == "code_executor":
        return "tests " + str((update.get("execution_result") or {}).get("status", ""))
    if node == "reviewer" and update.get("review_result"):
        return "approved" if update["review_result"].approved else "requested changes"
    if node == "planner" and update.get("plan"):
        return update["plan"].task_summary[:90]
    return ""


def token_parts(chunk):
    """Split a streamed LLM chunk into (kind, text) pieces."""
    parts = []
    reasoning = (getattr(chunk, "additional_kwargs", None) or {}).get("reasoning_content")
    if reasoning:
        parts.append(("think", reasoning))
    if isinstance(chunk.content, str) and chunk.content:
        parts.append(("out", chunk.content))
    for tc in getattr(chunk, "tool_call_chunks", None) or []:
        if tc.get("args"):
            parts.append(("out", tc["args"]))
        elif tc.get("name"):
            parts.append(("out", f"[{tc['name']}] "))
    return parts


async def run_stream(graph_input, thread_id: str, post=None):
    config = {"configurable": {"thread_id": thread_id}}
    buf: dict[tuple, str] = {}
    last_flush = time.monotonic()

    def flush():
        nonlocal last_flush
        events = [sse("token", {"node": n, "kind": k, "text": t}) for (n, k), t in buf.items()]
        buf.clear()
        last_flush = time.monotonic()
        return events

    try:
        async with get_checkpointer() as checkpointer:
            await checkpointer.setup()
            graph = build_devpilot_graph(checkpointer=checkpointer)

            async for mode, chunk_payload in graph.astream(
                graph_input, config=config, stream_mode=["updates", "messages"]
            ):
                if mode == "messages":
                    chunk, meta = chunk_payload
                    node = meta.get("langgraph_node", "")
                    for kind, text in token_parts(chunk):
                        buf[(node, kind)] = buf.get((node, kind), "") + text
                    if time.monotonic() - last_flush > 0.12:
                        for ev in flush():
                            yield ev
                else:
                    for ev in flush():
                        yield ev
                    for node, update in chunk_payload.items():
                        if node != "__interrupt__":
                            yield sse("stage", {"node": node, "detail": describe(node, update)})

            for ev in flush():
                yield ev
            snap = await graph.aget_state(config)
            result = final_payload(snap, thread_id)
            if post:
                result = await post(snap, result)
            yield sse("result", result)
    except Exception as exc:
        print(f"Stream failed: {type(exc).__name__}: {exc}")
        yield sse("error", {"detail": error_detail(exc)})

@router.post("/run-devpilot/stream")
async def run_devpilot_stream(request: DevPilotRequest, user: dict = Depends(current_user)):
    async def gen():
        thread_id = uuid.uuid4().hex
        yield sse("stage", {"node": "setup", "detail": "preparing an isolated workspace"})
        try:
            workspace = await asyncio.to_thread(create_workspace, request.repository_name)
            rel = Path(workspace["workspace_path"]).relative_to(WORKSPACE_ROOT)
            repository = await asyncio.to_thread(ingest_repository, str(rel))
            await asyncio.to_thread(index_repository, workspace["workspace_path"])
        except Exception as exc:
            yield sse("error", {"detail": error_detail(exc)})
            return

        initial_state = {
            "task": request.task,
            "repository_context": repository["context"],
            "file_inventory": repository["file_inventory"],
            "workspace_path": workspace["workspace_path"],
            "original_project_path": workspace["original_project_path"],
            "workspace_id": workspace["workspace_id"],
            "repository_name": request.repository_name,
            "original_head_commit": workspace["original_head_commit"],
            "mcp_tool_call_count": 0,
        }
        async for event in run_stream(initial_state, thread_id):
            yield event

    return StreamingResponse(gen(), media_type="text/event-stream", headers=HEADERS)


@router.post("/run-devpilot/{thread_id}/approval/stream")
async def approval_stream(thread_id: str, request: HumanApprovalRequest, user: dict = Depends(current_user)):
    resume = Command(resume={
        "decision": request.decision,
        "feedback": request.feedback.strip(),
    })
    return StreamingResponse(
        run_stream(resume, thread_id), media_type="text/event-stream", headers=HEADERS
    )