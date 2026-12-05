<p align="center">
  <img src="assets/banner.svg" alt="DevPilot" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/SonuSk584/DevPilot/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/SonuSk584/DevPilot/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" />
  <img alt="LangGraph" src="https://img.shields.io/badge/LangGraph-1C3C3C?style=flat-square&logo=langchain&logoColor=white" />
  <img alt="MCP" src="https://img.shields.io/badge/MCP-tools-6E56CF?style=flat-square" />
  <img alt="React" src="https://img.shields.io/badge/React-61DAFB?style=flat-square&logo=react&logoColor=black" />
  <img alt="Tailwind" src="https://img.shields.io/badge/Tailwind-v4-06B6D4?style=flat-square&logo=tailwindcss&logoColor=white" />
  <img alt="Docker" src="https://img.shields.io/badge/Docker-sandbox-2496ED?style=flat-square&logo=docker&logoColor=white" />
  <img alt="License" src="https://img.shields.io/badge/License-MIT-22c55e?style=flat-square" />
</p>

<h3 align="center">Describe a change. A team of AI agents plans, codes, tests and reviews it.<br/>You approve, and DevPilot opens the pull request.</h3>

<p align="center">
  <a href="#getting-started">Getting started</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#how-a-build-works">How it works</a> ·
  <a href="#testing-and-ci">Testing</a> ·
  <a href="#evaluation">Evaluation</a> ·
  <a href="#security-model">Security</a> ·
  <a href="AGENTS.md">AGENTS.md</a> ·
  <a href="docs/ARCHITECTURE.md">Deep dive</a>
</p>

<p align="center">
  <img src="docs/images/demo.gif" alt="DevPilot demo" width="90%" />
</p>

---

## At a glance

| | |
|---|---|
| **What it does** | Turns a plain-English task into a reviewed, tested pull request on a public GitHub repository. |
| **How** | A LangGraph state machine of five specialised agents, optional MCP tools, hybrid code retrieval and a Docker test sandbox. |
| **Human in the loop** | Nothing is pushed until you approve. Feedback loops back through the agents. |
| **Stack** | FastAPI, LangGraph, Groq, MCP, ChromaDB, SQLite, React, Tailwind. |
| **Status** | Working end to end on small Python repositories. Runs locally. |
| **Quality** | pytest unit tests and GitHub Actions CI on every push, plus a reproducible evaluation harness in [`eval/`](eval/). |

## Features

<table>
<tr>
<td width="50%" valign="top">

**Agents and workflow**
- Planner, Repository Analyst, Coder, Reviewer and Retry Intelligence
- Blocker detection: a task that names things missing from the repo stops with a clear message
- Automatic retries with failure diagnosis
- Human approval gate: approve, reject or send feedback

**Reliable code generation**
- The Coder returns anchored find/replace edits instead of whole files
- Edits are applied to the git baseline, matched exactly once and syntax-checked
- Small output keeps free-tier models from truncating

</td>
<td width="50%" valign="top">

**Tools and context**
- MCP terminal server (read files, list directories, git status)
- GitHub MCP server (read-only code search, commits, file contents)
- ChromaDB vectors plus BM25, isolated per repository
- Code-aware embeddings (`jina-embeddings-v2-base-code`)

**Product experience**
- Live pipeline, streamed model output and a timestamped activity log
- Claude-style sidebar with Builds and Chats history
- Chat with any public repo, with source chips and saved conversations
- Reload-safe: runs waiting for approval reopen automatically
- Optional LangSmith tracing

</td>
</tr>
</table>

## Screenshots

> Add your own captures to `docs/images/` using these file names.

| Sign in | Build in progress | Approval |
|---|---|---|
| ![Sign in](docs/images/login.png) | ![Build](docs/images/build.png) | ![Approval](docs/images/approval.png) |

| Chat with a repo | Pull request opened by DevPilot |
|---|---|
| ![Chat](docs/images/chat.png) | ![Pull request](docs/images/pull-request.png) |

## Architecture

### System overview

```mermaid
flowchart LR
    User([User]) --> UI["React UI<br/>sidebar, build, chat"]
    UI -- "REST + SSE" --> API["FastAPI<br/>auth, run, chat"]

    subgraph Backend
        API --> Graph["LangGraph workflow<br/>planner, analyst, coder, reviewer"]
        API --> Chat["Repo chat service"]
        Graph --> LLM["LLM provider<br/>Groq"]
        Graph --> MCP["MCP client registry"]
        Graph --> RAG["RAG pipeline"]
        Graph --> Sandbox["Docker sandbox<br/>tests"]
        Chat --> RAG
        Chat --> LLM
        API --> Store[("SQLite<br/>sessions, runs, chats")]
        Graph --> Ckpt[("SQLite<br/>graph checkpoints")]
    end

    MCP --> Term["Terminal MCP server<br/>FastMCP, stdio"]
    MCP --> GH["GitHub MCP server<br/>read-only"]
    RAG --> Chroma[("ChromaDB<br/>vectors")]
    RAG --> Embed["fastembed<br/>code embeddings"]
    API --> Publish["GitHub REST and git<br/>fork, push, pull request"]
    Graph -. traces .-> LS["LangSmith<br/>optional"]
```

### Agent workflow

Each agent has an optional **research** step (a bounded tool loop) followed by the agent itself. Tool results are summarised into state and the message history is wiped between phases, so one agent never inherits another's tool calls.

```mermaid
flowchart TD
    S([START]) --> PM[planner_mcp]
    PM <--> TE{{mcp_tool_executor}}
    PM --> P[planner]
    P -- "BLOCKER" --> E([END])
    P --> AM[repository_analyst_mcp]
    AM <--> TE
    AM --> A[repository_analyst]
    A --> CM[coder_mcp]
    CM <--> TE
    CM --> C[coder]
    C --> PE[patch_engine]
    PE -- "patch ok" --> D[diff_manager]
    PE -- "patch failed" --> RI[repository_reindex]
    D --> X["code_executor<br/>Docker tests"]
    X -- "environment error" --> E
    X --> RM[reviewer_mcp]
    RM <--> TE
    RM --> R[reviewer]
    R -- "approved" --> H{{human_approval}}
    R -- "changes needed" --> AR[attempt_recorder]
    AR --> RT[retry_intelligence]
    H -- "approve" --> AP[apply_changes]
    AP --> E
    H -- "request changes" --> RT
    H -- "reject" --> E
    RT -- "retry" --> RI
    RI --> CM
    RT -- "verify" --> V[verification]
    V --> RT
    RT -- "stop" --> E
```

### Pull request flow

```mermaid
sequenceDiagram
    actor U as User
    participant UI as React UI
    participant API as FastAPI
    participant G as LangGraph
    participant GH as GitHub

    U->>UI: Sign in with GitHub
    UI->>API: OAuth login
    API->>GH: Exchange code for token
    API-->>UI: HttpOnly session cookie (token stays on the server)
    U->>UI: Repo URL and task
    UI->>API: POST /github/run/stream
    API->>GH: Validate URL, shallow clone
    API->>G: Start run
    G-->>UI: Live stages, tokens and log (SSE)
    G-->>UI: Plan, review, diff (awaiting approval)
    U->>UI: Approve
    UI->>API: POST /approval/stream
    API->>G: Resume with the decision
    G->>API: Apply approved changes to the clone
    API->>GH: Fork if needed, push branch, open pull request
    API-->>UI: Pull request link
```

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## How a build works

| Step | What happens |
|---|---|
| **1. Setup** | The URL is validated (`https://github.com/owner/repo` only), the repo is checked for visibility and size, shallow-cloned into an isolated workspace and indexed. |
| **2. Plan** | The Planner writes a short plan and a file allow-list. A task that does not match the repo produces a `BLOCKER:` plan and the run ends. |
| **3. Analyse** | The Analyst combines retrieved code chunks with optional tool calls into a structured analysis. |
| **4. Code** | The Coder returns edits. They are expanded against the git baseline and syntax-checked. A missed anchor is retried with the real file text. |
| **5. Verify** | The patch is applied, a diff is produced and tests run in Docker. |
| **6. Review** | The Reviewer compares diff and test results with your task. A rejection goes to Retry Intelligence, which decides to retry, verify or stop. |
| **7. Approve** | You see the plan, review and a coloured diff. Feedback loops back through the agents. |
| **8. Publish** | On approval DevPilot forks if needed, pushes a `devpilot/...` branch, opens the pull request and deletes its temporary folders. |

## Using the app

- **Sidebar.** *New build* and *New chat* buttons, a **Builds** list with status dots and PR links, and a **Chats** list. Click any item to reopen it.
- **Build view.** Task box, then the progress pipeline, then the live model output beside the activity log, then results.
- **Chat view.** Pick a repository, ask questions, and get answers grounded in the code and README, with file and line chips. The repository is locked per chat, like a project.
- **Reload safety.** History comes from the database. A build waiting for approval reopens by itself.

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python, FastAPI, Pydantic v2, Uvicorn |
| Orchestration | LangGraph (state graph, interrupts, SQLite checkpointer), LangChain |
| LLM | Groq, `openai/gpt-oss-120b` by default |
| Tools | Model Context Protocol: FastMCP terminal server and GitHub MCP server |
| Retrieval | ChromaDB, fastembed (`jinaai/jina-embeddings-v2-base-code`), BM25 |
| Persistence | SQLite for checkpoints, sessions, runs and chats. Tokens are Fernet-encrypted |
| Sandbox | Docker |
| Auth | GitHub OAuth, HttpOnly session cookie |
| Frontend | React, Vite, Tailwind CSS v4, lucide-react, react-markdown |
| Quality | pytest, GitHub Actions |
| Observability | LangSmith (optional) |

## Getting started

### Prerequisites

- Python 3.11+ (developed on 3.14)
- Node.js 22 (older versions cannot run Vite or Tailwind v4)
- Docker (test sandbox) and git
- A [Groq API key](https://console.groq.com)
- A GitHub [OAuth app](https://github.com/settings/developers) and a read-only GitHub token for the GitHub MCP tools

### 1. Install the backend

```bash
git clone https://github.com/SonuSk584/DevPilot.git
cd DevPilot

python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Create the GitHub OAuth app

On GitHub: **Settings, Developer settings, OAuth Apps, New OAuth App**.

| Field | Value |
|---|---|
| Homepage URL | `http://localhost:5173` |
| Authorization callback URL | `http://localhost:8000/api/v1/auth/github/callback` |

For local development untick **Expire user access tokens**. Copy the client ID and generate a client secret.

### 3. Configure

```bash
cp .env.example .env
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Paste the printed key into `SESSION_KEY`, fill in the rest (see [Configuration](#configuration)) and never commit `.env`.

### 4. Run

```bash
# terminal 1, from the repo root
uvicorn app.main:app --reload --reload-dir app

# terminal 2
cd frontend
cp .env.example .env
npm install
npm run dev
```

Open **http://localhost:5173**. Use `localhost`, not `127.0.0.1`, or the session cookie will not be sent. The first backend start downloads the embedding model (about 640 MB) into `~/.cache/devpilot-models`.

### 5. Try it

1. Create a small public repo you own, for example a tiny FastAPI app with a passing test.
2. Sign in, paste the repo URL and run: `Add a GET /api/notes/count endpoint and tests for it.`
3. Watch the pipeline, read the diff and click **Approve & open PR**.

## Configuration

Set these in the backend `.env` (see [.env.example](.env.example)).

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY`, `GROQ_MODEL` | LLM access and model name |
| `GITHUB_TOKEN` | Read-only token for the GitHub MCP tools |
| `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | OAuth app credentials |
| `FRONTEND_URL` | Where OAuth redirects after login (`http://localhost:5173`) |
| `SESSION_KEY` | Fernet key that encrypts stored GitHub tokens |
| `USE_PREBUILT_IMAGE` | Use a prebuilt Docker image for tests instead of installing dependencies per run |
| `DEVPILOT_TERMINAL_ROOT` | Folder the terminal MCP server may read. Must contain your workspaces |
| `FASTEMBED_CACHE_PATH` | Where the embedding model is cached |
| `HF_TOKEN` (optional) | Removes Hugging Face download warnings |
| `LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT` | Optional tracing |

The workspace root used by ingestion and `DEVPILOT_TERMINAL_ROOT` must point to the same place. Check `app/mcp/server_config.py` and `app/service/respository_ingestion.py` for the values on your machine.

## Where data is stored

Everything is local to the machine that runs the backend. The browser only holds a session cookie.

| Data | Location |
|---|---|
| Chats, builds, sessions (token encrypted) | `data/devpilot_app.db` |
| Agent run state (lets paused runs resume) | `data/devpilot_checkpoints.db` |
| Code index | `data/chroma_db/` (relative to where uvicorn starts, so start it from the repo root) |
| Embedding model | `~/.cache/devpilot-models/` or `FASTEMBED_CACHE_PATH` |
| Temporary clones | `<workspace root>/.devpilot/sources`, `workspaces`, `chat` |

All of `data/` and `.devpilot/` is gitignored. Changing `SESSION_KEY` signs everyone out. Deleting the app database erases all history.

## API overview

All routes live under `/api/v1` and need a signed-in session unless noted.

| Method | Path | Purpose |
|---|---|---|
| GET | `/auth/github/login`, `/auth/github/callback` | OAuth (public) |
| GET | `/auth/me` | Current user |
| POST | `/auth/logout` | End the session |
| POST | `/github/run/stream` | Start a build (SSE) |
| POST | `/github/run/{thread_id}/approval/stream` | Approve, reject or request changes (SSE) |
| GET | `/github/runs`, `/github/runs/{thread_id}` | Build history |
| GET, POST | `/github/chats` | List or create repo chats |
| GET, DELETE | `/github/chats/{chat_id}` | Open or delete a chat |
| POST | `/github/chat/stream` | Ask a question in a chat (SSE) |
| POST | `/run-devpilot/stream` | Build against a local workspace repo (SSE) |

Server-sent events: `stage` (a node finished), `token` (live model output), `status`, `sources`, `result` and `error`.

## Project structure

```text
DevPilot/
├── app/
│   ├── api/routes/        # auth, GitHub runs, streaming, repo chat, legacy routes
│   ├── core/              # settings, checkpointer, app store (sessions, runs, chats)
│   ├── graph/             # LangGraph nodes, workflow, state, patch guard
│   ├── mcp/               # MCP registry, tool adapter, terminal server
│   ├── prompt/            # one system prompt per agent
│   ├── schemas/           # Pydantic models for plans, edits, reviews, requests
│   ├── service/           # llm, edit expander, GitHub publish, RAG, sandbox, patching
│   └── main.py
├── frontend/
│   └── src/               # App, Sidebar, ChatPanel, api, ui
├── tests/                 # pytest unit tests (no network, LLM or Docker)
├── eval/                  # evaluation harness: fixed tasks, runner, results
├── docs/                  # architecture notes and screenshots
├── assets/                # logo and banner
├── .github/workflows/     # CI
├── AGENTS.md              # guide for AI coding agents and agent reference
└── README.md
```

## Testing and CI

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

The tests are fast unit tests. They never call an LLM, GitHub or Docker: HTTP is mocked, git runs against temporary repositories, and dummy settings are injected in `tests/conftest.py`.

| Area | What is verified |
|---|---|
| URL validation | Valid GitHub URLs pass. `file://`, `ssh://`, look-alike hosts and internal addresses are rejected |
| GitHub client | Repo checks (missing, private, too large, rate limited), token scrubbing, branch push to a local remote, safe cleanup |
| Edit expander | Anchor matching, ambiguity, syntax checks, create and delete, baseline-from-git behaviour |
| Patch engine | Path traversal, symlinks, duplicates, size limits, full rollback on failure |
| Schemas | No list size limits that providers would enforce, trimming validators, blocker plans |

GitHub Actions runs the backend tests and the frontend build on every push and pull request.

## Evaluation

Unit tests show that the parts work. The evaluation measures whether the whole pipeline delivers. [`eval/`](eval/) holds a fixed task set and a runner that drives a running backend through its real HTTP API, approves automatically at the human gate and records what happened.

**Setup.** Ten tasks run against a small public FastAPI notes app. Every run starts from the same `main` branch, so tasks are independent of each other.

| Level | Tasks | What it exercises |
|---|---|---|
| Easy | 3 | One-file changes: a docs section, a docstring, a small endpoint |
| Medium | 4 | A new endpoint plus tests across two files |
| Hard | 2 | Multi-requirement changes that must keep existing tests passing, such as pagination with validation and a response header, or adding note ids, which breaks the existing exact-JSON tests |
| Blocker | 1 | A task that names a file that does not exist. The correct outcome is to stop, not to invent code |

**Success definition.**

- A change task passes only if the run reaches the approval gate, is approved automatically, and a pull request is opened.
- The blocker task passes if the Planner stops with a `BLOCKER:` plan and no pull request is opened.
- Anything else is recorded as a failure with its reason, for example `stopped`, `publish_failed` or `rate_limited`.

**Metrics.** Pass rate overall and per difficulty level, median Coder attempts for passing runs, and wall-clock time per task. "Coder attempts" counts how many times the `coder` node completed during a run.

**Reproduce it.**

```bash
# backend running, signed in once in the browser
export EVAL_SESSION_COOKIE=<value of the dp_session cookie>
export EVAL_REPO_URL=https://github.com/<you>/<demo-repo>
python eval/run_eval.py                       # all tasks
python eval/run_eval.py --only readme-usage   # a single task
```

Results are written to `eval/RESULTS.md` and `eval/results.json`. The runner pauses between tasks and retries after rate-limit errors, because the free Groq tier throttles requests.

**Scope.** This is a small, fixed task set on a tiny repository with one model. Treat the numbers as an indication of reliability, not as a general benchmark. Each published table should list the date and model it was produced with.

<!-- After a full run, paste the table from eval/RESULTS.md here, with the date and model. -->

## Security model

- **Agents are read-only.** The GitHub MCP connection is read-only and terminal tools cannot write. Forking, pushing and opening a PR are plain code that runs only after human approval.
- **Tokens never reach the browser.** The GitHub token is stored server-side, encrypted with Fernet. The browser holds an HttpOnly cookie.
- **Strict input validation.** Only `https://github.com/owner/repo` is accepted, plus size and file-count limits.
- **Tokens stay out of git config and logs.** They are passed per command and scrubbed from error messages.
- **Untrusted code runs in Docker,** never on the host.
- **Per-user ownership checks** on runs and chats.

See [SECURITY.md](SECURITY.md) for reporting and the production hardening checklist.

## Deployment

DevPilot is built to run on your own machine. It needs a Docker daemon, a persistent disk, roughly 4 GB of RAM for the embedding model and long-lived streaming connections, which most free hosting tiers do not provide. For demos, serve it locally and share it through a temporary tunnel.

For production, use a small VM with a persistent volume, HTTPS, a single uvicorn worker and an allow-list of GitHub users. At larger scale, move to Postgres, run builds as background jobs and isolate test execution. The hardening checklist is in [SECURITY.md](SECURITY.md).

## Known limitations

- **Public repositories only.** Private repos need a wider OAuth scope and per-user MCP sessions.
- **Python-centric indexing.** Code chunks come from Python files. Other languages rely on the file list and README.
- **Small and medium repos.** About 100 MB and 400 files, with prompts budgeted for an 8k-token request on Groq's free tier.
- **Tests depend on the repo.** Projects needing databases, services or unusual toolchains may fail the test step for environment reasons.
- **Builds stop if the tab closes.** Runs are streamed, not queued in the background.
- **Development-grade defaults.** OAuth state is held in memory and the cookie is not `Secure` until you serve HTTPS.
- **Small evaluation.** The benchmark covers a fixed set of tasks on a tiny repository, so it does not show how DevPilot behaves on large or unusual codebases.

## Roadmap

- [ ] Background job queue so builds survive closed tabs
- [ ] Private repositories with per-user MCP sessions
- [ ] Multi-language chunking for retrieval
- [ ] Docker Compose for one-command setup
- [x] Evaluation harness (`eval/`)
- [ ] Publish pass-rate results and extend the task set to larger repositories
- [ ] Tests for the app store, auth routes and agent helpers
- [ ] OAuth token refresh, or a GitHub App for finer permissions
- [ ] Per-run scoping of terminal tools

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first. If you use an AI coding agent, point it at [AGENTS.md](AGENTS.md).

## License

Released under the [MIT License](LICENSE).
