# Code guide

Simple, typed, functional Python; strict TypeScript.
The tools decide formatting: `ruff` (line length 100, rules `E F I B UP SIM RUF`), `ruff format`, `mypy --strict` on `src/` (all in `pyproject.toml`).
`ruff format` also formats the Python code blocks in Markdown files, so run it on any `.md` you change.
This guide covers what the tools cannot check.

## 1. The rules at a glance

| # | Rule |
|---|---|
| 1 | Small functions that take values and return values. One job each. |
| 2 | Type everything. `mypy src` is strict: no untyped `def`, no bare `Any` outside a JSON boundary. |
| 3 | Pydantic models at the boundaries (settings, HTTP, files the page reads, LLM replies). Frozen dataclasses inside. |
| 4 | No hidden inputs: no module-level mutable state, no reading `os.environ` or the clock inside logic. |
| 5 | No clever code: no metaclasses, no `exec`/`eval`, no monkeypatching in `src/`, no decorators that change signatures. |
| 6 | Names say what and in which unit: `day_pnl_btc`, `amount_usd`, `MAX_AGE_S`. |
| 7 | Fail loudly at a boundary; never swallow an error. A loop that must survive logs with `log.exception` and goes on. |
| 8 | The journal is for trading facts; the log is for operators. |
| 9 | A docstring says **why**, with the issue number. Not what the next line does. |
| 10 | No new dependency without a reason in the pull request; never in `trading/`. |

## 2. Small pure functions

✅ Right: one rule, values in, a value out (`src/agentic_daytrade_lab/trading/constitution.py`):

```python
def slice_amount(b: float, config: ConstitutionConfig, size_factor: float = 1.0) -> float:
    """C2: one slice, B / 5 of notional x the day's size factor (#214: 0.5 on a quiet day, B /
    10), rounded down to the contract (0: below one contract)."""
    if b <= 0 or size_factor <= 0:
        return 0.0
    step = config.contract_usd
    return math.floor(b * size_factor / config.slices_per_trade / step + EPSILON) * step
```

❌ Wrong: the same rule, mixed with I/O and state:

```python
class SliceHelper:
    last_b = 0.0  # shared mutable state

    def slice(self) -> float:
        b = BooksStore(Path("/app/data")).today().b  # I/O inside the rule
        SliceHelper.last_b = b  # a side effect nobody expects
        print(f"slice for {b}")  # print, not log
        return b / 5  # no contract rounding, no quiet day
```

**Guidelines**
- Return a value; do not mutate an argument. Use `dataclasses.replace` for a changed copy (as `trading/` does).
- Early returns for the edge cases, then the main path.
- Keep a function under ~40 lines. If it needs a comment per block, split it.
- Prefer a plain function to a class. Use a class when it holds state the shell owns (a store, a client, the loop).

## 3. Types and models

| Where | Use | Example |
|---|---|---|
| Settings from the environment | `pydantic_settings.BaseSettings`, keys as `SecretStr` | `src/agentic_daytrade_lab/config.py` |
| Tier 1 values, validated | `BaseModel, frozen=True` with `Field` bounds | `ConstitutionConfig` in `trading/constitution.py` |
| Values inside the core | `@dataclass(frozen=True)` | `AccountState`, `Order` in `trading/constitution.py` |
| What the page receives | `monitor/schema.py` models (`extra="forbid"`, frozen) | `CandleData` |
| An LLM reply | a `BaseModel` + `parse_reply` | `Plan`, `Triage` in `orchestrator/state.py` |
| A fixed set of strings | `Literal[...]` or `StrEnum` | `Tier = Literal["free", "premium"]` in `orchestrator/coding.py` |
| A dependency you will fake | `typing.Protocol` | `Shell`, `BoardPort` in `orchestrator/board.py` |

✅ Right: validated, frozen, with bounds (`trading/constitution.py`):

```python
class ConstitutionConfig(BaseModel, frozen=True):
    """Tier 1 values. Changed only by the owner, through a pull request (PRD §2)."""

    version: str = "2026-12-24"
    dvol_mid_above: float = Field(default=45.0, gt=0)
    margin_band_low: float = Field(default=0.05, gt=0, le=1)
```

✅ Right: an LLM reply is parsed, validated and either accepted or raised as a failed attempt (`orchestrator/nodes.py`):

```python
for candidate in candidates:
    try:
        return model.model_validate(json.loads(candidate))
    except (json.JSONDecodeError, ValidationError) as err:
        error = error or err
raise ValueError(f"reply is not a valid {model.__name__}: {error}")
```

❌ Wrong: a dict from a model used as if it were valid:

```python
plan = json.loads(reply.content)  # crashes on prose, accepts any shape
steps = plan["steps"]  # KeyError, or a string instead of a list
if plan.get("confidence", 1) > 0.5:
    ...  # a missing value passes the bar
```

**`Any`:** allowed for a raw JSON record at the boundary (`dict[str, Any]` in `bot/journal.py`). Convert it to a typed value as soon as you read it.
**`# type: ignore`:** only with the error code and a reason, as in `tests/conftest.py` (`# type: ignore[typeddict-item]`).

## 4. No hidden globals

Allowed at module level: constants in `UPPER_CASE` that never change (`EPSILON`, `TARGET_TRIES = 5`, `MAX_AGE_S`), compiled regexes, `log = logging.getLogger(__name__)`.

Not allowed: a module-level list, dict or object that code mutates; a singleton client; reading `os.environ` at import time.

✅ Right: a shared lock is a named class attribute with the reason (`orchestrator/develop.py`):

```python
git_lock = threading.Lock()  # two agents share one repository: git takes turns
```

✅ Right: a cache belongs to the object that owns the data, and is bounded (`data/store.py`, `FlowStore._time_span`):

```python
if len(self._spans) >= SPAN_CACHE:  # a long-lived reader: forget the oldest parts
    for old in list(self._spans)[: SPAN_CACHE // 2]:
        del self._spans[old]
```

❌ Wrong: a module dict that grows forever and that tests cannot reset:

```python
_CACHE: dict[Path, list[FlowRow]] = {}


def read(path: Path) -> list[FlowRow]:
    if path not in _CACHE:
        _CACHE[path] = load(path)  # never evicted; stale if the file changes
    return _CACHE[path]
```

## 5. Naming

| Kind | Style | Example from the repository |
|---|---|---|
| Function | verb or the value it returns | `check_order`, `slice_amount`, `changed_files` |
| Boolean | a question | `kill_switch`, `connection_ok`, `building_trade` |
| Quantity | with its unit | `day_pnl_btc`, `amount_usd`, `MAX_AGE_S`, `FEEDBACK_CHARS` |
| Time | `now`, `at`, `start`, `end`: always an aware UTC `datetime` | `check_order(..., now, ...)` |
| Constant | `UPPER_CASE` with a comment or docstring | `TARGET_TRIES = 5` in `bot/manual.py` |
| Private helper | leading `_` | `_require_aware`, `_drawdowns` |

Use the PRD's words: B, slice, wall, range, C1–C13, tier, the exit levels X1–X4, `X5-edge`, `X5-wall`, `X5`, `X6-edge`, `X6-wall`, `X6` (`trading/exits.py`). Do not invent synonyms.

## 6. Errors

| Situation | Do | Example |
|---|---|---|
| Bad input at a boundary | `raise ValueError` with what was wrong | `_require_aware`: "now must be timezone-aware (UTC)" |
| A command failed | raise with its output | `orchestrator/board.py` `run`: "raise with its output when it fails" |
| The exchange refused | a specific exception type | `DeribitError`, `TradingHalted` in `execution/client.py` |
| A loop that must keep running | catch, `log.exception` with context, go on | `shadow/flow_exits_live.py`: "tick failed; the next one reads again" |
| An optional extra failed | `log.warning` and degrade visibly | `analyst/narrative.py`: no narrative, still a report |

✅ Right: catch broadly only where the loop must survive, and say so in the log (`shadow/flow_exits_live.py`):

```python
def tick(self, now: datetime, trade: LiveTrade | None, position: PositionSource) -> None:
    """Every 30 s close written since the last one; never raises. ..."""
    try:
        self._tick(now, trade, position)
    except Exception:
        log.exception("flow exits shadow: tick failed; the next one reads again")
```

❌ Wrong: the error disappears and the caller thinks it worked:

```python
try:
    await client.replace_stop(label)
except Exception:
    pass  # a slice without its stop, and nothing in the log or journal
```

**Never** `except: pass`, `except Exception: return None` without a log, or a bare `except:`.
A swallowed error around an order is a constitution breach (C7: every slice has its stop).

## 7. Logging vs the journal

| | The journal (`bot/journal.py`) | The log (`logging`) |
|---|---|---|
| For | Trading facts: decisions, orders, fills, refusals, stops | Operators: start, reconnect, slow reads, caught errors |
| Format | One JSON object a line, UTC, `event` + fields | Text, `log.info("%s: round %d of %d", name, used, rounds)` |
| Read by | the monitor, the analyst, the guard, the restart | a person, `scripts/deploy.sh logs` |
| Rule | Written **before** the action (intent first) | Never a secret, never a request with a token |

Use `%s` arguments in log calls, not f-strings (the message is built only when it is emitted).
See [observability.md](observability.md) for levels and the event table.

## 8. Docstrings and comments

✅ Right: why, with the issue (`data/health.py`):

> this module imports only the standard library and pyarrow: the recorders' CLI also loads DuckDB, httpx and pydantic, and on a busy machine took 6-19 s to start, longer than a health check should.

❌ Wrong: what the code already says:

```python
i += 1  # add one to i
```

## 9. Frontend (React 19, TypeScript)

| Rule | Why | Where |
|---|---|---|
| TypeScript `strict`, `noUnusedLocals`, `noUnusedParameters` | Catch mistakes at build time | `frontend/tsconfig.app.json` |
| No `any`; `typescript-eslint` strict | `any` turns the checker off | `frontend/eslint.config.js` |
| Types of server data come from `frontend/src/schema.ts` | One contract with the server (ADR 0008) | `import type { CandleData } from "../schema"` |
| **Never hand-edit `schema.ts`** | It is generated; CI fails on drift | `python -m agentic_daytrade_lab.monitor.schema_ts` |
| The browser does no trading arithmetic | B, limits and P&L are computed by the server with the constitution | `frontend/src/lib/account.ts` header |
| Show times in BRT and UTC through `lib/time.ts` | The owner reads BRT; the data is UTC | `bothZones`, `hhmm` in `frontend/src/lib/time.ts` |
| A size threshold the owner picks is a parameter, not a constant | The owner's choice (2026-12-28, #349): a select with the owner's default, saved on the device, validated on load | `FLOW_MIN_CHOICES`, `FLOW_MAX_CHOICES` in `frontend/src/lib/cockpitTape.ts` |
| A pure helper in `src/lib/` gets a `*.test.ts` beside it | Vitest, no browser needed | `frontend/src/lib/account.test.ts` |

To change what the page receives:
1. change the model in `src/agentic_daytrade_lab/monitor/schema.py`;
2. run `python -m agentic_daytrade_lab.monitor.schema_ts` (it rewrites `frontend/src/schema.ts`);
3. commit both; CI runs `python -m agentic_daytrade_lab.monitor.schema_ts --check`.

✅ Right (`frontend/src/lib/account.ts`):

```ts
import {
  SCHEMA_VERSION,
  type AccountData,
  type AccountStreamMessage,
} from "../schema";
```

❌ Wrong:

```ts
const data: any = JSON.parse(event.data);         // no type, no check
const pnlPct = (data.equity - data.start) / data.b; // trading maths in the browser
```

## 10. Dependencies

- A new runtime dependency goes in `pyproject.toml` with a comment saying why (see the existing ones: `numpy>=2  # the analyst's case study (#203) ...`).
- Heavy or optional libraries go in an extra (`ml`, `rag-embed`, `langfuse`), never in the image by default.
- `trading/` adds no dependency.
- Import optional libraries inside the function that needs them, as `llm.py` does for each provider.
