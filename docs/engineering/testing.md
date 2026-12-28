# Testing

Tests are how this repository remembers its incidents.
A change without a test is not done; a test made weaker to pass is a broken change.

## 1. The conventions

| Topic | Convention | Example |
|---|---|---|
| Runner | `pytest`, config in `pyproject.toml` (`testpaths = ["tests"]`) | `pytest -q` |
| Files | `tests/test_<module or feature>.py`; one feature per file | `tests/test_constitution.py`, `tests/test_flow_store_reads.py` |
| Names | A sentence that states the behaviour | `test_c4_target_met_no_new_trade_or_reentry_but_exits_continue` |
| Module docstring | What is tested, and the incident or issue behind it | `tests/test_flow_store_reads.py`: "On 26/12 the shadow runner's fallback …" |
| Async code | A plain test that runs an `async def scenario()` through the `run` helper (no pytest plugin) | `run` in `tests/test_bot.py`, used by `tests/test_manual.py` |
| Files on disk | `tmp_path` only; never the real `data/` | every store test |
| Parametrize | One rule, several cases, in a table | `test_c3_daily_drawdown(day_pnl, expected)` |
| Opt-in tests | markers, off by default | `pytest -m embeddings`, `pytest -m ragas` (never in CI) |
| Optional extras | a `skipif` (or `pytest.importorskip`) so CI without the extra skips | `ML = pytest.mark.skipif(...)` in `tests/test_research_pays_fees.py`; the `ml` CI job runs them |

## 2. The fakes: never the network

| Fake | Stands in for | Where |
|---|---|---|
| `FakeDeribit` | Deribit testnet over JSON-RPC: positions, orders, stop triggers, partial fills, the reduce-only rule (`INVALID_REDUCE`), dropped connections | `tests/fake_deribit.py` |
| `fake(...)`, `flaky(errors, ...)` | LLM providers: scripted replies, or `ConnectionError` N times then replies | `tests/conftest.py` |
| `FakeShell` | git, `gh`, Aider, `claude` and the checks; records every command | `tests/test_coding.py` |
| A fake board | GitHub Project 2 (`BoardPort`) | `tests/test_develop.py` |
| `tmp_path` stores | The Parquet stores and the journal | `tests/test_flow_store_reads.py`, `tests/test_manual.py` |

The fake credentials are made up and say so (`CLIENT_ID = "fake-client-id-7f3a"`).
When the real system has a rule that caused an incident, teach the fake that rule (PR #276 added Deribit's reduce-only refusal to `FakeDeribit`), then write the test.

❌ Wrong:

```python
def test_walls_today():
    walls = httpx.get("https://www.deribit.com/api/v2/public/get_book_summary_by_currency").json()
    assert walls["result"]  # network, flaky, slow, and changes every minute
```

✅ Right: write the input into `tmp_path` with the real store, then read it with the code under test.

## 3. Test the pure core first

The core (`trading/`, the maths in `data/`) is where the money is decided, and it is the cheapest to test: values in, values out, no fakes.

✅ Right (`tests/test_constitution.py`): a fixed moment, one rule per test, the PRD's names:

```python
NOON = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
NFP = MacroEvent("NFP", datetime(2026, 12, 18, 13, 30, tzinfo=UTC), high_impact=True)


def test_a_slice_is_b_over_5_rounded_down_to_the_contract(): ...
def test_c1_no_b_no_entry(state, expected): ...
def test_c2_five_slices_of_b_over_5(open_slices, order, expected): ...
```

Then one or two shell tests that wire it: the bot with `FakeDeribit` and stores in `tmp_path`.

## 4. A regression gets a failing test first

1. Reproduce the incident in a test, with the real sequence (times, order of calls).
2. Run it on `main`: **it must fail the way production failed.** Say so in the pull request ("The new test fails on `main`").
3. Fix the code. The test passes. Nothing else changed its assertions.

✅ Right: #276's test pins the order of the exchange calls (`tests/test_manual.py`):

```python
orders = [m for m, _ in calls if m in ("private/cancel", "private/sell")]
assert orders == ["private/cancel", "private/sell"]  # the sibling first
```

✅ Right: #289's test makes a full scan impossible, so it fails on any reader that scans (`tests/test_flow_store_reads.py`):

```python
for old in folder.glob("date=*/part-*.parquet"):
    old.chmod(0)
...
assert sum(reads.data.values()) == 1  # only the part that holds the window
```

✅ Right: #274's test reads the config files themselves (`tests/test_dockerfile_volumes.py`): every writable volume in `compose.yaml` must be in the Dockerfile's `chown`.

## 5. Deterministic time

- Every time is an aware UTC `datetime` constant: `datetime(2026, 12, 18, 12, 0, tzinfo=UTC)`.
- Pass it as `now`; move it with `timedelta` (`world.tick(NOW + timedelta(seconds=3))`).
- Code with a clock takes a `clock` argument (`AiderCoder(..., clock=time.monotonic)`, `Premium(..., clock=utc_now)`); the test passes a fake one.

❌ Wrong:

```python
def test_close_all_at_drawdown():
    assert close_all_due(state, datetime.now(), CONFIG)  # naive, and different each run
```

```python
async def test_retry():
    await desk.sync(now)
    await asyncio.sleep(2)  # hopes the retry happened in 2 s
    assert placed()
```

Sleeping to wait for behaviour makes a test slow and flaky. Advance `now` and call the loop again.
(Two existing files do sleep on purpose: `tests/test_atomic_writes.py` races real processes and `tests/test_bench_night.py` watches a real child process. Do not copy them for logic tests.)

## 6. What coverage means here

Coverage is **behaviour**, not lines. For a change, the tests must cover:

| Must cover | Example |
|---|---|
| The rule's normal path | a normal entry is allowed |
| Each refusal and edge | no B, slices full, drawdown reached, naive `now` |
| The incident it fixes | the exact sequence, failing on `main` |
| The restart | after a crash, the journal is read back and nothing is placed twice |
| The bound | a per-tick read opens a bounded number of files however long the day |
| The contract | the page's schema, the diagrams (`tests/test_diagrams.py`), the Dockerfile |

A line covered by a test with no assertion on the behaviour is not covered.

## 7. Never

- Never use the network, a real key or the owner's data in a test.
- Never `time.sleep` or `asyncio.sleep` to wait for logic.
- Never delete, skip, `xfail` or loosen an assertion to make CI green. If a test is wrong, say why in the pull request and let the reviewer agree.
- Never change a test's expected trading value (a slice, a limit, a stop) without the owner's decision: that is a rule change. When a merged decision changes a rule, pin the old scenarios with an autouse fixture and add a new test file ([for-ai-agents.md](for-ai-agents.md) §4).
- Never write to the repository's `data/`, `.adl/` or the home folder from a test.
- Never depend on test order or on another test's files.

## 8. The checks CI runs

Run them all before you say "done". Under `nice -n 19` on the owner's machine: a live bot runs there.

| Check | Command | CI job |
|---|---|---|
| Lint | `ruff check .` | `check` |
| Format | `ruff format --check .` | `check` |
| Types | `mypy src` (strict, from `pyproject.toml`) | `check` |
| Tests | `pytest -q` | `check` |
| Page schema | `python -m agentic_daytrade_lab.monitor.schema_ts --check` | `check` |
| Model tests | `pytest -q tests/test_research_pays_fees.py` (with the `ml` extra) | `ml` |
| TS types | `cd frontend && npm run typecheck` | `frontend` |
| TS lint | `npm run lint` (eslint, `typescript-eslint` strict) | `frontend` |
| TS unit tests | `npm test` (vitest) | `frontend` |
| Build | `npm run build` | `frontend` |
| Browser tests | `npm run e2e` (Playwright, mocked API) | `frontend` |

```sh
nice -n 19 .venv/bin/ruff check . && nice -n 19 .venv/bin/ruff format --check . \
  && nice -n 19 .venv/bin/mypy src && nice -n 19 .venv/bin/pytest -q
```

In a git worktree add `PYTHONPATH=src`, or the tests import the main checkout's code ([for-ai-agents.md](for-ai-agents.md) §5).
CI's `check` job installs `.[dev,rag,monitor]`; the free agents' own check (`CHECKS` in `orchestrator/coding.py`) runs ruff, mypy and pytest only, so run the schema check and the frontend's yourself when they apply.

Known: under an outer `nice -n 19`, `tests/test_bench_night.py`'s nice-level assertion fails (it reads 20). It passes without the outer nice; CI runs without it.
A research study stopped by `TooBusy` (load above its limit) is the machine being busy, not a failure of your change: run it again later.
