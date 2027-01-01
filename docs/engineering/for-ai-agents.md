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
| 7. Run the checks | The commands in [AGENTS.md](../../AGENTS.md) (+ frontend, + schema), `PYTHONPATH=src` in a worktree. | Say "done" without running them. |
| 8. Fix the code | Read the failure; change the code. | Change the test, the check, the config or add `# type: ignore` to go green. |
| 9. Write the PR | Fill the full checklist; say what you did not do and why. | Claim checks passed that you did not run. |

The orchestrator commits, pushes and opens the pull request for the free agents (`orchestrator/develop.py`).
A free agent only edits files and runs the checks.

## 2. Who does what

| Who | Does | Never |
|---|---|---|
| **You, a coding agent** (adl-develop's Aider, the premium Claude Code step, any sub-agent of a session) | Edit files in your worktree, run the checks, write the PR text. The orchestrator commits, pushes and opens the PR for the free agents; a sub-agent of the PM session pushes its branch and opens the PR when its task asks. | Deploy, run `docker`, start or stop the bot, merge, push to `main`, touch `docs/product/` (the list: [AGENTS.md](../../AGENTS.md)) |
| **The product manager session** (the main Claude session) | Writes the stories, reviews, merges approved code (rule code after green CI and a replay), deploys, pauses the testnet bot before a deploy and starts it again after | Merges `docs/product/`; decides a rule |
| **The owner** | Decides tier 1 and tier 2 rules and merges the `docs/product/` pull request that records them; creates secrets; anything on mainnet | |

The source is [docs/process.md](../process.md). If it and this page ever disagree, the stricter rule applies to you.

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
| The issue implements a rule but links no merged decision under `docs/product/decisions/` | Only a merged decision approves a rule (process.md) | The rule, and that the decision is missing |
| A test's expected trading value (a slice, a limit, a stop, an exit level) would change | That is a rule change | The test, the old and new value |
| Two documents disagree | Follow the stricter; the PM fixes the docs | Both texts, quoted |

A merge conflict on a trading parameter, or a plan that "decides" a policy question, is escalated by the policy gate before any model is asked (`orchestrator/policy.py`, ADR 0006). Do not try to resolve it.

## 4. The repository's patterns

Learned from recent pull requests. Copy them; do not invent new shapes.

**A rule change the owner merged (the pinning pattern).** Example: PRD v3.42's wall ladder (`decisions/2026-12-27-wall-exit-ladder.md`).
1. The new behaviour is a field of the rule's settings whose default is the decision: `wall_ladder: bool = True` in `ExitSettings` (`trading/exits.py`); v3.40's `dca_order: bool = False` in `trading/entries.py`.
2. Old scenario tests keep the behaviour they were written for, with an autouse fixture that names the decision. Never edit their expected values:

   ```python
   @pytest.fixture(autouse=True)
   def _the_v3_41_last_exit_at_x5(monkeypatch: pytest.MonkeyPatch) -> None:
       """These scenarios were written for the last exits at X5 (v3.24-v3.41). PRD v3.42
       (2026-12-27) spreads them over the next wall ranges by default (`wall_ladder`); the
       scenarios keep X5, and `tests/test_wall_exit_ladder.py` covers the new rule."""
       from agentic_daytrade_lab.trading import exits as _exits

       monkeypatch.setitem(vars(_exits.DEFAULT_EXIT_SETTINGS), "wall_ladder", False)
   ```

   (`tests/test_exits.py`, `tests/test_bot.py`, `tests/test_exits_beyond_range.py`.)
3. A new test file covers the new rule, its docstring quoting the decision (`tests/test_wall_exit_ladder.py`, `tests/test_no_dca_order.py`).
4. The research replay keeps the old default until a study replays the new one (`ReplayConfig.wall_ladder: bool = False` in `research/playbook_replay.py`), so earlier studies stay reproducible.

**A shadow places no orders and follows the live trade.** `shadow/` modules (`runner.py`, `flow_exits_live.py`, `flow_state.py`) hold the stores read only and the journal, never an order client (`tests/test_shadow.py` checks that nothing in `shadow/` imports one).
The bot calls `tick(now, …)` after its own work; the shadow catches every exception and logs it (`log.exception`), so a failure never reaches the bot.
Its lines carry `shadow: true` and a string `trade` id (`F-<trade>`, `S-…`); `live_trade` names the live trade it follows. The books, the restart and the Detail page never count them.
A shadow that tests another *direction* rule (`direction.py`/`direction_live.py`, PRD v3.48: "sigma defence", "phase A") simulates its own trade on today's rules from the live decision's close (`SD-<n>`, `PA-<n>`), and writes a `shadow decision` line at each 5-minute close it decides; the bot imports the Wyckoff labeller from `data/wyckoff.py`, never from `research/`.

**The exit levels' names** (`trading/exits.py`, PRD §5): X1 EMA 9, X2 SMA 20, X3 VWAP, X4 the previous swing; then the wall ladder (v3.42): `X5-edge` (the next range's near edge), `X5-wall` (its wall), `X5` (its far edge), then `X6-edge`, `X6-wall`, `X6` for the range after it. Use these strings, not synonyms; `reached_x5` tests the whole X5/X6 family.

**The page's types are generated.** `frontend/src/schema.ts` comes from `monitor/schema.py` (`python -m agentic_daytrade_lab.monitor.schema_ts`, CI runs `--check`). Change the Python model, regenerate, commit both.

**The owner's choices on the page are parameters.** A size threshold in the UI (the flow T&T band, the big players' minimum, #349) is a select the owner sets, saved on the device and validated on load, with the owner's default. Never hard-code such a number (the owner, 2026-12-28).

**Studies guard the live machine.** A research run stops with `TooBusy` when the load average passes its limit (8 in most studies, `weak_walls.MINUTE_LOAD`; 10 in `stable_walls_study.MAX_LOAD`): the live bot runs there. A study that stops that way is not a bug: wait and run it again; never raise or remove the limit.

**Times.** Data, journal and tests in UTC. Anything written for the owner (PR text, issue comments, summaries) in BRT: "04:40 BRT". Testnet only: there is no mainnet trading key.

## 5. Working in a worktree

Sessions and sub-agents work in `git worktree`s (`.claude/worktrees/…`); the free agents get their own from `orchestrator/develop.py`.

| Trap | Do |
|---|---|
| The shared `.venv`'s editable install points at the **main checkout**: `pytest` imports the main checkout's code, and `schema_ts` writes the main checkout's `frontend/src/schema.ts` | Run every Python check with `PYTHONPATH=src` (`PYTHONPATH=src nice -n 19 .venv/bin/pytest -q`); check with `python -c "import agentic_daytrade_lab as a; print(a.__file__)"` |
| `frontend/node_modules` is missing | Symlink the main checkout's (`ln -s <main>/frontend/node_modules frontend/node_modules`); never commit it, and never `git add -A` without reading `git status` |
| Playwright's preview port (4173) is taken by another session; without `CI=1` it silently reuses that server and tests another build | Run `npm run build` then `CI=1 npx playwright test --workers=2`. If the port is taken, copy `playwright.config.ts` to a temporary config with another port, pass `--config`, delete it after. Never stop a process you did not start |
| `tests/test_bench_night.py::test_it_runs_under_nice_19…` fails under an outer `nice -n 19` (it reads 20) | Known; it passes without the outer nice, and CI runs without it. Say so in the PR |
| `git stash` is shared by every worktree | Use a WIP commit instead |

## 6. Common junior mistakes, and how to avoid them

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
| 23 | Testing the main checkout from a worktree | `pytest -q` green, CI red | `PYTHONPATH=src` (§5) |
| 24 | Editing old tests for a new rule | changing an old scenario's expected exit | Pin the old behaviour with an autouse fixture; a new test file for the new rule (§4) |
| 25 | A number the owner should choose, hard-coded in the UI | `const BIG_BTC = 5` | A select with the owner's default, saved on the device (§4) |

## 7. For the models behind the agents

| Provider | Strength here | Watch out for |
|---|---|---|
| Ollama (local, 7–14B) | Triage, summaries, small single-file changes; nothing leaves the machine | Wrapping JSON in prose; multi-file changes; forgetting the checklist: it is in every brief for this reason |
| Gemini (free tier) | Long context: whole files, long logs | Free-tier prompts may be used for training: public code only |
| Claude Code (premium, capped) | Multi-file changes | Capped runs a day; tools limited to the worktree |

Provider order and limits are settings (`ADL_LIGHT_PROVIDERS`, `ADL_HEAVY_PROVIDERS`, `.env.example`), not code (ADR 0004).
Free tiers only (ADR 0011): a provider whose free tier stops working is removed, as Groq was on 2026-12-31; Claude Code is the only paid step, capped by `ADL_PREMIUM_RUNS_PER_DAY` (and off with `ADL_PREMIUM_ENABLED=false`).
Adding a provider (for example OpenAI) is a change to `llm.py` and `config.py`, an update to ADR 0004, and a test with a fake model. It is not part of a feature PR.
