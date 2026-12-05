import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.api.routes.auth import current_user
from app.api.routes.devpilot_stream import HEADERS, error_detail, run_stream, sse
from app.core import store
from app.schemas.devpilot import HumanApprovalRequest
from app.service.github_publish import (
    cleanup, fetch_repo, parse_repo_url, prepare_workspace, publish_pr,
)
from app.service.rag.repository_indexer import index_repository
from app.service.respository_ingestion import WORKSPACE_ROOT, ingest_repository

router = APIRouter()


class GithubRunRequest(BaseModel):
    repo_url: str = Field(min_length=10, max_length=200)
    task: str = Field(min_length=5, max_length=2000)


def make_post(user: dict):
    """Runs when a graph run ends: opens the PR after approval, saves the run, cleans up."""
    async def post(snap, payload: dict) -> dict:
        v = snap.values
        if payload["status"] == "completed" and v.get("repo_url"):
            try:
                review = v.get("review_result")
                pr = await publish_pr(
                    v["repo_url"], v["original_project_path"], v["task"],
                    review.summary if review else "", user["token"], user["login"],
                )
                payload["pull_request"] = pr
                payload["message"] = "Pull request opened."
            except Exception as exc:
                payload["publish_error"] = str(exc)[:300]
                payload["message"] = "Changes were approved, but opening the pull request failed."
        if payload["status"] != "awaiting_human_approval":
            cleanup(WORKSPACE_ROOT, v.get("workspace_path"), v.get("original_project_path"))
        store.save_run(
            payload["thread_id"], user["login"], v.get("repo_url", ""),
            v.get("task", ""), payload["status"], payload,
        )
        return payload
    return post


@router.get("/github/runs")
def my_runs(user: dict = Depends(current_user)):
    return store.list_runs(user["login"])


@router.get("/github/runs/{thread_id}")
def one_run(thread_id: str, user: dict = Depends(current_user)):
    run = store.get_run(thread_id, user["login"])
    if not run or not run["result"]:
        raise HTTPException(status_code=404, detail="Run not found.")
    return run["result"]


@router.post("/github/run/stream")
async def run_github(request: GithubRunRequest, user: dict = Depends(current_user)):
    async def gen():
        thread_id = uuid.uuid4().hex
        yield sse("stage", {"node": "setup", "detail": "cloning the repository"})
        try:
            owner, repo = parse_repo_url(request.repo_url)
            await fetch_repo(owner, repo, user["token"])
            ws = await prepare_workspace(owner, repo, user["token"], WORKSPACE_ROOT)
            rel = Path(ws["workspace_path"]).relative_to(WORKSPACE_ROOT)
            repository = await asyncio.to_thread(ingest_repository, str(rel))
            await asyncio.to_thread(index_repository, ws["workspace_path"])
        except (ValueError, RuntimeError) as exc:
            yield sse("error", {"detail": str(exc)})
            return
        except Exception as exc:
            yield sse("error", {"detail": error_detail(exc)})
            return

        repo_url = f"https://github.com/{owner}/{repo}"
        store.save_run(thread_id, user["login"], repo_url, request.task, "running")
        state = {
            "task": request.task,
            "repository_context": repository["context"],
            "file_inventory": repository["file_inventory"],
            "repository_name": repo,
            "repo_url": repo_url,
            "mcp_tool_call_count": 0,
            **ws,
        }
        async for event in run_stream(state, thread_id, make_post(user)):
            if event.startswith("event: error"):
                store.save_run(thread_id, user["login"], repo_url, request.task, "error")
            yield event

    return StreamingResponse(gen(), media_type="text/event-stream", headers=HEADERS)


@router.post("/github/run/{thread_id}/approval/stream")
async def github_approval(thread_id: str, request: HumanApprovalRequest,
                          user: dict = Depends(current_user)):
    if not store.get_run(thread_id, user["login"]):
        raise HTTPException(status_code=403, detail="This run does not belong to you.")
    resume = Command(resume={
        "decision": request.decision,
        "feedback": request.feedback.strip(),
    })
    return StreamingResponse(
        run_stream(resume, thread_id, make_post(user)),
        media_type="text/event-stream", headers=HEADERS,
    )