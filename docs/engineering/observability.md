# Observability

If the owner cannot see that something ran, why it decided what it did, and how old its data was, it is not finished.
Four tools, each with one job:

| Tool | Question it answers | Where |
|---|---|---|
| **The journal** | What did the bot decide and do, and why? | `<journal root>/journal/<ASSET>/<day>.jsonl`, `src/agentic_daytrade_lab/bot/journal.py` |
| **Logs** | Is the process healthy? What went wrong? | stdout, `scripts/deploy.sh logs <service>` |
| **Health checks** | Is each container alive and its data fresh? | `src/agentic_daytrade_lab/data/health.py`, `compose.yaml` `healthcheck:` |
| **C10 data age** | May the bot decide now? | `trading/constitution.py` `max_data_age`, the monitor's freshness message |

The orchestrator has one more, optional: Langfuse traces (`orchestrator/tracing.py`, `ADL_LANGFUSE_*`; off, nothing is sent).

## 1. The journal

One JSON object a line, one file per **UTC** day, written by `BotJournal.write` (`bot/journal.py`):

```python
def write(self, now: datetime, event: str, **fields: Any) -> dict[str, Any]:
    record = self.tag({"time": now, "asset": self.asset, "event": event, **fields})
    self._append(self.path(now), dumps(record))  # one whole write, then fsync (#393)
    return record
```

Every line has `time` (UTC ISO 8601), `asset` and `event`. A test trade's lines also carry `mode: "test"`.

### The events (from the table in `bot/journal.py`)

| `event` | When | Key fields |
|---|---|---|
| `bot` | started, took over a trade, refused to start, stopped, switch changed; `reconnected` after an outage (#393, "reconciled while down") | `status`, `reason`, `mode`, `reconciled` (position, orders, fills, sent, `fills_while_down`, `down_since`, `down_s`) |
| `trade` | a decision opens a trade | `trade` number, run, side, range, zone, stop edge |
| `exit order` | just **before** an exit order is sent | label, slices, `action`, levels, limit price, amount |
| `exit state` | after an exit decision | steps taken, base, levels used |
| `fill` | a fill of the bot's orders | price, `fill_time`, `fee`, `fee_currency`, `liquidity` (M/T) |
| `found` | #393: an order on the exchange the journal did not name, at start | `action` (adopted, cancelled), `role`, `label`, `order_id`, `reason` |
| `mark` | what the monitor draws: signal, entry, exit, stop | `trade_event`, `evidence` (levels, swings, flow gate, B, slice, drawdown left) |
| `open trade` | the open-trade card | side, average entry, slices, stops, exits taken |
| `close all` | the constitution's close-all (C3, C9, C11) | reason |
| `close` | a playbook rule closes the trade at once | reason |
| `continuation` | a trend continuation confirmed, its pullback or end | `watch` |
| `protective stop` | C7: a slice's stop refused or dropped | `action`: `retry`, `stop`, `flatten`, `error` |
| `trade closed` | the trade is flat: its last line | |
| `volume profile` | each 5-minute decision (recorded only) | `decision_time`, anchor, POC, value area, `vp_position` |
| `entry filter` | each 5-minute close (recorded only) | `decision`, rule, side, features, per-variant `keep`/`reason` |
| `error` | an order refused or not sent | label, reason |
| `shadow …` | hypothetical strategies, never orders | `shadow: true`, `trade` as a string id |
| `shadow decision` | a direction shadow's decision at a 5-minute close (PRD v3.48), beside the live one | `setup`, `side`, `verdict`, `opens`, `live`, `sigma_*`, `wyckoff_*` |

The rules also write their own lines (`playbook.journal_line`, `entries.journal_line`, `exits.journal_lines`): one per 5-minute close, "nothing" included.
With the direction shadows on (PRD v3.48), the 5-minute decision line also carries the sigma distance (`sigma_level`, `sigma_widths`, `sigma_bp`, `sigma_band`, or `sigma_missing` with its reason, never a zero) and the Wyckoff phase (`wyckoff_phase`, `wyckoff_event`, …), blocked closes included.

### The journal's rules

1. **Intent before action.** Write the line, then send the order. After a crash the restart finds a line for every order that might have been sent, and never places one twice.
2. **Append only.** Never rewrite or delete a line. A correction is a new line.
3. **UTC times only**, as `datetime` values; `dumps` converts them (`_json_default`: `value.astimezone(UTC).isoformat()`).
4. **No secrets, no request bodies**, no personal data.
5. **New fields are additive.** Readers (`monitor/journal_day.py`, `monitor/trades.py`, the analyst) must keep working with old lines.
6. **Recorded-only events say so** in the table ("Recorded only: no rule reads it").
7. **Update the table** in the `bot/journal.py` docstring when you add an event or a field.
8. **Power-cut safe (#393).** `BotJournal._append` writes each line whole, in one `write`, then `fsync`; a file whose last line a power cut tore gets a newline first. `BotJournal.lines` skips a line that is not whole JSON, logs it once and names it on the start line (`reconciled.torn_lines`): a reader never crashes on one. (The entries' lines `trading/entry_orders.py` writes go through `trading/journal.append_line`, not synced.)

✅ Right: the line first, with the facts a reader needs, then the action (`src/agentic_daytrade_lab/bot/stop_keeper.py`):

```python
write(
    "retry",
    **fields,
    label=stop_label,
    slice=number,
    role="stop",
    attempt=1,
    tries=1,
    reason="the stop is not on the exchange (refused or dropped): placed again at once",
)
...
protected = await client.replace_stop(label)
...
write("flatten", **fields, label=close, slice=number, amount=size, reason=reason)
await client.reduce_position({label: size})
```

❌ Wrong:

```python
log.info(f"retrying stop {label}")  # the monitor and the analyst never see it
journal.write(datetime.now(), "stuff", data=repr(obj))  # naive time, a vague name, an opaque blob
```

## 2. Logs

Every module: `log = logging.getLogger(__name__)`. The CLIs set the format once (`logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")` in `bot/cli.py`).

| Level | Use for | Example from the repository |
|---|---|---|
| `debug` | detail for a local investigation; off in the stack | |
| `info` | a state change an operator wants: start, ready, a round, a decision summary | `coding.py`: `log.info("%s: round %d of %d", self.name, used, self.rounds)` |
| `warning` | degraded but running; the next step will try again | `bot/trader.py`: `log.warning("health stamp not written: %s", error)` |
| `exception` | a caught error, with its traceback, inside a loop that goes on | `monitor/app.py`: `log.exception("could not read the bot's journal")` |
| `error` | a failure that needs a person, without a traceback | |

**Rules:** `%s` arguments, not f-strings; say what failed and what happens next ("the next one reads again"); never a key, a token or a request; no log line per tick at `info` (a tick is every 0.25 s: that floods the disk).

## 3. Health checks

Each long-running recorder has a `healthcheck:` in `compose.yaml` that reads a file the process already writes; the two servers (`monitor`, `tvhook`) answer an HTTP health route. `retention`, `markets`, `analyst`, `books` and `tunnel` have none (they sleep, or are not ours).

| Service | Check | Healthy when |
|---|---|---|
| `recorder` | `python -m agentic_daytrade_lab.data.health candles BTC-PERPETUAL` | last closed 30 s candle < 120 s old |
| `walls` | `… health walls BTC` | last wall row < 180 s old |
| `flow` | `… health flow BTC-PERPETUAL` | last flow row ≤ 1 s old (C10) |
| `bot` | `… health bot BTC --root /app/bot` | the order client was connected < 300 s ago |
| `xmarkets` | `… health xmarkets QQQUSDT` | QQQ's last live 1-minute bar < 120 s old (#328) |
| `tvhook` (profile `tvhook`) | `GET /healthz` on port 8010 | the receiver answers (ADR 0010) |
| `monitor` | `GET /api/health` | the server answers |

The thresholds are `MAX_AGE_S` in `data/health.py`.
The bot stamps `<journal root>/health/<ASSET>.json` (`connected_at`) only while its order client is connected, so a lost connection or a hung loop lets the stamp age and the container turns unhealthy. That is how the #289 freeze showed.

`data/health.py` imports only the standard library and pyarrow, so a check starts fast on a busy machine. Keep it that way.

## 4. C10: data age

The constitution refuses an entry on stale data (`trading/constitution.py`):

```python
max_data_age: dict[str, timedelta] = {  # C10
    "candles_30s": timedelta(seconds=45),
    "walls": timedelta(minutes=2),
    "flow": timedelta(seconds=1),
}
```

```python
if age is None or age > limit:
    shown = "missing" if age is None else f"{age.total_seconds():.0f}s old"
    return Refused("C10", f"{feed} {shown} (limit {limit.total_seconds():.0f}s)")
```

A missing feed is refused, not assumed fresh. The monitor shows the same ages (the freshness message in `monitor/app.py`), and `adl-flow age` prints the flow's.
A new feed the bot decides on must get an entry here (a tier 1 change: the owner decides) and a health check.

## 5. Times: UTC in data, BRT for the owner

| Where | Zone | How |
|---|---|---|
| Stores, journal, schema, logs, tests | **UTC**, aware `datetime` | `datetime.now(UTC)` in the shell; `tzinfo=UTC` in tests |
| The day boundary of books and journal files | 00:00 UTC | `BotJournal.path`: `when.astimezone(UTC).date()` |
| The monitor's labels | BRT (UTC−3), with UTC where it helps | `frontend/src/lib/time.ts` (`bothZones`, `hhmm`): "Open 21:00 BRT" |
| Messages and reports to the owner (PR text, issue comments, summaries) | **BRT** | write "04:40 BRT", never a bare time |

❌ Wrong: `datetime.now()` (naive, the machine's zone), a time without a zone in a message, a day file named by the local date.

## 6. Making a new feature observable

Answer these in the pull request:

| Question | Where the answer goes |
|---|---|
| What fact does it produce? | A journal event (name, when, fields), added to the `bot/journal.py` table |
| How will we know it is running? | An `info` log at start, a health check or a stamp if it is a new process |
| How will we know it failed? | `log.exception` with context; an `error` journal line if it was an order |
| How old is its data? | An age the monitor shows; a C10 entry if the bot decides on it (owner's decision) |
| Can the page show it? | A model in `monitor/schema.py`, `schema.ts` regenerated |
| Is it hypothetical? | `shadow: true` on its lines, never in the books |
