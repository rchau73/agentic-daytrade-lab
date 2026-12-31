# Performance and reliability

The bot runs 24/7 on the owner's Mac, in Docker, beside the recorders, the monitor and sometimes Ollama.
It holds a live testnet position with stops.
A slow loop is not a cosmetic problem here: it drops the exchange connection and leaves a trade unwatched.

## 1. The rules

| # | Rule | Incident behind it |
|---|---|---|
| 1 | **Nothing per tick may grow with history.** A tick reads a window, never "every day so far". | #289 / #290 |
| 2 | **Cache immutable reads**, keyed so a changed file misses, and bounded. | #289 |
| 3 | **Cap thread pools.** One thread for a small read; never a new pool per call. | #289 |
| 4 | **Never block the event loop.** Long sync work goes to `asyncio.to_thread`, or is cut into bounded chunks per tick. | #290 |
| 5 | **Bounded retries:** a count, a delay, then a clear final state. | #276, ADR 0003 |
| 6 | **Idempotent restarts:** write the intent to the journal before the action; on restart read it back. | `bot/journal.py` |
| 7 | **Order exchange operations by their constraints** (cancel before you add, stops before targets). | #276 |
| 8 | **Missing data is missing.** Never fill a gap with invented values. | #294 |
| 9 | **Every writable volume is created and owned in the image.** | #274 |
| 10 | **Atomic writes** for any file another process reads. | #176, `data/atomic.py` |
| 11 | **No heavy work while it matters:** no deploy or load while price is at a wall or a trade is open. | #124, `adl-guard` |

## 2. Case studies

### #289 / #290: a fallback that read every day's files froze the bot

**What happened (26/12, BRT).** The shadow runner (`shadow/runner.py`) runs inside the bot's async tick.
When `recent.parquet` (the last 120 s of flow) no longer covered a 30 s close, it fell back to `FlowStore.read_features`.
That was a DuckDB scan of the glob `date=*/*.parquet`: **every feature part of every day**, about 11,000 files, ~1 s and ~4.5 CPU-seconds per call, with a new DuckDB thread pool each time.
Once the loop was more than two minutes behind, every close took the fallback, so the backlog grew faster than it drained.
One tick lasted from 04:40 to 10:38 BRT. The Deribit connection dropped at 04:40 and could not reconnect, because the event loop was blocked. The health stamp stopped and the container went unhealthy.

**The fix (PR #289, `src/agentic_daytrade_lab/data/store.py`).** List only the days in `[start, end)`; read each part's time span once from its footer and cache it by path, size and mtime (parts never change); read only the parts that meet the window, in the calling thread; filter in Arrow before converting to Python.
One catch-up went from 436 s to 9 s.

✅ Right (`data/store.py`, `FlowStore.read_features` and `_time_span`):

```python
parts = [
    path
    for day in self.days(instrument, "features")
    if first.date() <= day <= (last - timedelta(microseconds=1)).date()
    for path in sorted(...)
]
...
key = (path, stat.st_size, stat.st_mtime_ns)
if key in self._spans:
    return self._spans[key]
```

```python
with duckdb.connect(config={"threads": 1}) as db:   # the candle store, called several times a second
```

❌ Wrong (the shape before #289):

```python
def read_features(self, instrument, start, end):
    with duckdb.connect() as db:                       # a new thread pool per call
        return db.execute(
            "SELECT * FROM read_parquet($glob) WHERE time >= $s AND time < $e",
            {"glob": f"{root}/date=*/*.parquet", ...},  # every part of every day
        ).fetchall()
```

**Still open (#290).** `shadow.tick` still runs synchronously on the bot's loop (`bot/trader.py`: `self.shadow.tick(now)`). The design: cap the closes handled per tick, or run it in a worker thread. The order client, the stops and C10 always come first.

✅ Right, elsewhere in the repository (`monitor/app.py`): the same kind of work runs off the loop:

```python
data = await asyncio.to_thread(self.shadow.step, now)
```

**Lessons for an agent**
- Ask of every read in a loop: "how many files does this open on day 1, and on day 300?" If the answer grows, it is a bug.
- A fallback path is still a hot path. Test it with a long history (`tests/test_flow_store_reads.py` runs 10 and 300 parts and fails if earlier parts are opened).
- A sync call in an `async def` blocks every other task: the order client, the reconnect, the health stamp.

### #274: a volume missing from the Dockerfile's `chown`

**What happened.** The manual volume (#269) was added to `compose.yaml`, but `/app/manual` was missing from the Dockerfile's `mkdir`/`chown`. A new named volume starts owned by root; the monitor runs as uid 10001. The owner's auto switch answered HTTP 500: `PermissionError: [Errno 13] Permission denied: '/app/manual/BTC'`.

**The fix.** The Dockerfile makes and owns every writable directory (`Dockerfile`, line with `chown adl:adl /app/data /app/bot /app/settings /app/reports /app/cases /app/manual`). `tests/test_dockerfile_volumes.py` compares every writable named volume in `compose.yaml` with that `chown`.

**Lesson.** A new volume, directory or setting is two changes: the compose file and the image. Add both in one pull request; the test catches the volume case.

### #276: Deribit `invalid_reduce` from the order of reduce-only operations

**What happened (24/12).** A manual trade had two slices, each with a reduce-only stop and target. Slice 10's stop filled; the position halved. Deribit cancelled the now-excess target of slice 9. In the same loop, `ManualDesk.sync` handled slices in number order: it re-placed slice 9's target **before** cancelling slice 10's target (the OCO sibling). The two targets added up to more than the position: `invalid_reduce_only_order` (code 11030).

**The fix (`src/agentic_daytrade_lab/bot/manual.py`, `ManualDesk.sync`).** First every OCO cancel, then every stop, then the targets. A refused target is retried at the next loop, at most `TARGET_TRIES = 5`, each retry journaled; then a final `error` line. A refused stop is placed again at once (C7), or the slice is closed at market.

✅ Right:

```python
# OCO first: a filled stop or target cancels its sibling before any other reduce-only
# order goes out. Deribit refuses a reduce-only order when those of the side add up to
# more than the position (`invalid_reduce_only_order`), ...
for s in slices:
    ...  # cancel the sibling
if trade.flattening is None:
    for s in slices:
        await self._keep_stop(s, now)  # C7: then every open slice's stop
    for s in slices:
        ...
        await self._rest_target(s, now)  # then the targets
```

❌ Wrong:

```python
for s in slices:  # per slice: place, then cancel
    await self._rest_target(s, now)  # refused: the sibling still counts
    await self._cancel_sibling(s, now)
```

**Lessons.** Write down the exchange's constraint in a comment where the order of calls depends on it. Teach the fake the rule (`FakeDeribit` gained the reduce-only refusal) and test the real sequence.

### #294: flat filler candles during outages

**What happened.** For 20–26/12 the recorder's 5-minute candles held **216 flat, no-trade filler candles** from outages (the Mac under load or asleep, the loop freeze of #289). They included the last 25 minutes before the monthly settlement on 25/12. A study read them as real and would have said a wall was not reached.

**The cause (`src/agentic_daytrade_lab/data/candles.py`).** `flat_gap` fills every interval between the last candle and the next with a candle at the last close and zero volume. That is right for a quiet market, and wrong for an outage: the two look the same on disk.

```python
def flat_gap(last: Candle, until: datetime) -> list[Candle]:
    """The no-trade candles between `last` and the candle starting at `until`, at its close."""
```

**The direction (issue #294, open).** On reconnect, backfill the missing candles from Deribit's history; mark any still missing as missing; show a candle gap on the monitor.

The monitor's live chart (`monitor/market.py`, #369) follows the same rule: a hole in `trade_seq` leaves the buckets between missing, a quiet market with no hole still gets its no-trade candles, and seeding takes the store as the recorder wrote it, gaps included.

**Lessons**
- "No data" and "zero" are different values. Use `None`, a `missing` flag or no row, never a made-up number.
- A filler written by the recorder is believed by every reader after it: the bot, the studies, the models.

## 3. Checklist for any loop, store or recorder change

| Question | Good answer |
|---|---|
| What does one tick read? | A fixed window: the last N seconds or the day's book. Not a glob of every day. |
| How does the cost grow over a month of data? | It does not. A test proves it with a long history. |
| Is any file read twice that never changes? | Cached by path, size and mtime, with a cap. |
| Does it create a thread pool or connection per call? | No: one thread (`use_threads=False`, `threads=1`) or one long-lived pool with `max_workers`. |
| Is there sync work over ~50 ms in an `async def`? | No: `asyncio.to_thread`, or bounded per tick. |
| What happens after a crash mid-way? | The journal has the intent; the restart reads it and does not repeat the order. |
| What happens if the exchange refuses? | A bounded retry, journaled, then a final state the owner can see. |
| What happens if data is missing? | It is shown as missing; C10 refuses decisions on stale data. |
| Does it write a file another process reads? | Through `data/atomic.py`. |
| Does it add a volume or directory? | In `compose.yaml` and in the Dockerfile's `mkdir`/`chown`. |

## 4. Retries and restarts, the repository's patterns

| Pattern | Where |
|---|---|
| Transient errors retried with backoff, a fixed count | `orchestrator/graph.py`: `RetryPolicy(max_attempts=3, retry_on=TRANSIENT_ERRORS)` |
| Bad answers retried with feedback, then a person | `orchestrator/graph.py`: `retry_or_escalate`, `max_attempts` |
| A refused order retried, capped, journaled | `bot/manual.py`: `TARGET_TRIES = 5` |
| Intent before action | `bot/journal.py`: "Intent is written before action … That is how a restart never places anything twice." |
| A capped premium run, counted before the call | `orchestrator/coding.py`: `Premium.take` ("a crash mid-run still uses the slot") |
| A bounded worker pool | `orchestrator/develop.py`: `ThreadPoolExecutor(max_workers=len(picked))`, at most `ADL_WIP_LIMIT` |

❌ Wrong: an unbounded retry:

```python
while True:
    try:
        await client.place_entry(...)
        break
    except DeribitError:
        await asyncio.sleep(1)  # forever, unjournaled, while the market moves
```

## 5. Load on the owner's machine

- Heavy jobs (the coding benchmark, Ollama, big replays, image builds with the stack busy) run at night or on weekends: `scripts/bench-night.sh` asks `adl-guard` first.
- Run checks and tests under `nice -n 19` on the owner's machine.
- Never deploy or restart while `scripts/deploy.sh guard` says busy (price at a wall, an order in flight, stale data; a trade open no longer holds it, #393; a wall does not hold it while the bot is paused and flat, the owner 2026-12-30). A coding agent never deploys at all (see [for-ai-agents.md](for-ai-agents.md)).

## 6. Runbook: power cut, outage, or a deploy with a trade open (#393)

The rule (decision 2026-12-28, "the exchange is the truth"): the exchange holds the truth for the position, the orders and the fills; the journal holds the context. The stops rest on Deribit, so a bot that is down leaves the position protected.

| What happened | What the bot does by itself | What to check |
|---|---|---|
| **Internet down, the bot running** | The order client reconnects with backoff. It replays the fills since the loss and protects them, adopts its own exit whose line was lost, cancels any other order it does not know, and checks the position. It journals `bot` `reconnected`, "reconciled while down" (`reconciled`: position, orders, fills, sent, `down_since`, `down_s`). The monitor shows "! Bot offline since HH:MM BRT" while it is down. | The `reconnected` line. A halt (a foreign fill, or a position the fills do not explain) is in its reason. The next restart adopts the position. |
| **Power cut, or the bot killed** | At the next start it reads the journal (a torn last line is skipped and named: `reconciled.torn_lines`), then the exchange: the fills while down (`while_down`), the resting orders (linked, resized, stops placed), the stop moves it had begun. It journals the start line with `reconciled`, `down_since` and `down_s`. | The start line, and the card's stops against the exchange. |
| **A position or orders the journal does not name** | They become a bot trade "found on the exchange" (side and average from the exchange, the stop kept or placed at once, live exits, no new slice). The orders that fit are adopted and the others cancelled, each journaled `found`. | The `trade` line's `stop_reason` (the playbook's rule, or C7's protective stop and why). |
| **A deploy with a trade open** | `adl-guard` waits only for an order request in flight (`health/<ASSET>-orders.json`, at most 30 s old) and for the price at a wall. The restarted bot resumes as after a power cut. | As after a power cut. |

**What still refuses to start** (`StartupRefused`, exit 3), and needs a person:
- an exchange position that the journaled trade's fills do not explain;
- a foreign fill in the replay window;
- a found position with no average price from the exchange.

Read the refusal's reason in the journal (`bot` `refused`). Then flatten from Deribit, or fix the journal, and start the bot again.

**Tests:**
- `tests/test_crash_restart.py`: a kill at every phase;
- `tests/test_exchange_is_the_truth.py`;
- `tests/test_durable_journal.py`;
- `tests/test_outages.py`;
- `tests/test_deploy_with_a_trade_open.py`.
