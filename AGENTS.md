# AGENTS.md

Guidance for AI coding agents (and humans) working in this repository. It has two parts:

1. [Working in this repo](#part-1-working-in-this-repo): setup, commands, conventions and boundaries.
2. [The agents inside DevPilot](#part-2-the-agents-inside-devpilot): what each runtime agent does, its inputs, outputs and tools.

## Part 1: Working in this repo

### Overview

DevPilot is a FastAPI + LangGraph backend with a React frontend. A graph of LLM agents plans, codes, tests and reviews a change to a GitHub repository, pauses for human approval, then opens a pull request.

### Setup

```bash
# backend (Python 3.11+, developed on 3.14)
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env            # then fill in the values

# frontend (Node 22)
cd frontend && cp .env.example .env && npm install
```

### Run

```bash
# from the repo root
uvicorn app.main:app --reload --reload-dir app

# from frontend/
npm run dev        # http://localhost:5173
```

Always start uvicorn from the repo root. Some paths (for example the ChromaDB folder) are relative. Always open the UI at `localhost`, not `127.0.0.1`.

### Verify your change

Run these before every commit. CI runs the same checks on every push and pull request.

```bash
python -m pytest                 # unit tests, no network, LLM or Docker
python -c "import app.main"      # the backend imports cleanly
cd frontend && npm run lint && npm run build
```

For a behaviour change, also run an end-to-end build against a small public demo repo you own and confirm that the pipeline reaches the approval screen. Do not claim a change works without having run something.

### Repository map

| Path | What lives there |
|---|---|
| `app/graph/workflow.py` | Graph wiring and routers. Add nodes and edges here. |
| `app/graph/nodes.py` | Node implementations (planner, analyst, coder, reviewer, executor, MCP steps). |
| `app/graph/state.py` | `DevPilotState`. A node can only write keys declared here. |
| `app/service/llm.py` | Model factory and one chain per agent. |
| `app/service/mcp_agent.py` | The bounded tool-call loop shared by all research steps. |
| `app/service/edit_expander.py` | Turns the Coder's anchored edits into full file contents. |
| `app/service/github_publish.py` | URL validation, clone, fork, push, pull request, cleanup. |
| `app/service/rag/` | Chunking, embeddings, ChromaDB store, retrieval. |
| `app/mcp/` | MCP tool registry, config and the terminal server. |
| `app/prompt/` | System prompts, one file per agent. |
| `app/schemas/` | Pydantic schemas for structured LLM output and API models. |
| `app/api/routes/` | HTTP routes. Streaming logic is in `devpilot_stream.py`. |
| `app/core/` | Settings, graph checkpointer, SQLite store for sessions, runs and chats. |
| `frontend/src/` | `App.jsx` (build view), `ChatPanel.jsx`, `Sidebar.jsx`, `api.js`. |
| `tests/` | pytest unit tests and shared fixtures in `conftest.py`. |
| `eval/` | Evaluation harness: `tasks.json`, `run_eval.py`, generated results. |
| `.github/workflows/` | CI: backend tests and frontend build. |
| `docs/` | Architecture notes and screenshots. |

### Conventions

**Backend**

- Python with type hints. Pydantic v2 only: `model_dump()`, `field_validator`. No `.dict()` or `@validator`.
- Async by default for I/O. Run blocking work (git, file system, indexing) with `asyncio.to_thread`.
- Never use `max_length` or `min_length` on **list** fields of schemas the LLM fills in. Groq turns them into `maxItems` and rejects the whole call. Trim in a `field_validator` instead.
- Give schema fields defaults where possible, so a missing field does not fail structured output.
- When a node returns a new state key, add it to `DevPilotState`, or LangGraph silently drops it.
- A research step must never leave tool calls in `messages` for a call that has no tools bound. Use `strip_tool_history` and `end_research_phase()`.
- Keep prompts under the 8,000-token request budget of Groq's free tier. Use the `truncate` helper and the constants at the top of `nodes.py`.
- Any custom class stored in graph state must be listed in `ALLOWED_MODELS` in `app/core/checkpoint.py`, including nested classes.
- Prompts are `ChatPromptTemplate` strings. Do not put literal `{` or `}` in them.

**Frontend**

- Plain JavaScript (JSX), Tailwind v4 utility classes, theme tokens defined in `src/index.css`.
- Shared class strings live in `src/ui.js`.
- Respect `prefers-reduced-motion`: every animated element has a `motion-reduce` fallback.
- Streaming goes through `streamRun` in `src/api.js` (POST plus server-sent events). `EventSource` cannot POST.

**Git**

- Small, focused commits with imperative messages.
- Do not commit `.env`, `data/`, `.devpilot/`, `venv/`, `node_modules/`, logs, session cookies or scratch scripts (`/test.py`, `/test_*.py` at the repo root). The `tests/` folder is committed.

### Testing conventions

- Every behaviour change in `app/` comes with a test in `tests/`. Bug fixes get a test that fails without the fix.
- Tests must be deterministic and free: never call an LLM, GitHub or Docker. Mock HTTP, use fake LLM objects and run git against temporary repositories.
- Settings come from dummy environment variables set in `tests/conftest.py`. If a new setting is required at import time, add a dummy value there.
- Do not import `app.main` or `app.graph` in a test. They load the embedding model, which is slow and downloads about 640 MB.
- Use `tmp_path` and fixtures for the file system and the SQLite database. Tests must not touch `data/`.
- Keep tests small and named after the behaviour they check, for example `test_rejects_path_traversal`.

### Evaluation

`eval/` measures the whole pipeline on a fixed task set. It is separate from `pytest`: it needs a running backend, a signed-in session and real Groq calls, so CI never runs it.

```bash
export EVAL_SESSION_COOKIE=<dp_session cookie>
export EVAL_REPO_URL=https://github.com/<you>/<demo-repo>
python eval/run_eval.py --only readme-usage    # try one task first
python eval/run_eval.py                        # all tasks
```

- Do not merge or close pull requests while the evaluation runs. Every task clones `main` fresh, so tasks stay independent only while `main` is unchanged.
- Never commit the session cookie or `eval/run.log`.
- Report failures with their reason. Do not edit `results.json` by hand or drop failed tasks from a published table.
- When you change `tasks.json`, keep each task independent of the others and keep exactly one `blocker` task.

### Boundaries (important)

**Always**

- Keep agents read-only. Writing to GitHub happens only in `github_publish.py`, after a human approval.
- Validate any repository URL with `parse_repo_url`. Only `https://github.com/owner/repo` is allowed.
- Keep the user's GitHub token on the server. It must not appear in a response, log line, URL or `.git/config`.
- Check ownership (`store.get_run`, `store.get_chat`) before returning or resuming a user's data, on every route.
- Add or update tests in `tests/` with every behaviour change.

**Ask first**

- Changing the graph's routing, retry limits or the human-approval flow.
- Adding a dependency, or changing the sandbox or Docker behaviour.
- Changing the database schema in `app/core/store.py`.
- Raising OAuth scopes (for example from `public_repo` to `repo`).

**Never**

- Commit secrets (including `.env` and the evaluation session cookie), or print them in logs or issues.
- Execute untrusted repository code outside the Docker sandbox.
- Let an LLM trigger a push or pull request.
- Remove the blocker check or human approval to "make runs faster".
- Edit `venv/`, `node_modules/` or generated data.

### Common pitfalls

| Symptom | Likely cause |
|---|---|
| `Tool choice is none, but model called a tool` | A no-tools call still had tool calls in history. Strip them first. |
| `Failed to parse tool call arguments as JSON` | Output truncated. Keep edits small, lower `max_tokens` pressure, retry compactly. |
| `maxItems: got 6, want 5` | A list field with `max_length` in a schema. Remove it and trim in code. |
| `edit N 'find' text matched 0 times` | The Coder did not copy an anchor exactly. The retry shows it the real file text. |
| `Blocked deserialization of ...` | A class is missing from `ALLOWED_MODELS` in `checkpoint.py`. |
| 401 after a restart | `SESSION_KEY` changed, or the session expired. Sign in again. |
| Download of the embedding model on every start | Set `FASTEMBED_CACHE_PATH` to a persistent folder. |
| 413 or 429 from Groq | Per-request or per-minute token limit. Reduce context or wait. |
| Tests fail on import with a missing setting | Add a dummy value for it in `tests/conftest.py`. |
| A test is slow or downloads a model | It imported `app.main` or `app.graph`. Import the smaller module instead. |
| Evaluation task fails with `GitHub returned 401` | The stored OAuth token is stale. Sign out, sign in again and copy a fresh cookie. |

---

## Part 2: The agents inside DevPilot

The runtime agents are nodes in a LangGraph state graph (`app/graph/workflow.py`). Each LLM agent returns **structured output** validated against a Pydantic schema. Each one except the Retry agent has a paired research step that may call MCP tools before the agent runs.

### Agent reference

| Agent | Node | Output schema | Job |
|---|---|---|---|
| **Planner** | `planner` | `TaskPlan` | Turns the task into a short plan and a file allow-list. Starts the summary with `BLOCKER:` if the task names things that do not exist in the repo. |
| **Repository Analyst** | `repository_analyst` | `RepositoryAnalysis` | Finds relevant files, where to change code, conventions, constraints and missing context, using RAG and tool results. |
| **Coder** | `coder` | `CoderOutput`, expanded to `CodeProposal` | Writes anchored edits (or full content for new or small files) and the test command. |
| **Reviewer** | `reviewer` | `ReviewResult` | Judges the real diff and test results against the original task and any human change requests. |
| **Retry Intelligence** | `retry_intelligence` | `RetryAnalysis` | Diagnoses a failure and decides to retry, verify or stop, with a correction strategy. |

### Supporting nodes (no LLM)

| Node | Job |
|---|---|
| `patch_engine` | Applies the proposal to the isolated workspace. Guarded by `patch_guard`. |
| `diff_manager` | Produces the git diff of the workspace. |
| `code_executor` | Installs dependencies and runs the test commands in Docker, with a smoke-check fallback. |
| `attempt_recorder` | Stores a compact summary of each attempt for Retry Intelligence. |
| `repository_reindex` | Refreshes the RAG index before a retry. |
| `verification` | Runs extra Python-only checks that Retry Intelligence requests. |
| `human_approval` | Pauses the graph with `interrupt()` and resumes with the user's decision. |
| `apply_changes` | Writes approved files into the source clone. Publishing happens afterwards, outside the graph. |
| `mcp_tool_executor` | Executes tool calls requested by the research steps, with per-agent allow-lists and call limits. |

### Tool access (MCP)

Defined in `app/service/mcp_agent.py` (`AGENT_MCP_TOOLS`).

| Agent | Allowed tools |
|---|---|
| Planner | `github__search_code`, `github__get_file_contents`, `github__search_repositories`, `github__search_commits`, `github__list_commits` |
| Repository Analyst | the GitHub tools above plus `terminal__list_directory`, `terminal__read_file`, `terminal__git_status`, `terminal__run_diagnostic` |
| Coder | `terminal__run_diagnostic` |
| Reviewer | GitHub search, file and commit tools plus the terminal read tools |
| Verification | `terminal__run_diagnostic`, `terminal__git_status` |

Rules for tool use:

- Tools are **optional**. The prompt tells the agent to call one only if the context lacks the answer.
- GitHub tools are removed automatically when the project has no GitHub remote, so the model cannot guess an owner or repository.
- Each research phase is limited to 4 rounds and 10 tool calls, then continues without tools.
- A bad tool call is returned to the model as text. It does not crash the run.
- Tool results are summarised into per-agent state fields (`planner_research`, `analyst_research`, `coder_diagnostics`, `reviewer_research`) and the message history is cleared before the next phase.

### State and flow rules

- `DevPilotState` is the single source of truth. Important keys: `task`, `plan`, `repository_analysis`, `code_proposal`, `patch_result`, `diff_result`, `execution_result`, `review_result`, `retry_analysis`, `human_decision`, `human_feedback`, `revision_count`.
- Automated attempts are limited by `MAX_CODER_ATTEMPT` in `workflow.py`.
- A retry always passes through `repository_reindex` so the Coder sees current code.
- Human feedback is authoritative. The Reviewer and Retry Intelligence must not undo what the user asked for.

### Prompts

One file per agent in `app/prompt/`. Key rules already encoded there:

- **Planner:** extract explicit constraints, never invent restrictions, emit a `BLOCKER:` plan for mismatched tasks, use paths exactly as in the file inventory.
- **Coder:** follow the allow-list strictly, use anchored edits, test every explicit requirement (including defaults), never remove existing behaviour.
- **Reviewer:** compare against the original task wording, map each requirement to an assertion, never approve import-only tests.

When editing a prompt, change one agent at a time and re-run a small build to confirm the behaviour.

### Adding a new agent or tool

1. Create a Pydantic schema in `app/schemas/` (list fields without `max_length`).
2. Add the prompt in `app/prompt/` and a chain in `app/service/llm.py`.
3. Add the node in `app/graph/nodes.py`, declare any new state keys in `state.py`, and wire it in `workflow.py`.
4. Add the schema classes to `ALLOWED_MODELS` in `app/core/checkpoint.py`.
5. For a new tool, add it to the MCP server or config, then list it in `AGENT_MCP_TOOLS` for the agents that may use it.
6. Add the node name to `NAMES` (and `NEXT` if it ends a stage) in `frontend/src/App.jsx` so it shows in the UI.
