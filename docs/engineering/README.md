# Engineering guides

How code is written, tested and shipped in this repository.

**Who they are for:** the AI coding agents (Aider on Ollama, Groq or Gemini; any LangChain or LangGraph agent; Claude Code) and the people who review their pull requests.
Read them as a junior developer would: every rule has a reason and a real example from this repository, a file path and a snippet, the right way and the wrong way.

**Why they exist:** the owner wants the LangGraph workflow (`src/agentic_daytrade_lab/orchestrator/`) to write code again with free and local models.
Those models forget things.
These guides, and the checklist above all, are what they must not forget.

## The order to read

| # | Guide | Read it when | Time |
|---|---|---|---|
| 0 | [for-ai-agents.md](for-ai-agents.md) | Always, first: how to work here and when to stop | 5 min |
| 1 | [architecture.md](architecture.md) | Before any change in `src/` | 10 min |
| 2 | [code-guide.md](code-guide.md) | Before writing Python or TypeScript | 10 min |
| 3 | [testing.md](testing.md) | Before writing or changing a test | 8 min |
| 4 | [performance-and-reliability.md](performance-and-reliability.md) | Anything in the bot, a recorder or a store | 8 min |
| 5 | [security.md](security.md) | Anything with keys, HTTP, the monitor or an outside service | 5 min |
| 6 | [observability.md](observability.md) | Any new behaviour: how will we know it ran? | 5 min |
| 7 | [checklist.md](checklist.md) | At the end: fill it in the pull request body | 3 min |

A small local model with a short context reads only the **compact checklist** at the top of [checklist.md](checklist.md).
The coding step sends it in every brief (`AGENT_CHECKLIST` in `src/agentic_daytrade_lab/orchestrator/coding.py`).

Related reading, already in the repository:
- [docs/process.md](../process.md): who does what, what waits for the owner, deploys;
- [docs/adr/](../adr/README.md): the architecture decisions, especially 0003 (LangGraph), 0004 (providers), 0005 (the coding agent) and 0006 (rules before model judgement);
- [docs/diagrams/](../diagrams/README.md): the system design and the state diagrams.

## The "never do" list

One page. Breaking any of these stops the pull request.

1. **Never touch `docs/product/`** (the PRD and the owner's decisions). It changes only with the owner's decision, and the owner merges it.
2. **Never change a trading rule without the owner's merged decision.** That is `src/agentic_daytrade_lab/trading/`, above all `trading/constitution.py` (tier 1). Stop and ask on the issue.
3. **Never read, print, copy or commit `.env`**, a key, a token, or a container's environment (`docker inspect`, `docker exec … env`).
4. **Never run containers, deploy, restart the bot or merge.** No `docker`, no `scripts/deploy.sh up`, no `gh pr merge`, no push to `main`. The product manager session does those (docs/process.md).
5. **Never call the clock inside a rule.** `trading/` takes `now` as an argument; `datetime.now()` belongs to the shell.
6. **Never import `research/` from the bot**, and never place an order from the monitor.
7. **Never use the network in a test.** Use `tests/fake_deribit.py`, the fake models in `tests/conftest.py`, `tmp_path`.
8. **Never delete, skip or weaken a test to make CI green.** Fix the code, not the checks.
9. **Never swallow an error** (`except: pass`, `except Exception: return None` with no log).
10. **Never add work per bot tick that grows with history** (a scan of every day's files), and never block the bot's event loop.
11. **Never invent data.** A missing candle, price or wall is missing, not zero and not a copy of the last one.
12. **Never hand-edit `frontend/src/schema.ts`.** It is generated from `monitor/schema.py`.
13. **Never send personal data, keys or private files to an outside service** (an LLM provider included).
14. **Never finish without running the checks:** `ruff check . && ruff format --check . && mypy src && pytest -q` (and the frontend's when it changed).
