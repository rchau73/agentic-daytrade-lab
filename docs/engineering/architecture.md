# Architecture

How the code is split, which part may import which, and how to add a feature without breaking that.
Every package below is under `src/agentic_daytrade_lab/`.

## 1. The packages and their jobs

| Package | Job | Kind |
|---|---|---|
| `trading/` | The rules: the constitution (tier 1), the playbook, entries, exits, re-entries. Decisions as values. | **Functional core** (pure) |
| `data/` | Market data: Deribit client, recorders, Parquet stores, indicators, walls, flow, health checks. | Value types and pure maths, plus the recorders' I/O |
| `execution/` | The order client (`client.py`) and the exchange-side order state (`state.py`). | Imperative shell |
| `bot/` | The bot's loop (`cli.py`, `trader.py`), its journal, the manual desk, the stop keeper. Reads the stores, calls the rules, sends orders. | Imperative shell |
| `shadow/` | Hypothetical strategies run beside the bot. Journal only, never orders. | Shell around pure simulators |
| `monitor/` | The FastAPI server of the owner's page and its schema (`schema.py`). Reads stores and the journal. | Read side (plus owner commands) |
| `research/` | Studies and replays on long histories (`adl-research`). | Offline only |
| `analyst/` | The nightly report from the journal and the studies. | Offline, read only |
| `rag/` | The corpus over the PRD, ADRs and decisions (ADR 0009). | Offline |
| `orchestrator/` | The LangGraph SDLC agents: triage, gate, plan, review, code (ADR 0003, 0005, 0006). | Tooling, never in the trading path |
| `guard.py` | `adl-guard`: is it safe to load the machine now? Reads stores and the journal. | Read only |
| `config.py`, `llm.py` | Settings (pydantic-settings, `SecretStr` keys) and the LLM tiers (ADR 0004). | Shared |

## 2. The dependency rule

Arrows point the way imports may go. Nothing imports "up".

```mermaid
flowchart TB
    subgraph offline["Offline (never imported by the bot)"]
        research[research/]
        analyst[analyst/]
        rag[rag/]
        orch[orchestrator/]
    end
    subgraph shell["Imperative shell (I/O, clock, network)"]
        bot[bot/]
        execution[execution/]
        shadow[shadow/]
        recorders["data/ recorders + stores<br/>(cli.py, store.py, deribit.py)"]
        monitor["monitor/ (read side)"]
    end
    subgraph core["Functional core (pure)"]
        trading["trading/<br/>constitution, playbook, entries, exits"]
        values["data/ value types + maths<br/>(candles, walls, flow, indicators)"]
    end
    bot --> trading
    bot --> execution
    bot --> recorders
    bot --> shadow
    shadow --> trading
    monitor --> recorders
    monitor -. reads journal .-> bot
    trading --> values
    recorders --> values
    research --> trading
    research --> values
    analyst --> recorders
```

| Rule | Why | Checked today |
|---|---|---|
| `trading/` does no I/O: no files, network, clock, environment or randomness. | The same code must run in a backtest, in shadow and live (PRD E2), and give the same answer. | By review. Known exceptions below. |
| `trading/` may import only `data/` **value types** (`Candle`, `WallRow`, `FlowRow`, `IndicatorSet`) and the standard library and pydantic. | A rule reads values, not stores. | By review |
| The bot never imports `research/`. | Research code is heavy, changes daily and is not reviewed as production. | `grep -rn "agentic_daytrade_lab.research" src/agentic_daytrade_lab/bot` is empty |
| The monitor never places an order and never holds the trading key. | The page is read-only; an owner command is a file the bot executes (`bot/manual_channel.py`). | `monitor/manual.py` docstring; the monitor gets only the read-only key |
| The orchestrator never touches the bot, the stores or the containers. | The SDLC agents build code; they do not run the trading system. | `orchestrator/coding.py` `ALLOWED_COMMANDS` |

**Known exceptions. Do not copy them.**
- `trading/journal.py` appends lines to a file. The lines themselves are pure (`playbook.journal_line`, `entries.journal_line`); only the two `append` functions write.
- `trading/entry_orders.py` imports `execution.client` and `execution.state`: it is an adapter that lives in `trading/` for history. New adapters go in `bot/`.
- `bot/` imports a few readers from `monitor/` (`monitor/books.py`, `monitor/account.py`, `monitor/mode_ledger.py`, `monitor/schema.py`). New shared readers go in `data/`.
- `monitor/app.py` and `monitor/cli.py` import `research/cross_asset.py` to read its summary (`GET /api/research/markets`). Read only.

## 3. Functional core, imperative shell

The core decides. The shell reads the world, calls the core, and acts on the answer.
The clock is part of the world: **the shell reads it and passes `now` in.**

✅ Right: the shell reads the clock once per tick (`src/agentic_daytrade_lab/bot/cli.py`):

```python
await bot.tick(datetime.now(UTC))
```

✅ Right: the rule takes `now` and refuses a naive time (`src/agentic_daytrade_lab/trading/constitution.py`):

```python
def check_order(
    state: AccountState, order: Order, now: datetime, config: ConstitutionConfig
) -> Decision:
    """Allowed, or Refused by the first rule the order breaks."""
    _require_aware(now)
    if order.intent is Intent.EXIT:
        return Allowed()
```

❌ Wrong: a rule that reads the clock, a file or the environment:

```python
def check_order(state: AccountState, order: Order) -> Decision:
    now = datetime.now()  # untestable, and naive (no time zone)
    config = json.loads(Path("cfg.json").read_text())  # I/O inside the core
    if os.environ.get("ADL_KILL") == "1":  # hidden input
        ...
```

Why it matters: `tests/test_constitution.py` replays any moment with `NOON = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)`, and research replays months of history through the same functions.

✅ Right: the shell's stores never show the future to a decision (`src/agentic_daytrade_lab/bot/stores.py`):

> Every read filters on `now`, so a test (or a replay) that writes the future into the stores still never shows it to a decision.

## 4. The data flow

```mermaid
flowchart LR
    D[(Deribit<br/>public WS + REST)] --> R1[adl-candles record]
    D --> R2[adl-walls record]
    D --> R3[adl-flow record]
    R1 --> P[(Parquet stores<br/>data volume)]
    R2 --> P
    R3 --> P
    BK[adl-books<br/>00:00 UTC] --> P
    P --> B[adl-bot run]
    B <--> X[(Deribit testnet<br/>order client)]
    B --> J[(journal JSONL<br/>bot volume)]
    B --> H[(health stamp)]
    P --> M[adl-monitor]
    J --> M
    M -- owner command file --> C[(manual volume)]
    C --> B
    J --> A[adl-analyst] --> RP[(reports)] --> M
```

| Step | Writer | Store (in the stack) | Readers |
|---|---|---|---|
| 30 s and 5 m candles | `adl-candles record` (`data/candles.py`, `data/store.py`) | `/app/data` | bot, monitor, guard, retention |
| 0DTE walls, a row a minute | `adl-walls record` (`data/walls.py`) | `/app/data` | bot, monitor, guard |
| Flow every second, raw messages | `adl-flow record` (`data/flow.py`) | `/app/data` (`recent.parquet`, `latest.json`, day parts) | bot (C10), shadow, monitor |
| The day's book: B and the limits | `adl-books` (`monitor/books.py`) | `/app/data` | bot |
| Decisions, orders, fills | `adl-bot` (`bot/journal.py`) | `/app/bot/journal/<ASSET>/<day>.jsonl` | monitor, analyst, guard, `adl-bot status` |
| Owner commands | `adl-monitor` (`monitor/manual.py`) | `/app/manual` | bot (`bot/manual_channel.py`) |

Every store write is atomic (`data/atomic.py`: a temporary file, then `os.replace`), so a reader in another container sees the old file or the new one, never half.

## 5. The three tiers of rules

| Tier | What | Where | Who changes it |
|---|---|---|---|
| 1. Constitution | Day budget B, loss limits, macro blackout, C1–C13 | `src/agentic_daytrade_lab/trading/constitution.py` (`ConstitutionConfig`, `check_order`, `close_all_due`) and `docs/product/PRD.md` | **The owner only.** A pull request to `docs/product/` that the owner merges, then the code. |
| 2. Playbook | Entries, exits, re-entries, the walls | `trading/playbook.py`, `entries.py`, `exits.py`, `reentry.py`, … | The owner approves a proposal with evidence (a replay). |
| 3. Parameters | Values a model calibrates within tier 1's bounds | settings, research | The improvement loop (E6), champion vs challenger, the owner approving. |

For a coding agent this means: **any change under `src/agentic_daytrade_lab/trading/` or `docs/product/` needs the owner's merged decision.**
`orchestrator/develop.py` enforces it: a change to a `PROTECTED` path opens the pull request and sends the card to **Blocked** for the owner.
`PROTECTED` covers `trading/`, all of `docs/product/`, the agents' sandbox and gates (`orchestrator/coding.py`, `develop.py`, `policy.py`, `nodes.py`, `review.py`), the testnet guard (`execution/client.py`), `.github/`, `pyproject.toml`, `AGENTS.md`, `docs/engineering/` and `.claude/`: an agent never loosens its own rules or CI in its own PR.
The same paths are in `.github/CODEOWNERS`; `main` requires a pull request and the checks `check`, `ml`, `frontend` and `image`.

A choice the PRD does not cover goes back to the owner as a question on the issue, never into the code (docs/process.md).

## 6. How to add a feature without breaking the boundaries

1. **Find the layer.** Is it a decision (core), a read or write of the world (shell), a page (monitor + frontend), or a study (research)?
2. **Write the decision as a pure function** that takes values and `now` and returns a value (a dataclass, a decision). Test it first.
3. **Wire it in the shell.** The bot reads the stores, calls the function, journals the answer *before* it acts, then acts.
4. **Make it observable.** A journal event with its fields, added to the table in `bot/journal.py` (see [observability.md](observability.md)).
5. **Expose it to the page** only through `monitor/schema.py`, then regenerate `frontend/src/schema.ts`.
6. **New rule or new value of a rule?** Stop. It is tier 1 or 2: the owner decides first.

Example of the shape, from the repository: the owner's entry filter of 24/12 runs in shadow.
- the rule: `src/agentic_daytrade_lab/trading/entry_filter.py` (pure);
- the bot journals an `entry filter` event at each 5-minute close (`bot/journal.py` table): "Recorded only: no rule reads it".

## 7. SOLID, here

| Principle | In one line | Where it lives in this repository |
|---|---|---|
| **S** Single responsibility | One reason to change per module. | `trading/journal.py` only writes lines; the lines are built by `playbook.journal_line` and `exits.journal_lines`. `data/health.py` only checks ages and imports only the standard library and pyarrow, so a health check starts fast. |
| **O** Open/closed | Add by extension, not by editing the loop. | A new coder is a new class with `attempt(tree, message) -> Attempt` (`orchestrator/coding.py`, `Coder` protocol); `Developer.code` does not change. A provider order is a setting (`ADL_HEAVY_PROVIDERS`), not code (`llm.py`, `build_tier`). |
| **L** Liskov substitution | Any implementation can stand in for another. | `AiderCoder` and `ClaudeCoder` both return an `Attempt` and both reset the tree on failure, so `develop.py` and `bench.py` treat them the same. `tests/fake_deribit.py` stands in for Deribit behind the same JSON-RPC. |
| **I** Interface segregation | Small interfaces with only what the caller needs. | `Shell` in `orchestrator/board.py` is one `__call__`. `BoardPort` has five methods, the ones the agents use. |
| **D** Dependency inversion | Depend on a protocol; inject the real thing at the edge. | `Developer(setup, board: BoardPort, graph, shell: Shell = run, premium=None)`; `build_graph(models: Models, ...)`. Tests pass `FakeShell`, a fake board and `FakeListChatModel`. |

✅ Right: a narrow protocol and injection (`src/agentic_daytrade_lab/orchestrator/board.py`):

```python
class Shell(Protocol):
    def __call__(
        self, cmd: Sequence[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> str: ...
```

❌ Wrong: a class that builds its own world, so no test can replace it:

```python
class Developer:
    def __init__(self) -> None:
        self.board = Board()  # real GitHub in every test
        self.sh = subprocess.run  # real shell in every test
        self.models = build_models(Settings())  # reads .env, calls providers
```

Do not over-apply SOLID. A pure function is already the simplest unit. Add a `Protocol` only when a test needs a fake or there really are two implementations.

## 8. Where things go: a quick table

| You are adding… | Put it in | Not in |
|---|---|---|
| A trading rule or a rule's value | Ask the owner first, then `trading/` | anywhere else |
| A new indicator or data maths | `data/indicators.py` or a new `data/` module, pure | `bot/` |
| A new recorder or store | `data/` (+ a health check in `data/health.py`, a service in `compose.yaml`) | `monitor/` |
| Bot loop wiring, orders | `bot/`, `execution/` | `trading/` |
| A hypothetical strategy | `shadow/` (journal only, `shadow: true`, follows the live trade: [for-ai-agents.md](for-ai-agents.md) §4) | `bot/` order paths |
| A study or replay | `research/` + `docs/research/` | `bot/` |
| A page or chart | `monitor/schema.py` + `monitor/app.py` + `frontend/` | the bot |
| An SDLC agent step | `orchestrator/`, with a test that drives it with fake models | `bot/` |
| An architecture choice with trade-offs | an ADR in `docs/adr/` | a code comment |
