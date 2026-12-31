# AGENTS.md

Instructions for AI coding agents working on this repository (Aider, LangChain/LangGraph agents, Claude Code, Codex and others).
This file is the one source of the "never do" list; the other guides link here.

**Start here:** [docs/engineering/README.md](docs/engineering/README.md): the engineering guides, the order to read them, and the pull request checklist.
A small-context model reads at least the compact checklist at the top of [docs/engineering/checklist.md](docs/engineering/checklist.md).
How to work, the repository's patterns and when to stop: [docs/engineering/for-ai-agents.md](docs/engineering/for-ai-agents.md).

## The checks to pass before you finish

```sh
ruff check . && ruff format --check . && mypy src && pytest -q
# frontend/ changed:
(cd frontend && npm run typecheck && npm run lint && npm test)
# src/agentic_daytrade_lab/monitor/schema.py changed:
python -m agentic_daytrade_lab.monitor.schema_ts           # then commit frontend/src/schema.ts
python -m agentic_daytrade_lab.monitor.schema_ts --check   # what CI runs
```

On the owner's machine run them under `nice -n 19`: a live bot runs there.
In a git worktree, prefix the Python commands with `PYTHONPATH=src`: the shared `.venv`'s editable install points at the main checkout, so without it `pytest` tests the main checkout's code and `schema_ts` rewrites the main checkout's `schema.ts` (for-ai-agents.md §5).

## Never do

1. **Never touch `docs/product/`** (the PRD and the owner's decisions). It changes only with the owner's decision, and the owner merges it.
2. **Never change a trading rule without the owner's merged decision.** That is `src/agentic_daytrade_lab/trading/`, above all `trading/constitution.py` (tier 1). Stop and ask on the issue.
3. **Never read, print, copy or commit `.env`**, a key, a token, or a container's environment (`docker inspect`, `docker exec … env`).
4. **Never run containers, deploy, start or stop the bot, or merge.** No `docker`, no `scripts/deploy.sh` (except `guard` or `status` when the issue asks), no `gh pr merge`, no push to `main`. The product manager session does those ([docs/process.md](docs/process.md)).
5. **Never call the clock inside a rule.** `trading/` takes `now` as an argument; `datetime.now()` belongs to the shell.
6. **Never import `research/` from the bot**, and never place an order from the monitor or a shadow.
7. **Never use the network in a test.** Use `tests/fake_deribit.py`, the fake models in `tests/conftest.py`, `tmp_path`.
8. **Never delete, skip or weaken a test to make CI green.** Fix the code, not the checks.
9. **Never swallow an error** (`except: pass`, `except Exception: return None` with no log).
10. **Never add work per bot tick that grows with history** (a scan of every day's files), and never block the bot's event loop.
11. **Never invent data.** A missing candle, price or wall is missing, not zero and not a copy of the last one.
12. **Never hand-edit `frontend/src/schema.ts`.** It is generated from `monitor/schema.py`.
13. **Never send personal data, keys or private files to an outside service** (an LLM provider included).
14. **Never widen the sandbox or the testnet guard**: `ALLOWED_COMMANDS`, `DENIED_TOOLS` (`orchestrator/coding.py`), `PROTECTED` (`orchestrator/develop.py`), `NotTestnet` (`execution/client.py`). The bot trades testnet only.
15. **Never finish without running the checks** above.

**English is the project's language:** code, comments, docs, issues, pull requests and commits. The owner sometimes writes in Portuguese: quote them in English, marked "translated from Portuguese". Only the Help guide's Portuguese edition is in Portuguese (`docs/guide/pt-BR/` and its strings in the monitor).

When two documents disagree, follow the stricter rule and say so on the issue.
When in doubt, stop and write the question on the issue ([for-ai-agents.md](docs/engineering/for-ai-agents.md), "When to stop and ask").
