import asyncio
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.api.routes.auth import current_user
from app.api.routes.devpilot_stream import HEADERS, sse
from app.core import store
from app.service.github_publish import fetch_repo, parse_repo_url
from app.service.llm import get_llm
from app.service.rag.rag_pipeline import retrieve_relevant_chunks
from app.service.repo_chat import ensure_chat_repo, repo_overview
from app.service.respository_ingestion import WORKSPACE_ROOT

router = APIRouter()
_locks: dict[str, asyncio.Lock] = {}

SYSTEM = """You are DevPilot's repository guide. You answer questions about ONE GitHub repository: {name}.

RULES
- Use only the repository material below (file list, README, code excerpts).
- If the answer is not in the material, say you can't see it. Never invent files, functions or behavior.
- If the question is not about this repository, politely say you only answer questions about {name}.
- Mention the file (and line range when known) your answer comes from.
- Be concise. Use short lists and code snippets where helpful.

FILE LIST
{tree}

README (start)
{readme}

CODE EXCERPTS
{code}
"""


class NewChat(BaseModel):
    repo_url: str = Field(min_length=10, max_length=200)


class ChatRequest(BaseModel):
    chat_id: str = Field(min_length=8, max_length=64)
    question: str = Field(min_length=2, max_length=1000)


@router.get("/github/chats")
def chats(user: dict = Depends(current_user)):
    return store.list_chats(user["login"])


@router.post("/github/chats")
def new_chat(body: NewChat, user: dict = Depends(current_user)):
    try:
        owner, repo = parse_repo_url(body.repo_url)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return store.create_chat(uuid.uuid4().hex, user["login"], f"https://github.com/{owner}/{repo}")


@router.get("/github/chats/{chat_id}")
def open_chat(chat_id: str, user: dict = Depends(current_user)):
    chat = store.get_chat(chat_id, user["login"])
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found.")
    return {"chat": chat, "messages": store.get_messages(chat_id)}


@router.delete("/github/chats/{chat_id}")
def remove_chat(chat_id: str, user: dict = Depends(current_user)):
    store.delete_chat(chat_id, user["login"])
    return {"ok": True}


@router.post("/github/chat/stream")
async def chat_stream(request: ChatRequest, user: dict = Depends(current_user)):
    chat = store.get_chat(request.chat_id, user["login"])
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found.")

    async def gen():
        try:
            owner, repo = parse_repo_url(chat["repo_url"])
            earlier = store.get_messages(chat["id"])[-6:]   # context BEFORE this question
            store.add_message(chat["id"], "user", request.question)
            store.set_chat_title(chat["id"], request.question)

            yield sse("status", {"detail": "Preparing the repository (the first time can take a minute)…"})
            lock = _locks.setdefault(f"{owner}/{repo}", asyncio.Lock())
            async with lock:
                await fetch_repo(owner, repo, user["token"])
                path = await asyncio.to_thread(
                    ensure_chat_repo, owner, repo, user["token"], WORKSPACE_ROOT)
            tree, readme = await asyncio.to_thread(repo_overview, path)

            query = request.question
            prev_q = [m["content"] for m in earlier if m["role"] == "user"]
            if prev_q:
                query = prev_q[-1] + "\n" + query
            chunks = await asyncio.to_thread(
                lambda: retrieve_relevant_chunks(
                    query=query, repository_id=str(Path(path).resolve()), top_k=6))

            code = "\n\n".join(
                f"FILE: {c['file_path']} (lines {c['line_start']}-{c['line_end']})\n{c['content'][:1200]}"
                for c in chunks
            ) or "(no matching code excerpts)"

            messages = [SystemMessage(content=SYSTEM.format(
                name=f"{owner}/{repo}", tree=tree, readme=readme or "(none)", code=code))]
            for m in earlier:
                cls = HumanMessage if m["role"] == "user" else AIMessage
                messages.append(cls(content=m["content"][:1500]))
            messages.append(HumanMessage(content=request.question))

            answer = ""
            async for part in get_llm(reasoning_effort="low").astream(messages):
                if isinstance(part.content, str) and part.content:
                    answer += part.content
                    yield sse("token", {"text": part.content})

            seen, items = set(), []
            for c in chunks:
                key = (c["file_path"], c["line_start"])
                if key not in seen:
                    seen.add(key)
                    items.append({"file": c["file_path"], "lines": f"{c['line_start']}-{c['line_end']}"})
            if answer.strip():
                store.add_message(chat["id"], "assistant", answer, items)
            yield sse("sources", {"items": items})
        except (ValueError, RuntimeError) as exc:
            yield sse("error", {"detail": str(exc)})
        except Exception as exc:
            print(f"Chat failed: {type(exc).__name__}: {exc}")
            status = getattr(exc, "status_code", None)
            yield sse("error", {"detail": "The model is rate limited. Try again in a minute."
                                if status in (413, 429) else "Chat failed. Check the server log."})

    return StreamingResponse(gen(), media_type="text/event-stream", headers=HEADERS)