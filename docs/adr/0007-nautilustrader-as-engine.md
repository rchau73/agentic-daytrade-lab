# 0007. NautilusTrader as the backtest and live engine

- Status: Accepted, amended (2026-12-18): NautilusTrader for backtests and the strategy logic; live orders through our own Deribit client (`execution/`, #100), proven on testnet
- Date: 2026-12-18
- Story: #12 (E2). Spike code: [`spikes/nautilus/`](../../spikes/nautilus/); tests: `tests/test_nautilus_spike.py`

## Context

E2 (the research harness) and E4 (the playbook on testnet) need one engine that backtests the playbook and then trades it live, so that what was tested is what runs.
The PRD names NautilusTrader as the candidate "after a one-week spike recorded in an ADR".
The spike had to prove or disprove four points, against the other option, an engine of our own:

1. 30-second bars from Deribit trades, in backtest and live (Deribit has no 30 s bars).
2. The walls (E1) fed in as a custom data type that a strategy reads.
3. A buy-stop (stop-limit) entry and an exchange-side stop on **Deribit testnet** through the adapter.
4. The same strategy class runs in backtest and live unchanged.

What was used: NautilusTrader **1.231.0** (Python 3.13, macOS arm64 wheel), its Deribit adapter, and the lab's own E1 code unchanged: `build_candles` (30 s candles), `walls.snapshot` (the walls), `DeribitPublic` (trades).
The spike strategy (`spikes/nautilus/strategy.py`) is not the playbook: it does just enough to exercise the four points.
After a 30-second close lower than the one before, it places a buy stop-limit one tick above that candle's high (limit 4 ticks higher).
An unfilled entry is cancelled at the next close.
Once the entry fills, it places a reduce-only sell stop at the lower of the candle's low and the bottom of the put range (the PRD's initial stop, Q4).
It refuses to act on walls older than 2 minutes (C10).

## Evidence, point by point

| # | NautilusTrader | Proof | Own engine |
|---|---|---|---|
| 1 | **Proved, with one live gap** (block trades, see below). `BTC-PERPETUAL.DERIBIT-30-SECOND-LAST-INTERNAL`: Nautilus builds the bars itself from trade ticks, in backtest and live. The Deribit adapter's own (EXTERNAL) bars start at 1 minute, so INTERNAL is the only way and it works. | Backtest: the bars equal `build_candles` open, high, low, close, volume and close time, gaps included (`test_30_second_bars_match_the_labs_own_candles`), and on 15 recorded minutes of BTC-PERPETUAL (8,518 trades, 29 closed bars, all equal: `test_recorded_fixture_runs_end_to_end`, `logs/backtest_fixture_2026-12-18.log`). Live: `logs/live_sandbox_mainnet_2026-12-18.log`, a bar every 30 s, delivered 3–18 ms after the close. | Already have it: `build_candles` and the recorder (E1). |
| 2 | **Proved.** `WallData` is a `@customdataclass` (`spikes/nautilus/model.py`). Backtest: recorded rows go in with `add_data(..., client_id=WALLS)`. Live: a small `LiveDataClient` (`walls_client.py`) runs `snapshot` once a minute and pushes the same type. The strategy subscribes the same way to both. | `test_walls_arrive_as_custom_data`, `test_no_entry_on_stale_or_missing_walls`; the recorded window's 15 wall rows all reach the strategy; live log lines such as `walls spot 44557 put 39500-40500 call 59250-60750 regime POSITIVE/PINNING`, one a minute. | Trivial: a function argument. |
| 3 | **Proved in backtest and in a live sandbox; pending on testnet.** The adapter maps `STOP_LIMIT` → Deribit `stop_limit`, `STOP_MARKET` → `stop_market`, with `reduce_only` and a `LAST_PRICE`/`MARK_PRICE`/`INDEX_PRICE` trigger (`adapters/deribit/execution.py::_submit_order` passes `trigger_price`, `trigger_type` and `reduce_only` to the Rust WebSocket client; the [integration guide](https://nautilustrader.io/docs/latest/integrations/deribit) lists both order types as supported). Because the order type is sent to Deribit as such (no `emulation_trigger` is set), the stop should rest **on the exchange**, with Deribit holding the trigger; the testnet run must confirm it. | Backtest: entry triggered and filled, reduce-only stop placed at the put range's bottom and filled, position closed (`test_stop_limit_entry_then_reduce_only_stop`); on the recorded window the entry fills and the stop rests at 39,500 (`logs/backtest_fixture_2026-12-18.log`). Live, real trades, simulated fills: a first entry not triggered within its candle was cancelled; the next triggered and filled, then the reduce-only stop was accepted (`logs/live_sandbox_mainnet_2026-12-18.log`, 03:36:30–03:37:57 UTC). Testnet data connects without a key (`logs/live_sandbox_testnet_data_2026-12-18.log`). The testnet code path is tested without the network (`test_live_testnet_reads_keys_from_the_environment_only`). **Not yet run on testnet: needs the owner's testnet keys.** | To build: Deribit auth, `private/buy` with `stop_limit`, `private/sell` with `stop_market`, order and fill streams, reconnect, reconciliation. |
| 4 | **Proved.** `backtest.py` and `live.py` both run `WallStopStrategy` from `strategy.py`; only the node's clients differ (simulated venue vs. Deribit data + sandbox or Deribit execution). | `test_backtest_and_live_run_the_same_strategy_class`; the same decision lines come out of the backtest and the live log ("buy stop-limit trigger 44589.5 limit 44591.5 after close 44576.5", "entry filled; reduce-only sell stop at 39500.0"). | By design, if we write it so; but we would also write the simulator. |

The logs in `spikes/nautilus/logs/` are the runs' own output; only the host's details (machine id, OS, CPU, memory) were removed.

### The first testnet run of point 3 (through the Nautilus adapter; failed, see below)

Create a testnet account and an API key with trade permission at <https://test.deribit.com> (separate from mainnet), then:

```bash
pip install -e ".[dev,spike]"
export DERIBIT_TESTNET_CLIENT_ID=...       # read from the environment only, never a flag or a log
export DERIBIT_TESTNET_CLIENT_SECRET=...
.venv/bin/python -m spikes.nautilus.live --orders testnet --minutes 10
```

It trades 10 USD of BTC-PERPETUAL on testnet, with testnet trades, and the walls from mainnet (testnet's option open interest is not a market).
Accept when the log shows, for one entry: `OrderAccepted` for the `STOP_LIMIT` with a Deribit order id, `OrderTriggered` then `OrderFilled`, and `OrderAccepted` for the reduce-only `STOP_MARKET`; and the stop is visible as an open trigger order in the testnet web UI under "Open orders".
On stop the run cancels its orders and closes its position, so nothing is left on testnet.
Add the log to `spikes/nautilus/logs/` and move this ADR to Accepted, or record what failed.

## Testnet result and decision (2026-12-18)

**The testnet run of point 3 failed** (NautilusTrader 1.231.0, 10 min, the run is on #12):

1. **Fills of triggered stop-limits were lost.** Deribit replaces a triggered stop-limit with a new order under a new id; the adapter could not parse that order's report (`trigger_type … was equal to 'NONE'`). 4 of 8 entries filled on the exchange, the strategy never knew, and **no protective stop was placed**.
2. **Startup reconciliation failed** (`invalid type: floating point 50.0, expected i64`), so Nautilus believed the account was flat while it held a short of 11,600 USD.

**Decision: the owner chose option (a) on #12.** Execution goes through **our own thin Deribit order client** (#100, `src/agentic_daytrade_lab/execution/`); **NautilusTrader stays for backtests** and the strategy logic.

- `execution/state.py` is a pure state machine: entries, fills, protective stops, reconciliation. Every order carries a label (`adl-<run>-<trade>-<slice>`, its stop `…-stop`); a triggered stop-limit's new order id is linked back to its entry through the label and the order's `trigger_order_id`, which is the link Nautilus lost.
- The protective stop is a reduce-only `stop_market` resting **on the exchange**. It is placed as soon as any part of an entry fills, sized to the filled amount, and enlarged with `private/edit` as more fills arrive. A fill that races a cancel is protected the same way.
- `execution/client.py` speaks JSON-RPC over one WebSocket: testnet only (`DERIBIT_ENV=testnet` and the host `test.deribit.com`, or it refuses to start), the bot's own sub-account key (`DERIBIT_CLIENT_ID` and `DERIBIT_CLIENT_SECRET`) sent only inside `public/auth` and never in a URL or log line, and a fixed list of allowed methods. It subscribes to `user.orders.{instrument}.raw` and `user.trades.{instrument}.raw`.
- **Reconciliation.**
  - At startup it reads `private/get_position` and `private/get_open_orders_by_instrument`. If the account holds anything the bot did not open, it refuses to trade and says why. (Superseded by #393, decision 2026-12-28 "the exchange is the truth": the bot adopts such a position as its own trade, "found on the exchange", and adopts or cancels such orders; `bot/found.py`.)
  - Before each entry, the exchange position must equal the bot's own fills.
  - After a reconnect it subscribes again, replays the account's trades since the gap, and re-reads the open orders and the position. It halts on anything it cannot explain.
- The rerun of point 3 is `spikes/nautilus/live_own.py`. It makes `WallStopStrategy`'s decisions through the same rule functions (`spikes/nautilus/rules.py`, now used by both), on the lab's own 30 s candles from testnet trades and the walls from mainnet, with orders through this client:

```bash
.venv/bin/python -m spikes.nautilus.live_own --minutes 10 2>&1 | tee spikes/nautilus/logs/live_own_testnet_<date>.log
```

It trades the smallest size (10 USD) on the bot's sub-account. Accept when, for each filled entry, the log shows `fill entry … seen N ms after the trade` with N under 1000, then `protective stop … resting`, and the stop is listed under "Open orders" in the testnet UI while the position is open. The summary must say every filled entry was protected, and no key value may appear in the log. At the end the run cancels its orders and closes its own position.

**What this changes in the decision below.**
- Point 4 holds for backtests only. The live path does not run the Nautilus `Strategy` class. It runs the same decision functions with a different order route.
- E2's engine package keeps Nautilus for the research harness.
- E4's live trading builds on `execution/`.
- The block-trade gap of point 1 no longer applies to live bars: the live candles are the lab's own (`build_candles`), which already exclude off-book trades.

The status above stays **Proposed** until the reviewer reruns point 3 through the new client on testnet and records the result here.

## What the spike found that the PRD or E2 must handle

- **Bar timing.** Nautilus closes a 30 s bar on its clock, also when nothing traded (a flat bar); `build_candles` emits the no-trade candle only once the next trade arrives. Same values, Nautilus is earlier, which suits C10 (30 s candles ≤ 45 s old). At the end of a backtest the last, still-open bar is never emitted, as it should be.
- **Trade feed without a key.** Unauthenticated, the adapter subscribes to Deribit's `100ms` trades channel (trades batched every 100 ms, none dropped); with keys it uses `raw`. Enough for 30 s bars; the flow features (E1) may want the keyed `raw` feed.
- **Block trades and combo legs** must be filtered before they become trade ticks, as in `build_candles`; Nautilus would otherwise put a negotiated price into the bar's high or low.
  In the backtest `trade_ticks` does it. **Live it is not done yet:** the adapter turns every Deribit trade into a tick, and a `TradeTick` carries no block or combo flag, so a live 30 s bar can differ from ours when a block prints (none did in the spike's runs).
  E2 must close this gap before live trading, either by building the live bars from the lab's own trade feed (a data client like the walls one) or by filtering in the adapter; this is the main open risk of point 1.
- **The aggressor side matters to the simulator.** The simulated venue moves its bid/ask from each trade's side; trades with the right side (Deribit gives it) are needed, or a stop is rejected as "in the market".
- **Partial fills.** The simulator fills a 100 USD entry in parts against 10 USD trades; the stop is placed when the entry is complete. The playbook's tranches will need the same care.
- **Sandbox quirk.** In a first live run (log not kept) the sandbox reported `OrderTriggered` four times for one order; Nautilus logged `InvalidStateTrigger` and ignored the repeats. It did not recur in the committed run. Harmless here; a reason to use the sandbox for plumbing only.
- **The walls client fetches with a blocking call in a thread** (about 0.3 s a minute). Fine for 1-minute walls. The flow features (#20, `data/flow.py`, C10: ≤ 1 s) are pure and event-fed, so in Nautilus they would run inside an actor fed by the adapter's trade and book streams, not through a polling client like this one; that wiring is an E2 story, not tested here.
- **No native OCO or bracket on Deribit in the adapter**, and no trailing stop: the playbook's stops must be separate orders that the strategy moves itself (which it does anyway, to break-even).

## Options

| | NautilusTrader | Own engine |
|---|---|---|
| 30 s bars | Built in (INTERNAL bars) | Have it |
| Walls as data | Custom data + a 90-line client | Have it |
| Stop orders on Deribit | Adapter, with reduce-only and trigger types | Weeks: auth, order API, streams, reconnects, reconciliation |
| Backtest = live | Built in: same strategy, different clients | Must build a simulator matching live fills, fees and inverse P&L |
| Fills, fees, inverse contracts, margin, positions | Built in (inverse `CryptoPerpetual`, maker/taker fees) | Must build and test |
| Control and debuggability | Cython/Rust core; errors are sometimes a warning in the log | Full |
| Weight | 452 MB installed; pandas, uvloop, msgspec | None |
| Licence | LGPL-3.0 (used as a library, unmodified: fine for this MIT repo) | MIT |
| Change rate | A release every few weeks; adapter APIs still move | Ours |

## Proposed decision

**Build E2 and E4 on NautilusTrader**, with the lab's own data code as the source of truth:

- the 30 s candles and the walls stay in E1 (tested, recorded, compared with the exchange); Nautilus receives trades as ticks and the walls as `WallData`, and the strategy reads both;
- Nautilus is pinned (`nautilus_trader==1.231.0` in the `spike` extra today) and upgraded on purpose, with the backtest tests as the guard;
- the production code goes into a new package (e.g. `src/agentic_daytrade_lab/engine/`) that ports the spike's `model.py`, `walls_client.py` and runners with tests, as E2 stories; `spikes/nautilus/` stays as the record of this decision.

The status stays **Proposed** until the testnet run above passes; if the adapter fails on testnet, the fallback is Nautilus for backtest plus our own thin Deribit order client for live, which breaks point 4 and needs a new ADR.

## Consequences and cost

- **Saved:** a fill simulator, order state machine, inverse-contract accounting and a Deribit private API client — several weeks of work and the riskiest code in the system.
- **Paid:** a heavy dependency (452 MB) that is kept out of the package's runtime dependencies until E2 needs it; CI does not install it today, and the spike tests skip without it.
- **Paid:** learning Nautilus's model (actors, data clients, the message bus, order events). The spike is about 730 lines of code and 170 of tests, written in a day; the first E2 story should budget a day for the engine package.
- **Risk:** the Deribit adapter is young (Rust core; trailing stops, OCO and batch modify not implemented). The pin, the testnet acceptance run and the backtest tests are the mitigations.
- **Risk:** Nautilus's simulator is only as good as the data. Trades only give an L1 market; E5's fee and slippage study should check the simulated fills against testnet fills of the same orders.
- Nothing in the tier-1/tier-2 rules (constitution, playbook) needs to change for this decision.


## Testnet proof of the amended decision (2026-12-18)

The bot's own sub-account, 10 minutes, 10 USD a slice (`spikes/nautilus/logs/live_own_testnet_2026-12-18.log`):
- **Entry and fill:** a buy stop-limit was sent, triggered and filled. The client saw the fill 113 ms after the trade.
- **Protective stop:** a reduce-only stop-market was resting on Deribit 228 ms later, for the filled size. This is the step NautilusTrader's adapter missed.
- **Shutdown:** the client cancelled its orders and closed its own position. The summary reads "every filled entry was protected by a resting reduce-only stop".
- **Keys:** no key value appears in the log, checked by value.
