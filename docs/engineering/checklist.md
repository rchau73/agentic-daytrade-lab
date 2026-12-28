# The pull request checklist

Two versions:
- **Compact** (about 40 lines, under ~1,200 tokens), for small-context local models, most important first. It is self-sufficient: a model that reads only this block knows the rules that stop a pull request. The coding step sends it in every brief: `AGENT_CHECKLIST` in `src/agentic_daytrade_lab/orchestrator/coding.py`. A test keeps the two identical (`tests/test_coding.py`); change both together.
- **Full**, to copy into the pull request body and tick. Leave an item unticked with a one-line reason when it does not apply ("n/a: no frontend change").

## Compact checklist

<!-- compact-checklist:start -->
```text
ENGINEERING CHECKLIST (AGENTS.md, docs/engineering/). Most important first. All must hold.
STOP: write the question on the issue and change nothing more when the change needs a new
  rule, a rule's value or a rule behaving differently (tier 1/2); the issue and the PRD
  disagree; two readings give different code; or a secret, a deploy or a migration is needed.
NEVER
- Never change src/agentic_daytrade_lab/trading/ (the rules; constitution.py is tier 1) or
  docs/product/ without the owner's merged decision, linked in the issue.
- Never read, print or commit .env, keys or tokens. Never run docker or scripts/deploy.sh,
  start or stop the bot, merge or push to main. Testnet only.
- Never delete, skip or weaken a test, or widen ALLOWED_COMMANDS, DENIED_TOOLS or PROTECTED,
  to go green. Fix the code.
- Never except: pass. Raise with a clear message; a loop that must go on uses log.exception.
- Never invent data: missing stays missing (None, no row), never 0 or the last value.
- Never hand-edit frontend/src/schema.ts: change monitor/schema.py and regenerate it.
SCOPE: one issue, the smallest change. No refactor, rename or reformat the issue does not need.
ARCHITECTURE
- trading/ is pure: no files, network, env, randomness or clock. The caller passes now (aware
  UTC datetime). I/O lives in the shell: bot/, execution/, data/ stores, monitor/, the CLIs.
- The bot never imports research/. The monitor and shadow/ never place orders.
- Nothing per tick grows with history: read only the window. Never block the event loop
  (asyncio.to_thread). Bounded retries. Journal the intent before an order; a new bot event
  goes in the bot/journal.py table.
A MERGED RULE DECISION (the issue links it)
- The new behaviour is a settings field whose default is the decision. Old scenario tests
  pin the old value with an autouse fixture naming the decision; a new test file covers the
  new rule; research replay configs keep the old default until a study replays the new one.
CODE AND TESTS
- Type every function (mypy --strict). Frozen dataclasses inside, pydantic at boundaries.
  No module-level mutable state; no new dependency without a reason in the PR.
- Names carry units (amount_usd, age_s) and use the PRD's words (B, slice, wall, C1-C13, X1-X6).
- A bug fix starts with a test that fails on main. No network, real keys or sleeps: use
  tests/fake_deribit.py, tests/conftest.py fakes, tmp_path, datetime(2026, 12, 18, tzinfo=UTC).
- Secrets only via config.Settings (SecretStr). Servers bind 127.0.0.1; a writing endpoint
  checks the token and Origin as monitor/manual.py does. No personal data to outside services.
- UI size thresholds are the owner's parameters (a select), not constants. Data in UTC;
  times written for the owner in BRT.
FINISH: run and pass (under nice -n 19 on the owner's machine)
ruff check . && ruff format --check . && mypy src && pytest -q
Frontend changed: npm run typecheck && npm run lint && npm test (in frontend/).
monitor/schema.py changed: python -m agentic_daytrade_lab.monitor.schema_ts, commit
  frontend/src/schema.ts, then the same command with --check.
```
<!-- compact-checklist:end -->

## Full checklist (copy into the pull request body)

```markdown
### Checklist (docs/engineering/checklist.md)

**Scope and tier**
- [ ] The PR closes one issue (`Closes #N`) and does only what it asks.
- [ ] No change under `docs/product/`.
- [ ] No change under `src/agentic_daytrade_lab/trading/`, or the owner's merged decision is linked: ______
- [ ] A rule change follows the pinning pattern (for-ai-agents.md §4): a settings field with the new default, old scenario tests pinned by an autouse fixture, a new test file, replay configs keep the old default.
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
- [ ] Frontend: no `any`; `schema.ts` regenerated, not hand-edited; no trading arithmetic in the browser; size thresholds the owner picks are user parameters, not constants.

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
- [ ] A change to a file in a guide chapter's `covers:` updates that chapter in both `docs/guide/en/` and `docs/guide/pt-BR/` (#372), or says why not.

**Checks run (paste the summary lines; `PYTHONPATH=src` in a worktree)**
- [ ] `ruff check .` and `ruff format --check .`
- [ ] `mypy src`
- [ ] `pytest -q`: ___ passed
- [ ] `python -m agentic_daytrade_lab.monitor.schema_ts --check` (if `monitor/schema.py` changed)
- [ ] `npm run typecheck && npm run lint && npm test` (if `frontend/` changed)

**Deploy safety**
- [ ] I did not deploy, restart containers, start or stop the bot, or merge (the product manager session does, docs/process.md).
- [ ] A new volume or directory is in both `compose.yaml` and the Dockerfile's `mkdir`/`chown`.
- [ ] Anything the deployer must know (a migration, a new setting, a restart order) is written here: ______
```
