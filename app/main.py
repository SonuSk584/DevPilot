from dotenv import load_dotenv
load_dotenv()   # must run before the imports below

from fastapi import Depends, FastAPI
from app.api.routes.auth import current_user

from contextlib import asynccontextmanager
from app.api.routes import repo_chat


from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    health, chat, planner, repository, reviewer, ingestion,
    devpilot, devpilot_stream, devpilot_github, auth,
)
from app.core.config import settings
from app.mcp.registry import mcp_registry


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await mcp_registry.close()


app = FastAPI(
    title=settings.APP_NAME,
    description="Autonomous AI Coding Assistant",
    version="0.1.0",
    lifespan=lifespan,
)

# Cookies need explicit origins plus allow_credentials. Open the UI at http://localhost:5173.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

protected = [Depends(current_user)]

app.include_router(health.router)
app.include_router(auth.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1", dependencies=protected)
app.include_router(planner.router, prefix="/api/v1", dependencies=protected)
app.include_router(repository.router, prefix="/api/v1", dependencies=protected)
app.include_router(reviewer.router, prefix="/api/v1", dependencies=protected)
app.include_router(ingestion.router, prefix="/api/v1", dependencies=protected)
app.include_router(devpilot.router, prefix="/api/v1", dependencies=protected)
app.include_router(devpilot_stream.router, prefix="/api/v1")
app.include_router(devpilot_github.router, prefix="/api/v1")
app.include_router(repo_chat.router, prefix="/api/v1")
