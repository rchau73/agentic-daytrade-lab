# The pull request checklist

Two versions:
- **Compact** (under ~1,200 tokens), for small-context local models. The coding step sends it in every brief: `AGENT_CHECKLIST` in `src/agentic_daytrade_lab/orchestrator/coding.py`. A test keeps the two identical (`tests/test_coding.py`); change both together.
- **Full**, to copy into the pull request body and tick. Leave an item unticked with a one-line reason when it does not apply ("n/a: no frontend change").

## Compact checklist

<!-- compact-checklist:start -->
```text
ENGINEERING CHECKLIST (docs/engineering/). Every item must hold before you finish.
SCOPE
- One issue, the smallest change that solves it. No refactor, rename or reformat of code the
  issue does not need.
- Never change src/agentic_daytrade_lab/trading/ (the rules; constitution.py is tier 1) or
  docs/product/ without the owner's merged decision. Stop and say so.
- Never read, print or commit .env, keys or tokens. Never run docker, deploy, restart the bot,
  merge or push to main.
ARCHITECTURE
- trading/ is pure: no files, network, env, randomness or clock. The caller passes now (aware
  UTC datetime); never datetime.now() in a rule.
- I/O lives in the shell: bot/, execution/, data/ stores and recorders, monitor/, the CLIs.
- The bot never imports research/. The monitor never places orders or holds the trading key.
- Depend on a small Protocol (like Shell in orchestrator/board.py) when a test needs a fake.
CODE
- Type every function; mypy --strict src passes. No Any outside a JSON boundary, and no
  type-ignore comment without its error code and a reason.
- Small functions that return values. Frozen dataclasses inside; pydantic models at boundaries
  (settings, HTTP, files, LLM replies).
- No module-level mutable state, no metaprogramming, no new dependency without a reason in the
  PR.
- Names carry units: amount_usd, pnl_btc, age_s. Docstrings say why, with the issue number.
- Errors: raise with a clear message at a boundary. Never except: pass. A loop that must go on
  uses log.exception and continues.
TESTS
- A bug fix starts with a test that fails on main. Test the pure core directly.
- No network, real keys or sleep-based waits. Use tests/fake_deribit.py, the fakes in
  tests/conftest.py, tmp_path and fixed times: datetime(2026, 12, 18, 12, 0, tzinfo=UTC).
- Never delete, skip or weaken a test to go green. Fix the code, not the checks.
PERFORMANCE AND RELIABILITY
- Nothing per tick grows with history: read only the window you need. Cache immutable reads,
  bounded.
- Never block the event loop: long sync work goes to asyncio.to_thread or is bounded per tick.
  Cap thread pools.
- Retries are bounded and journaled. Write intent to the journal before an order, so a restart
  never repeats it.
- Missing data stays missing: never fill gaps with invented values.
SECURITY
- Secrets only via config.Settings (SecretStr); never in logs, errors, prompts or URLs.
- Servers bind 127.0.0.1. A writing endpoint checks the token and Origin as monitor/manual.py
  does.
- No personal data, balances or account ids in requests to outside services.
OBSERVABILITY
- Store times in UTC. Write times for the owner in BRT.
- A new bot behaviour writes a journal event and is added to the table in bot/journal.py.
- log = logging.getLogger(__name__); info for state changes, warning when degraded, exception
  for caught errors.
FINISH: run and pass
ruff check . && ruff format --check . && mypy src && pytest -q
Frontend changed: npm run typecheck && npm run lint && npm test (in frontend/).
monitor/schema.py changed: python -m agentic_daytrade_lab.monitor.schema_ts and commit
  frontend/src/schema.ts; never edit it by hand.
```
<!-- compact-checklist:end -->

## Full checklist (copy into the pull request body)

```markdown
### Checklist (docs/engineering/checklist.md)

**Scope and tier**
- [ ] The PR closes one issue (`Closes #N`) and does only what it asks.
- [ ] No change under `docs/product/`.
- [ ] No change under `src/agentic_daytrade_lab/trading/`, or the owner's merged decision is linked: ______
- [ ] Tier of the change stated: none / tier 3 parameter / tier 2 playbook / tier 1 constitution.
- [ ] No unrelated refactor, rename or reformat.

**Architecture**
- [ ] `trading/` stays pure: no I/O, no clock, no environment, no randomness.
- [ ] Rules take `now` (aware UTC); only the shell calls `datetime.now(UTC)`.
- [ ] The bot does not import `research/`; the monitor places no orders and holds no trading key.
- [ ] New code is in the right package (architecture.md §8).
- [ ] A new seam uses a small `Protocol` only where a test needs a fake.

**Code**
- [ ] Every function typed; `mypy src` passes with no new `# type: ignore` (or each has a code and reason).
- [ ] Small functions returning values; frozen dataclasses inside, pydantic at boundaries.
- [ ] No module-level mutable state, no metaprogramming.
- [ ] Names carry units; docstrings say why, with the issue.
- [ ] No swallowed error; loops that must continue use `log.exception`.
- [ ] Frontend: no `any`; `schema.ts` regenerated, not hand-edited; no trading arithmetic in the browser.

**Tests**
- [ ] A bug fix has a test that fails on `main` (said so in the PR).
- [ ] The pure core is tested directly; the shell with fakes.
- [ ] No network, no real keys, no sleep-based waits, fixed UTC times.
- [ ] No test deleted, skipped or weakened.
- [ ] Edge cases and refusals covered, not only the happy path.

**Performance and reliability**
- [ ] Nothing per tick grows with history (a test with a long history if it touches a loop or store).
- [ ] Immutable reads cached and bounded; thread pools capped.
- [ ] No long sync work on the event loop.
- [ ] Retries bounded and journaled; restart is idempotent (intent before action).
- [ ] Missing data shown as missing, never filled.
- [ ] Files read by other processes written through `data/atomic.py`.

**Security**
- [ ] No secret, token, `.env` content, balance or account id in the diff, tests, logs or PR text.
- [ ] New keys are `SecretStr` in `config.py` and blank in `.env.example`.
- [ ] New servers bind loopback; new writing endpoints check token and `Origin`.
- [ ] New dependencies justified, in the narrowest extra.
- [ ] `ALLOWED_COMMANDS`, `DENIED_TOOLS` and the testnet guard unchanged.

**Observability**
- [ ] New bot behaviour writes a journal event; the `bot/journal.py` table updated.
- [ ] Logs at the right level, `%s` style, no secrets, nothing per tick at `info`.
- [ ] A new process or feed has a health check or an age the monitor shows.
- [ ] Times stored in UTC; times written for the owner in BRT.

**Docs**
- [ ] Module docstrings updated where behaviour changed.
- [ ] README / docs/process.md updated if a command or setting changed; `.env.example` for a new setting.
- [ ] An architecture choice with trade-offs has an ADR.
- [ ] A changed `.mmd` diagram re-rendered (`python scripts/diagrams.py`).

**Checks run (paste the summary lines)**
- [ ] `ruff check .` and `ruff format --check .`
- [ ] `mypy src`
- [ ] `pytest -q`: ___ passed
- [ ] `python -m agentic_daytrade_lab.monitor.schema_ts --check` (if `monitor/schema.py` changed)
- [ ] `npm run typecheck && npm run lint && npm test` (if `frontend/` changed)

**Deploy safety**
- [ ] I did not deploy, restart containers, start or stop the bot, or merge.
- [ ] A new volume or directory is in both `compose.yaml` and the Dockerfile's `mkdir`/`chown`.
- [ ] Anything the deployer must know (a migration, a new setting, a restart order) is written here: ______
```
