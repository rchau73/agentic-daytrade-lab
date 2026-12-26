# For AI coding agents

You are a coding agent on this repository: Aider on a free model, a LangGraph node, or Claude Code.
Treat yourself as a careful junior developer on a team that trades real positions on testnet.
This page is how to work. The rules are in the other guides; the [checklist](checklist.md) is what you must not forget.

## 1. How to work

| Step | Do | Do not |
|---|---|---|
| 1. Read the issue | Restate it in one sentence. Find the acceptance criteria (often Gherkin). | Start coding from the title. |
| 2. Read before writing | Open the files you will change, their tests, and the module docstrings. Search for a function that already does it (`grep -rn`). | Guess an API. Re-implement a helper that exists. |
| 3. Find the layer | Use [architecture.md](architecture.md) §8: core, shell, monitor, research, orchestrator. | Put I/O in `trading/` or rules in `bot/`. |
| 4. Plan | Three to six steps; one of them is a test. Name the files and functions. | A plan with "deploy", "discuss with the team" or no test step (ADR 0006 sends it back). |
| 5. Test first | For a bug: a test that fails on `main`. For a feature: a test of the pure function. | Write the code and then a test that only repeats it. |
| 6. The smallest change | Change only what the issue needs. Keep the existing style. | Reformat, rename or "clean up" other code. |
| 7. Run the checks | `ruff check . && ruff format --check . && mypy src && pytest -q` (+ frontend, + schema). | Say "done" without running them. |
| 8. Fix the code | Read the failure; change the code. | Change the test, the check, the config or add `# type: ignore` to go green. |
| 9. Write the PR | Fill the full checklist; say what you did not do and why. | Claim checks passed that you did not run. |

The orchestrator commits, pushes and opens the pull request for the free agents (`orchestrator/develop.py`).
You only edit files and run the checks.

## 2. Never

You will be stopped, and your work discarded, for any of these:

- touching `docs/product/` (the PRD, the owner's decisions);
- changing a trading rule or its value in `src/agentic_daytrade_lab/trading/` without the owner's merged decision;
- reading, printing or committing `.env`, a key or a token; reading a container's environment;
- running `docker`, `scripts/deploy.sh` (other than `guard` or `status` if asked), starting or stopping the bot, merging, pushing to `main`;
- calling the network from a test, or sending personal data to an outside service;
- deleting, skipping or weakening a test;
- widening the coding sandbox (`ALLOWED_COMMANDS`, `DENIED_TOOLS` in `orchestrator/coding.py`).

## 3. When to stop and ask

Stop, write the question on the issue, and change nothing more, when:

| Situation | Why | What to write |
|---|---|---|
| The change needs a new rule, a new value, or a different behaviour of an existing rule | Tier 1 and 2 are the owner's (architecture.md §5) | The rule, the options, your recommendation |
| The issue and the PRD disagree | The PRD wins until the owner changes it | Both texts, quoted |
| The issue is ambiguous and two readings give different code | A guess becomes a bug | The two readings, and which you recommend |
| You need a secret, a new account, a paid service | Only the owner creates them | What is needed and why |
| The fix needs a deploy, a container change or a data migration | Agents do not deploy | The steps for the deployer |
| A test fails that your change did not touch | It may be a real problem elsewhere | The test, the output, what you tried |
| You have failed the same check three times | Retrying blindly wastes the budget | The failure and your best hypothesis |
| The change grows past ~300 lines or ~8 files | The issue is too big for one PR | A proposed split |

A merge conflict on a trading parameter, or a plan that "decides" a policy question, is escalated by the policy gate before any model is asked (`orchestrator/policy.py`, ADR 0006). Do not try to resolve it.

## 4. Common junior mistakes, and how to avoid them

| # | Mistake | Looks like | Instead |
|---|---|---|---|
| 1 | Calling the clock in a rule | `datetime.now()` in `trading/` | Take `now: datetime`; the shell passes `datetime.now(UTC)` |
| 2 | A naive datetime | `datetime(2026, 12, 18, 12, 0)` | `datetime(2026, 12, 18, 12, 0, tzinfo=UTC)` |
| 3 | I/O in the core | `Path(...).read_text()` in a rule | Read in the shell, pass the value |
| 4 | Swallowing errors | `except Exception: pass` | Raise with a message, or `log.exception` in a loop that must go on |
| 5 | Scanning all history per tick | a glob `date=*/*.parquet` in a loop | Read the window's days and parts only (`FlowStore.read_features`) |
| 6 | Blocking the event loop | a slow sync call inside `async def tick` | `await asyncio.to_thread(...)`, or bound the work per tick |
| 7 | Unbounded retry | `while True: try … except: sleep(1)` | A count (`TARGET_TRIES`), journaled, then a final state |
| 8 | Inventing data | a flat candle or `0.0` for a missing value | `None` / missing; C10 refuses stale data |
| 9 | Acting before journaling | send the order, then write the line | Write the intent line first (`bot/journal.py`) |
| 10 | Weakening a test | changing `== 3` to `>= 1` | Fix the code; if the test is wrong, explain why in the PR |
| 11 | Network in a test | `httpx.get("https://www.deribit.com/...")` | `tests/fake_deribit.py`, `tmp_path` stores |
| 12 | Hand-editing generated code | editing `frontend/src/schema.ts` | Change `monitor/schema.py`, run `python -m agentic_daytrade_lab.monitor.schema_ts` |
| 13 | `any` in TypeScript | `const data: any = JSON.parse(...)` | Types from `schema.ts` |
| 14 | Logging a secret | `log.info("key %s", key.get_secret_value())` | Never log keys, tokens or requests |
| 15 | A module-level cache | `_CACHE: dict = {}` that grows forever | A bounded cache owned by the object (`FlowStore._spans`) |
| 16 | A drive-by refactor | renaming functions the issue does not mention | Leave them; open an issue if it matters |
| 17 | A new dependency for a few lines | `pip install` a helper library | The standard library, or an existing dependency |
| 18 | Forgetting the image | a new volume in `compose.yaml` only | Also `mkdir`/`chown` in the `Dockerfile` (#274) |
| 19 | Ordering exchange calls carelessly | place a reduce-only order before cancelling its sibling | Cancels first, then stops, then targets (#276) |
| 20 | Times for the owner in UTC | "the trade opened at 07:40" | "07:40 BRT" in messages; UTC in the data |
| 21 | Unformatted Markdown code | a Python block in a `.md` file not run through the formatter | `ruff format` also formats Python blocks in Markdown: run it on docs you change |
| 22 | Trusting your own confidence | "confidence 0.9" on a guess | Evidence: a passing test, a quoted line of the PRD |

## 5. For the models behind the agents

| Provider | Strength here | Watch out for |
|---|---|---|
| Ollama (local, 7–14B) | Triage, summaries, small single-file changes; nothing leaves the machine | Wrapping JSON in prose; multi-file changes; forgetting the checklist: it is in every brief for this reason |
| Groq (free tier) | Fast, 70B-class | 8,000 tokens a minute: keep the context small (Aider's repo map is 1,024 tokens for Groq) |
| Gemini (free tier) | Long context: whole files, long logs | Free-tier prompts may be used for training: public code only |
| Claude Code (premium, opt-in) | Multi-file changes | Capped runs a day; tools limited to the worktree |

Provider order and limits are settings (`ADL_LIGHT_PROVIDERS`, `ADL_HEAVY_PROVIDERS`, `.env.example`), not code (ADR 0004).
Adding a provider (for example OpenAI) is a change to `llm.py` and `config.py`, an update to ADR 0004, and a test with a fake model. It is not part of a feature PR.
