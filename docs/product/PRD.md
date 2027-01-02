# Agentic Day-Trade Lab — Product Requirements
Version 3.52 (draft) · 2027-01-01 · owner: PM · status: approved on merge

## 1. Summary

- **Who:** one trader, the product owner, trading their own capital (starting balance 1,000 USD). The repository is also the owner's public portfolio as an **AI / agentic SDLC engineer**.
- **Problem:**
  - The owner wants to day trade crypto 24/7 on rules instead of feelings.
  - The plan is to build positions inside the **put and call wall ranges** of the day's options and ride the flow from wall to wall.
  - **One asset at a time** (decided 2026-12-17): a bot trades the single asset it is set to, BTC for example, or ETH, never both. Its data, walls, flow, charts and orders are that asset's only. Another asset means another bot with its own setting, account and budget.
  - The bot must step aside around macro releases (or, later, trade them). The market is 24/7: 00:00 UTC closes the books, not the positions (C8).
  - Every "figure it out" and "monitor this" in the owner's description becomes a data-, ML- or RAG-driven study instead of a guess.
- **Solution:** a trading system in three tiers.
  1. A **constitution** of risk rules that never break.
  2. A **playbook**, the owner's strategy: wall ranges, 5-step entries on 30 seconds, 5-step exits on 5 minutes, break-even stops.
  3. **Parameters** that models calibrate from history and keep improving through an agentic loop. That loop proposes changes, proves them on data and asks the owner.
- **Why now:** the owner's experience running an options bot proved the methods: gamma walls, the flip and its range, a margin policy, a journal and a kill switch. A LangGraph orchestrator prototype exists.
- **An independent system** (decided 2026-12-17): the Day Trade system shares no code, data or process with optionsBot. The methods it borrows (the GEX method, the DVOL bands) are its own implementations, tested here. It records its own history. Nothing reads optionsBot's files at run time, imports its code or runs from its repository. Its recorded history (hourly option-chain snapshots) may be **copied** once into the system's own store for rules research and backtests: a duplicate the system owns, never a shared file.
- **Decision this version asks for:** approve the three tiers (§2), the constitution (E3), the playbook (E4) and the MVP epics E1–E4 and E7, and answer the questions left in §11.

## 2. Vision and the three tiers of rules

**Vision.** A day-trading system whose every decision is explained and whose every parameter is backed by data, which improves itself within rules it cannot break, and which is built and operated by AI agents with a person approving what matters.

| Tier | What it holds | Who can change it | How |
|---|---|---|---|
| **1. Constitution** (E3) | Budget, loss limits, the day boundary for the books, no trading through releases, stops on the exchange, kill switch | The owner only | A pull request with evidence. Tightening ships at once; loosening waits a full paper week. |
| **2. Playbook** (E4) | The strategy's structure: where it trades, how it enters, the exit levels and steps, the stop logic | The owner, on a proposal | The agents may propose a playbook change, with backtest and paper evidence. The owner approves. |
| **3. Parameters** (E5) | Wall-range width, the volatility forecast, trend and swing definitions, when two levels are "close", stop placement, tranche sizes, the runner's trailing rule, cross-asset liquidity signals | The improvement loop (E6), within bounds set in tier 1 | Proposed by models, tested walk-forward, run as a *challenger* in paper beside the live *champion*, promoted with the owner's approval |

**Principles**
1. **Do nothing is the default.** Every entry needs the 5-minute decision, the 30-second trigger and **a market-flow confirmation**. Without flow there is no entry.
2. **No guessing, no hoping.** A parameter is a measured value with its evidence, not a guess. Where the owner said "monitor" or "figure it out", there is a pipeline, a model and a metric.
3. **Decisions on candle closes.** The 5-minute close decides; the 30-second close times the entry. Nothing acts on a candle still forming.
4. **More stops than wins is expected.** The bot is judged by the week: payoff, expectancy and the budget limits, never the win rate.
5. **The market never closes; the books do.** 00:00 UTC closes the day for metrics and limits, not the positions.

**What we will not do:** close a good trade only because the date changed · trade for others or sell signals (§11) · let any model change tier 1 · add size beyond the playbook's 5 tranches.

## 3. Customer

| | |
|---|---|
| Persona 1: the trader | Experienced crypto options trader who reads gamma walls and flow and wants that reading automated intraday |
| Job | "When price reaches a wall range in the right regime, build my position inside the range with flow on my side, protect it fast, and let the big moves run." |
| Persona 2: the recruiter / hiring manager | Looks for proof of agentic AI, ML in production, data pipelines and RAG, and finds it in the README, the ADRs and the commit history |
| Base rate | In Brazil's mini-index futures, 97 % of individuals who day traded for more than 300 days lost money (Chague, De-Losso & Giovannetti, 2019). In Taiwan, fewer than 1 % of day traders were predictably profitable (Barber, Lee, Liu & Odean, 2014). The system's first duty is to find out, cheaply, whether this edge is real. |

## 4. Alternatives

| Alternative | Why not enough |
|---|---|
| TradingView strategies and alerts | Candles only; no options walls or flow; no learning loop |
| Freqtrade, NautilusTrader, vectorbt | Engines. NautilusTrader is the candidate to build on (decision pending the spike, §11). |
| Signal groups | Hope, not evidence |

## 5. Value proposition

For a trader who reads gamma walls, the system builds positions inside the wall ranges only when the flow agrees. It averages into a better price, protects the position at break-even fast, and lets the runner go when the market surprises. Its parameters keep learning from every trade, and its risk rules never move without the owner.

## 6. Validation ladder

| Step | What runs | Gate to the next step |
|---|---|---|
| 0. Research | Backtest of the playbook on recorded data (30-second candles from trades, walls rebuilt per minute from recorded open interest), fees and slippage included, walk-forward, last 3 months held out | Positive expectancy out of sample, net of costs |
| 1. Paper (Deribit testnet, mainnet data) | The champion and any challengers, side by side | 8 weeks: net positive, ≥ 5 of 8 weeks positive, zero constitution breaches |
| 2. Live, 1,000 USD | The champion | 8 weeks within the paper band |
| 3. Scale | The owner's call | One step a month at most |

**Kill criterion:** no edge in research, or paper failing its gate twice. The measured result is still the portfolio piece.

## 7. Metrics

All figures are net of fees and slippage, in multiples of the **day budget B** (E3), R, coin and USD. **The books count in BTC** (the goal is to accumulate BTC); USD is a reference only (decided 2026-12-19).

| Metric | Definition | Target |
|---|---|---|
| **North star: weekly net P&L in % of B** | Σ net P&L ÷ B, per ISO week | ≥ +3 % of B (owner's goal, decided 2026-12-19, to be checked against research) |
| Daily net P&L in % of B | Per UTC day | Target +1 % of B; drawdown −0.5 % of B (E3) |
| Payoff ratio | Mean winning trade ÷ mean losing trade (a trade = all its tranches) | > (1 − p) ÷ p for the measured win rate p |
| Expectancy per trade | In R, with its 95 % confidence interval | Lower bound > 0 after ≥ 100 trades |
| Average entry improvement | Average fill price vs the first tranche's price, in ticks and % of the range | Shows whether 5-step entries earn their extra stops |
| Runner contribution | P&L of exit step 5 ÷ total P&L | Reported |
| Re-entry contribution | P&L of re-entered slices ÷ total P&L, and the share of re-entries stopped out | Reported; shows whether re-entries raise the trade's return |
| Parameter improvement | Challenger vs champion expectancy on the same days | A promotion needs a significant improvement |
| Fee share | Fees ÷ gross P&L | Reported per setup |
| **Guardrail:** constitution breaches | Count | **0** |
| Day close | A snapshot at 00:00 UTC: balance with open P&L, B, the day's and the week's P&L | Every day, none missing |

Win rate is reported for context only.

## 8. Roadmap

| Now (MVP: research → paper) | Next | Later |
|---|---|---|
| E1 data platform · E2 research harness · E3 constitution · E4 playbook on testnet · E7 agentic SDLC · E9 monitor v1 (live chart) | E5 adaptive models · E6 improvement loop · E9 monitor: trades, decisions, experiments · go-live | E8 macro event playbook (payroll scalp) · a second bot on another asset (one asset per bot) |

## 9. Epics

### E1 · Data platform: market, options, flow, cross-asset, macro
<!-- epic: {"id": "E1", "status": "approved", "rank": 1, "rule_areas": ["marketdata", "gex"], "ui": false} -->
**Outcome:** every input the playbook and the models need, live and historical, reproducible, by 2027-01-31.
**Pipeline:**
- Orchestrated jobs (Prefect, open source) write Parquet files, queried with DuckDB.
- **Retention** (decided 2026-12-17). Data is rolled up to a coarser candle before the finer one is deleted:

| Data | Kept as | For |
|---|---|---|
| DOM and Times & Trades (millisecond book snapshots and aggressions, raw) | raw | the last **90 days** (decided 2026-12-22, `decisions/2026-12-22-raw-flow-90-days.md`; was 5 days), with a disk guard: alert under 10 GB free, oldest raw flow deleted first under 5 GB |
| Candles | 30 seconds | the last 90 days |
| Candles | 5 minutes (rolled up from 30 s) | from 90 days to 6 months old |
| Candles | 15 minutes (rolled up from 5 min) | from 6 months to 1 year old |
| Candles | 1 hour (rolled up from 15 min) | from 1 to 2 years old |
| Anything | deleted as stale | older than 2 years |

- Live data is recorded as it arrives, so backtests replay exactly what the bot saw.
- Every dataset has a quality check: gaps, staleness, outliers.

**Datasets:**

| Dataset | Grain | Source (free) |
|---|---|---|
| 30-second and 5-minute candles of the bot's asset (one asset per bot; it must have a 0DTE chain) | 30 s, 5 min | Deribit trades feed (30 s is built from trades) and chart API |
| 5-minute indicators: EMA 9, SMA 20, RSI (period: E5), session VWAP from 00:00 UTC, swing highs and lows (a fractal of 5 candles on each side, decided 2026-12-18; E5 M5 may refine it) | 5 min | Computed |
| Higher timeframes: 15-minute and 1-hour candles with volume, SMA 20, swing highs and lows (the M5 definition) | 15 min, 1 h | Computed from the same trades |
| 0DTE walls: gamma per strike from mainnet open interest, put and call walls and the next levels, the flip, the regime | 1 min | Deribit; the GEX method (gamma per strike from open interest, open-interest-dominance walls, the flip nearest spot) |
| **Flow (the confirmation):** Times & Trades (who is aggressing, buyers or sellers, and whether the aggression is growing) read together with the DOM (where the book stops the move, where liquidity is created, when a player pulls orders and gives way to the other side); also CVD, large prints, OI change, funding and basis | Tick, features every second | Deribit trades and order-book streams (WebSocket) |
| Cross-asset **inputs** (liquidity and the day's trend; read, never traded): VIX, DXY, Nasdaq-100 futures, US 2y/5y/10y yields, spot crypto ETF flows, stablecoin supply | Intraday where free, else daily | FRED (daily yields, VIX, dollar index); TradingView/Alpha Vantage for research; intraday sources are a story to verify (§11) |
| Macro calendar: time, impact, forecast, actual | Event | Official calendars (BLS, BEA, Fed) + FRED for times; Forex Factory export for forecast and impact |
| Sessions: Asia (Tokyo, HK/SG), Europe (London/Frankfurt), US/LATAM business hours, CME open and close, Deribit 08:00 UTC expiry | Clock | Computed, daylight saving handled |
| The bot's journal: every decision, order, fill and "do nothing" with its snapshot | Event | The bot |

**BTC and traditional markets** (2026-12-20): rolling correlations of BTC's returns with the Nasdaq-100, the S&P 500, the dollar index, gold, the VIX and the US 10-year yield (30 and 90 days, daily; intraday during US hours when a free source is verified), with a flag when the link changes regime. Shown on the Research page and in the analyst's weekly report; read only until a study shows a rule should use it.

**Stories (seed):** 30-second candles from trades · walls per minute (own GEX code) · flow features · cross-asset daily set from FRED · macro calendar · the walls recorder (the system's own history) · the retention roll-up · a one-time copy of optionsBot's recorded option chains.

### E2 · Research and evaluation harness
<!-- epic: {"id": "E2", "status": "approved", "rank": 2, "rule_areas": [], "ui": false} -->
**Outcome:** one engine that runs the *same* decision functions on history, in paper and live. Every parameter or playbook change is judged by it, by 2027-02-28.
**Scope:**
- The backtest runs on recorded data with fees and slippage.
- Validation is walk-forward with a held-out period.
- A log of every variant tried guards against overfitting, and the significance bar is adjusted for the number of variants.
- **Champion/challenger** runs on the same days.
- Experiment tracking in MLflow.
- A results report per run, which the RAG corpus indexes (E6).

**Engine:** NautilusTrader (Deribit adapter, custom 30-second bars, backtest = live) after a one-week spike recorded in an ADR. vectorbt handles quick sweeps.

### E3 · The constitution
<!-- epic: {"id": "E3", "status": "approved", "rank": 3, "rule_areas": ["margin", "sizing", "orders", "killswitch"], "ui": false} -->
**Outcome:** no order that breaks these rules can be sent. Tests prove it, and a weekly journal audit shows 0 breaches.

| # | Rule | Value (decided 2026-12-17 unless marked) |
|---|---|---|
| C1 | **Day budget B** = the full trade's position (USD notional) whose **initial margin** is the DVOL band's share of the collateral: **5 %** at DVOL ≤ 45, **10 %** at 45–70, **15 %** above 70 (daily close). B = band × collateral ÷ the exchange's initial-margin rate (quoted at the 00:00 book) | 22,979 USD collateral, DVOL 65.6, rate 3.09 % → B ≈ 74.4K USD (decided 2026-12-19, `decisions/2026-12-19-budget-from-margin-bands.md`; replaces 20–50 % of the margin balance) |
| C2 | **A trade** = up to **5 equal slices of B ÷ 5** notional each (2026-12-19). **Half size on quiet days** (2026-12-20, `decisions/2026-12-20-half-size-on-quiet-days.md`): on Saturdays, Sundays, NYSE full-day holidays and 24 Dec – 1 Jan (UTC), each slice is B ÷ 10; C3–C5 stay on the full B. **Every slice is capped by the drawdown left:** placed only if the loss in BTC (the inverse contract's: amount × |1/entry − 1/stop|) with all filled slices and this one stopped at the trade's stop (fees and one tick included) fits in the smaller of the day's and the week's drawdown left; otherwise it is made smaller, or not placed. **Never more than 5 slices open at once.** A re-entry (E4 §7) only replaces a slice already realised. | decided |
| C3 | **Daily drawdown −0.5 % of B, in BTC** (the day's equity in BTC, realized and open, net, vs the day's start in BTC; B fixed in BTC at the book: B ÷ the index at 00:00): reached → flat, no entries until the next 00:00 UTC | decided 2026-12-19 (was −1 B) |
| C4 | **Daily target +1 % of B, in BTC** (decided 2026-12-19, was +2 B): reached → open no new trades and **no re-entries** that day. **A trade still being built may finish its 5 slices:** the 5 slices are one trade (decided 2026-12-17). The open trade finishes normally: exit steps 1–4 are taken as they come, and the **runner (step 5) runs to its end**. Its stops are already at break-even (E4 §4), so it cannot give back the day's goal except by slippage. | decided |
| C5 | **Weekly drawdown −1.5 % of B, in BTC:** reached → no entries until Monday 00:00 UTC. Weekly goal **+3 % of B** (a goal, not a limit). | decided 2026-12-19 (was −3 B / +3 B) |
| C6 | **No limit on the number of trades:** the budget is the limit | decided (confirmed 2026-12-20: no daily trade cap) |
| C7 | Every tranche has a stop **on the exchange** from the moment it fills | always |
| C8 | **00:00 UTC closes the books, not the positions.** Crypto trades 24/7: at 00:00 the day's metrics are recorded, the day's P&L and limits (C3, C4) reset, and B is recomputed from the margin balance, open P&L included. An open trade carries over with its stops; its P&L from 00:00 counts in the new day. Monday 00:00 does the same for the week (C5). **A missed 00:00** (the bot was down): the day's book is recorded at the first run that day, marked late, and the day's P&L counts from it (decided 2026-12-18). | decided 2026-12-17 (replaces "flat before 00:00"); late book 2026-12-18 |
| C9 | **Close every position before a high-impact release**; no entries from T−15 to T+5 min, unless the event playbook (E8) is approved and enabled | decided; E8 parked until its event study (decided) |
| C10 | No entry on stale data or a degraded connection: 30-second candles ≤ 45 s, walls ≤ 2 min, **flow ≤ 1.5 s** (the flow is read second by second; decided 2026-12-17; 1 s until 2026-12-28). The flow's age is the time since the recorder last confirmed it is up to date with the exchange (a confirmation several times a second), not the time since the last whole second ended (decided 2026-12-28, `decisions/2026-12-28-c10-flow-age.md`) | always |
| C11 | Kill switch: cancel, flatten, stay idle | always |
| C12 | **Test mode** (2026-12-20, `decisions/2026-12-20-test-mode.md`): one owner switch, `counted` or `test`, fixed per trade when it opens. Test trades send real testnet orders but count in no metric, book, tile, analyst result or C3–C5; they have their own limits on the same B (−0.5 % a day, −1.5 % a week, test trades only). The monitor shows a TEST MODE banner and a Test panel. | decided 2026-12-20 |
| C13 | **The manual book** (2026-12-24, `decisions/2026-12-24-manual-trading-from-the-monitor.md`): the owner's trades from the monitor (E9) run on the bot's sub-account, never while the bot has a trade open, and the bot takes no new entry while a manual trade or entry is open. Manual trades count in no bot metric, book, tile, analyst result or C3–C5; they have their own limits on the same B (−0.5 % a day, −1.5 % a week, manual trades only). Size **3 × the C2 slice** a click (decided 2026-12-24, `decisions/2026-12-24-manual-size-3x.md`): 3 × B ÷ 5, or 3 × B ÷ 10 on quiet days; ≤ 5 slices open; the C2 drawdown cap applies to the manual limits. **The limits and the goal stay on B in BTC, not scaled:** −0.5 % of B a day, −1.5 % a week, a goal of +1 % of B a day (shown, not a lock); every fill has its stop on the exchange (C7, an OCO bracket); C9–C11 apply. | decided 2026-12-24 (size 3× in v3.33) |

**The bot monitors the budget and proposes calibrations** (E6): the size of B within the band, the daily and weekly limits, and whether C4 should stop trading or only tighten. Proposals go to the owner. No model changes a value.

**Restarts and outages: the exchange is the truth** (decided 2026-12-28, `decisions/2026-12-28-exchange-is-the-truth.md`; v3.46, #393). The account is used by the bot alone, so whatever it holds is the bot's.
- **Any stop, with a trade open:** a deploy, a crash, a power cut, or the internet or Deribit unreachable. At every start and every reconnect, the bot reads the position, the open orders and the fills since its last journal line from the exchange, adopts them and journals the difference ("reconciled while down"). The journal gives the context: the trade, its plan, its levels and its labels.
- **A position the journal does not name** (a lost line, a fill while down) is the bot's. It manages it as any other open trade:
  - its side and average price come from the exchange;
  - its stop is kept if one rests on the exchange; otherwise one is placed at once by the playbook's stop rule (C7);
  - its exits are the live rules from the current market;
  - its build counts as finished, so no new slice;
  - it is journaled "found on the exchange";
  - the start is no longer refused for it.
- **Orders the journal does not name** are adopted when they match the position (a stop, an exit) and cancelled otherwise, each journaled.
- **Deploys** may restart the bot with a trade open once the crash tests of #393 pass. They wait only while an order is in flight and while the price is at a wall.

### E4 · The playbook: wall ranges, 5 entries, 5 exits
<!-- epic: {"id": "E4", "status": "approved", "rank": 4, "rule_areas": ["entry", "exits", "orders", "reconcile", "gateway"], "ui": false} -->
**Outcome:** the bot runs this playbook on Deribit testnet, 24/7, journaling every decision with its reason, by 2027-03-31.

**1. Wall ranges (where it trades)**
- Each wall is a **range, not a line**, like a gamma flip's range but much narrower.
  - Example: put wall 40,000 → put range 39,920–40,080 on a normal day.
  - The width is ± a percentage of the wall's price, set by the **type of day** (UTC): **0.10 %** on weekends and holidays, **0.20 %** on normal days, **0.30 %** on high-volatility days (Friday, the month's last business day, options expiry) (decided 2026-12-18, narrowed the same day; under test).
  - While they are tested, the widths are **adjustable at runtime** without a deploy, and each wall row records the width it used.
  - These are starting values. The volatility study (E5 M2) calibrates them, including by session and around outside events.
- **Every ranked wall is traded:** the three walls on each side (ranked by gamma exposure) each have a range, and the playbook trades whichever range the 5-minute close is in or rejects at the edge of (the nearer wall if two overlap), not only rank 1 (decided 2026-12-19, `decisions/2026-12-19-trade-all-three-walls.md`).
- **New trades open only inside a wall range, or on a rejection at its edge** (§2, decided 2026-12-18). **Between the walls**, an open trade travels to its exits, and a pullback may re-enter slices already exited (§7 re-entries). It never opens a new 5-slice trade there (decided 2026-12-18).

**2. Decision (5-minute candle close)**
- **Positive gamma**, a 5-minute close inside the put range → **look to buy**.
- **Positive gamma**, a close inside the call range → **look to sell**.
- **A rejection counts too** (decided 2026-12-18): a 5-minute candle whose high reached the call range and that closed below it → **look to sell**; a candle whose low reached the put range and that closed above it → **look to buy** (the gamma rules below still apply). The journal records which rule fired.
- **Negative gamma:** price tends to break through the put wall to the next level, so there are **no buys at the put range for now** (decided). Sells keep the normal rules.
- **Neutral gamma** follows the positive rules (decided 2026-12-18).
- A close exactly on a range edge is inside. When the put and call ranges overlap, the bot does nothing, and the volatility is still recorded (decided 2026-12-18).
- **Trend continuation instead of defence** (decided 2026-12-18, `decisions/2026-12-18-trend-continuation.md`): when, on a 5-minute close, EMA 9 is above SMA 20 by at least the average body of the last 5 candles, the RSI moves within 50–70, the candle closes above the last swing high, and the flow confirms, the bot **buys at the call range instead of selling** (mirrored at the put range). It applies in either gamma regime. The entry uses the re-entry mechanics, RSI filter included (the trend-following table of §7, corrected 2026-12-23): after a candle touches or closes below EMA 9, SMA 20 or VWAP (the average defended), a buy-stop at that candle's close. The initial stop is the low of the buying candle. The targets and exits are unchanged. A trade open on the other side closes at once, and the bot looks for a re-entry in the new trend.
- **Later, confluence:** once the correlation and flow studies mature (E5 M10), a buy in negative gamma may be allowed when the playbook rules, the macro picture, money flow and price flow all converge and the measured probability supports it. That is a playbook change the owner approves, based on M10's evidence.
- **Higher timeframes weigh the decision (E5 M11, a hypothesis to prove):** the 15-minute and 1-hour swing highs and lows and SMA 20 act as strong resistance and support for the 5-minute trade.
  - **Stronger:** a sell at the call range near a 15-minute or 1-hour swing high or SMA 20 (mirrored: a buy at the put range near a swing low or SMA 20).
  - **Weaker:** price has been inside the call range for a while, and on 15 minutes it pulls back to the SMA 20 or the swing high on **very low volume**: that is a test, and price tends to return to the main trend. The 5-minute sell is less likely to work even though it is at a call wall, so it needs more volume and flow to confirm (mirrored for buys).
  - Until M11 has evidence, the bot only records these levels and the volume with every decision; it changes nothing (decided 2026-12-17).

**Direction shadows: walls near σ, and Wyckoff phase A** (decided 2026-12-30, `decisions/2026-12-30-sigma-and-phase-a-shadows.md`; tier 2, **record and shadow**, no live change):
- **Recorded with every decision:** the distance from the wall range to the nearest daily σ level (±1σ, ±2σ from the 00:00 UTC open), in range widths and bp, and the Wyckoff phase of the range episode (A, B, C, D or E).
- **Shadow "σ defence":** a wall range within one range width of a ±1σ or ±2σ level is defended (buy at the put range, sell at the call range), in either gamma regime. In the direction study it was right 60 % in sample and 54 % held out (`docs/research/direction-filters.md`; not proven).
- **Shadow "phase A":** the live decision only when the range is in Wyckoff phase A (the best phase in the study: 58 % / 57 %, thin).
- **No orders.** Both shadows use today's entries, stops and exits, and are reviewed after 40 trades each or 4 weeks.

**Shadow "σ2 touch": price near ±2σ, at a wall** (decided 2027-01-01, `decisions/2027-01-01-sigma-2-touch-shadow.md`; tier 2, **record and shadow**, no live change):
- **The trigger:** at a 5-minute close, the candle's low within **1 range width** of −2σ (or below it) with the put wall range within **2 range widths** of −2σ: look to buy at the put range. The mirror at +2σ: the high, a call range, look to sell. In either gamma regime, whatever the live rules decided.
- **Why a second shadow:** "σ defence" measures the wall range's distance to σ. On 1 January price came within 0.87 widths of −2σ and reverted, but Put 2's range was 1.62 widths away, so neither the live bot (negative gamma: no buys) nor "σ defence" bought.
- **Recorded with every decision:** the low's and high's distance to ∓2σ, in range widths and bp. The two distances (1 and 2 widths) are tier 3 settings.
- **No orders.** Today's entries, stops and exits. Reviewed after 40 trades or 4 weeks, with a replay on the research history because ±2σ days are rare.

**The 1DTE walls in shadow** (decided 2026-12-31, `decisions/2026-12-31-dte1-walls-shadow.md`; tier 2, **record and shadow**, no live change):
- **Recorded every minute beside the 0DTE walls:** the walls of the next day's expiry, computed the same way. The study (`docs/research/dte1-walls.md`) was ITERATE, and it could not test the hours before 08:00 UTC.
- **Shadow "1DTE walls":** the 5-minute decision on the 1DTE ranges, with today's entries, stops and exits. No orders. It is reviewed after 40 trades or 4 weeks, split before and after 08:00 UTC.

**3. Entries (only after a decision, only inside the range or its edge)** (decided 2026-12-18, replaces the pullback mechanics of 2026-12-17)
- **The gate:** after the 5-minute decision, the **market flow is a continuous go/no-go gate**: Times & Trades aggression on our side (the decayed aggression, calibrated in E5 M3), not tied to the 30-second candles. A no-go cancels any working entry; the decision stands until the next 5-minute close.
  - **The gate's margin and the slip** (decided 2026-12-27, `decisions/2026-12-27-gate-margin-and-slip.md`): go needs our side's decayed aggression to be **at least 1.2× the other side's** (was any margin: a near-tie counted as go). Each slice's stop-limit accepts up to **10 points of slip** past its trigger (was 2 points); past it, the slice is not sent.
- **How to read the flow: the DOM suggests, the T&T confirms, then decide** (decided 2026-12-28, `decisions/2026-12-28-dom-suggests-tt-confirms.md`; tier 2, **the method recorded; the live gate is unchanged**). The owner: "DOM indicates the trend and suggests the flow. The TT validates the suggestion as the aggression should confirm the reading, then a decision must be made."
  1. **The DOM suggests:** where the book is heavier, where liquidity is created or pulled, where it absorbs the move. That is the suggested direction.
  2. **The T&T confirms:** the aggression (market orders, big players and the flow tape) pushes the same way and grows. No confirmation, no trade.
  3. **Then a decision:** enter, wait or stand aside, under the playbook's rules.

  **The two T&T panels have different jobs** (the owner, the same day):
  - **The big players** (the larger prints, 1/5/10 BTC tiers): the institutional, smart-money aggression. It matters most for **strong moves** and should turn quickly, **red for a selling trend, green for a buying one**.
  - **The flow tape** (the smaller prints): it **confirms the current trend during a trade**.
  - **Both together, with the DOM "running like crazy"** (levels pulled or eaten fast), usually sign **a breakout and its direction, or a reversal**. A reversal that is strong and **against an open trade** is a signal to get out. This is the same reading as the shadow "exit on reversal" (2026-12-23, §6) and the rule "Flow against" (§4), which it feeds; neither changes here.

  Today the live gate reads the T&T side only (the 1.2× margin above). The DOM side is measured first: the flow-state shadow, the owner's flow labels (#371, which store the DOM imbalance with the aggression) and M3 calibrate it. Making the DOM's suggestion a condition of the live gate is a later decision with that evidence.
- **The entry:** with the decision and the gate go, a **sell-stop at the close of the last 30-second candle** (a buy-stop for a buy). If the price comes back our way through it, the slice fills; if not, it was not a trade.
- **Moving the stop:** while it has not filled, each new 30-second close **inside the range or its edge** moves the stop to that close, so the average entry improves and the stop distance shortens.
- **The edge:** one half-width of the range beyond its border on the side the price leaves toward. **No slice is placed or moved beyond the edge:** the bot never chases.
- **Slices** (decided 2026-12-18; **the DCA order removed 2026-12-27**, `decisions/2026-12-27-no-dca-order.md`): each fill is one slice of B ÷ 5, at most 5. Since 2026-12-27 the next slice needs **no better price than the previous fill**: every 30-second close inside the range and its edge, short of the trade's stop, with the flow gate go, places or moves the next slice's stop entry, on either side of the previous fill. ~~**Slices, like a DCA** (decided 2026-12-18, `decisions/2026-12-18-dca-entries-and-swing-stop.md`): each fill is one slice of B ÷ 5, at most 5. **E2 to E5 always fill below the previous fill** (above it for a sell): the next slice's buy-stop is placed or moved only to a 30-second close below the previous slice's fill price, with no fixed step, so the average falls toward the stop while the bot waits for the reversal. A trade may stay smaller than 5 slices. The position is a USD amount, not a count of contracts, so it still exits in the **5 steps, runner included**, each step a share of the position held (decided 2026-12-17).~~
- **Pullback slices** (decided 2026-12-20, `decisions/2026-12-20-pullback-slices.md`; **live on testnet since 2026-12-27**, `decisions/2026-12-27-pullback-slices-live.md`, which adds the RSI table: the touch at EMA 9 needs the re-entries' RSI band of §7, **50–60 for a long and 40–50 for a short** since 2026-12-27 (U1); the flow gate must be go, in the trade's favour): with a trade open and fewer than 5 slices, a 5-minute candle that touches EMA 9 (low ≤ EMA 9 for a long), does not close below SMA 20 and closes back above EMA 9, while EMA 9 is above SMA 20 by at least the average body of the last 5 candles and the flow gate is go, adds the next slice **even above the previous fill**, inside the range or between the walls. The touch candle must not close across EMA 9; a close across SMA 20 against the trade ends pullback slices for that trade; between the wall ranges, none when EMA 9 and SMA 20 crossed 2+ times in the last 12 five-minute candles (a lateral market); inside a wall range the standard rule applies. Adds only: never a new trade. The pullback slice has **its own stop** one tick beyond the touch candle's low (≥ 25 bp from its fill); earlier slices keep theirs.

**4. Stops**
- **Initial:** at the **previous 5-minute swing low** (the last confirmed one when the trade is decided), **one stop shared by every slice**, not moved while the trade builds. If the swing low lies beyond the range's edge, the stop goes at the edge. Sells mirror it with the previous swing high. If it is stopped, the cycle starts again (decided 2026-12-18, replaces the lowest-30-second-candle rule).
- After the **first exit**: all remaining stops move to **break-even that pays its fees**: the average entry ± (the round trip's taker fees + a small profit, starting at 0.05 %), so a stop-out there nets a small win (decided 2026-12-20, `decisions/2026-12-20-one-exit-per-slice.md`; replaces "2 stops after exit 1, all after exit 2").
- **Recovery:** if price stops out the break-even tranches and a new entry appears, re-enter only **below the last average price** (above it for sells), with flow confirmation.
- **Flow against:** if the flow turns strongly against the trade after a stop level has been hit, close the remaining tranches.

**5. Exit levels (executed on touch, in the trade's favour)** (decided 2026-12-18: an exit never waits for a candle close)

| Level | Long (exit = sell) | Short (exit = buy) |
|---|---|---|
| X1 | EMA 9 | EMA 9 |
| X2 | SMA 20 | SMA 20 |
| X3 | VWAP | VWAP |
| X4 | Previous swing high | Previous swing low |
| X5 | The next wall range (call range). **The one 30-second exception:** inside that range, a 30-second sell signal triggers the exit. | The next wall range (put range), mirrored |

- **Only on the trade's favourable side** (decided 2026-12-23, `decisions/2026-12-23-averages-are-pullbacks-in-trend.md`): at each 5-minute close, X1–X3 (EMA 9, SMA 20, VWAP) are exits only if they lie on the target side of the price (below it for a short, above it for a long). When the price is on the trend side of a level (a short below it), the level is not an exit: a touch is a pullback and a re-entry (§7). An exit order is never placed on the wrong side of the market (a reduce-only limit that would fill at once).
- **Close levels merge:** when EMA 9, SMA 20 and VWAP are "close" to each other, they count as one target, and the next exit moves to the following level.
- What "close" means is calibrated in E5. It starts as 0.25 × the 5-minute ATR.
- **Exits execute on touch, with no RSI filter** (decided 2026-12-18; the RSI applies to entries only): the exit order rests on the exchange at the level (a reduce-only limit) and fills when the price reaches it; it never waits for the 5-minute close.
  - The levels (EMA 9, SMA 20, VWAP, the swing) are re-read at each 5-minute close, and the resting orders move with them.
  - X5 keeps its 30-second signal inside the next wall range.

- **No exit inside the entry range** (decided 2026-12-23, `decisions/2026-12-23-exits-beyond-the-range.md`; live after a quick replay): an exit level (X1–X4) inside the wall range the trade was entered in, or not yet past that range's far edge on the target side, does not fire: the breakout has not happened. The first exit is the first level beyond the edge that pays the trade's fees (§6); with none, X5.
- **The anchored volume profile (a hypothesis, recorded):** a VPVR anchored at the swing where the move started (often 1–3 ranges back), with its POC, value area and the high-volume node near the entry range, is recorded with every decision and exit and drawn on the monitor. In the owner's words, "it is the node that rules the breakout": if the study (E5) shows the node's edge marks the breakout better than the range's edge, the node replaces the range in the rule above (a later owner decision).

**6. Exit steps**

| Step | When | Size |
|---|---|---|
| 1 | The first level reached: cuts the risk | 15 % |
| 2 | X2 or X3 | 20 % |
| 3 | X4 | 20 % |
| 4 | X5 | 20 % |
| 5 | **The surprise:** the market is strong in our favour and passed the last wall target. Target the next wall, trail the stop at the **open of the last impulsive candle** (its volume confirms), never at a small candle. | 25 % |

**One exit per slice** (decided 2026-12-20, `decisions/2026-12-20-one-exit-per-slice.md`; replaces the shares above and "every trade has all 5 steps", 2026-12-17): **x slices entered = x exits**, each closing one whole slice; a re-entered slice adds one exit back (1 = 1).
- **First exit** (decided 2026-12-27, `decisions/2026-12-27-first-exit-at-the-averages-and-no-breakout-add.md`; replaces "pays the fees of the whole trade"): there is always an intermediate exit between the ranges. The first exit is the nearest of **EMA 9 or SMA 20** beyond the entry range's edge (§5, decided 2026-12-23) that pays **its own slice's** round-trip fees, counting the resting exit limit as maker, plus 0.05 %. If neither average pays, it is the first ladder level (§5, merge rule included) that does, on the same test. After it, the stops go to break-even as before.
- **Middle exits:** the following levels in order.
- ~~**Last exit:** the final target, the next wall range (X5).~~ **The wall ladder** (decided 2026-12-27, `decisions/2026-12-27-wall-exit-ladder.md`; replaces "the last exit is X5" as one price): the exits after the ladder (X1–X4) take the **levels of the next wall ranges, in order**: the next range's near edge (its bottom for a long), its wall, its far edge (X5), then the same three levels of the range after it. Each exit is one slice, one level. A level the 5-minute close has passed, or that does not pay the fees, is skipped. With more slices than levels, the extra ones go to the last level. Example (trade 5994675, long, 5 slices): X4 50,299.5 → 50,898 → 51,000 (the wall) → 51,102 → the runner; before, exits 2, 3 and 4 all rested at 51,102.
- **The runner** (step 5 above) exists only when all 5 slices were entered.
- **One slice targets X4.** ~~If its price leaves the wall range in the trade's favour, on a 30-second close outside it the bot adds a second slice …~~ **No breakout add** (decided 2026-12-27, `decisions/2026-12-27-first-exit-at-the-averages-and-no-breakout-add.md`). A price leaving the wall range in the trade's favour adds no slice and does not end the build; the DCA rule (§3) is unchanged. The replay kept the old add as an option.
- Example: 2 slices → the first fee-paying level, then X5.

**The range edge as the first target for pullback entries** (decided 2026-12-28, `decisions/2026-12-28-first-exit-edge-shadow.md`; **shadow** until the owner promotes it, tier 2):
- For a trade entered on a **continuation pullback**, the shadow takes the **entry range's far edge** on the target side as the first exit, when it pays the slice's fees and is nearer than the live first exit. Everything after it is today's rule.
- The goal is the first slice's: less risk, with the stop at break-even sooner. In the replay (`docs/research/first-exit-target.md`) it filled the pullbacks' first exit more often (15 % → 25 %) without proving a better net (−14.2 → −12.2 bp, about 99 trades).
- **Recorded next to each live pullback trade; no order.** The owner reviews it after 40 pullback trades or 4 weeks.

**The last target follows the flow; exit on reversal** (decided 2026-12-23, `decisions/2026-12-23-exits-beyond-the-range.md`; **shadow** until the owner promotes it):
- **Flow-trailed target** (not the runner, which keeps its own rule and goes even further): while the aggression is on the trade's side and the price does not return to EMA 9, the last target's resting exit steps outward as the price nears it. For a long: range low → the wall → range top → the next wall's range low, and on. A short mirrors it.
- **Exit on reversal (exit only, no reversal trade):** at a 5-minute close, a strong aggression balance against the trade, with the price stretched from EMA 9 and SMA 20 and near a daily σ level from the 00:00 UTC open, closes the **whole trade: every open slice and the runner** (clarified 2026-12-23). The runner's "run far" gives way to the reversal. The three conditions are needed together: a single strong opposing candle came mid-move on 2026-12-22 and the move went on. The replay calibrates the thresholds.

**7. Re-entries: the goal is always the wall range** (decided 2026-12-17)
- Exits 1, 2 and 3 are **intermediate**: they lock in profit, but the trade's real target is the next wall range.
- When price **pulls back** after an intermediate exit, the bot **re-enters one slice** (B ÷ 5) at any of these levels:
  - EMA 9, when **50 ≤ RSI ≤ 60 for a long (40 ≤ RSI ≤ 50 for a short)** (decided 2026-12-27, `decisions/2026-12-27-unified-pullback-rule-u1.md`; replaces ≥ 65 / ≤ 35 of 2026-12-23): the RSI on the trend side, not at an extreme. ~~EMA 9, when RSI ≥ 65 for a long (≤ 35 for a short): the RSI follows the trend (corrected 2026-12-23, `decisions/2026-12-23-averages-are-pullbacks-in-trend.md`; the 2026-12-18 values were inverted);~~
  - SMA 20, when 40 ≤ RSI ≤ 60;
  (the RSI filters belong to re-entries only: once the market has taken a direction, EMA 9 and SMA 20 mark the pullback's limit; the first entry (§3) and the exits have no RSI filter, decided 2026-12-18)
  - VWAP, on a **retest**, with no RSI filter (decided 2026-12-23): after a 5-minute close through the VWAP in the trend's direction, a later candle reaches it again and closes back on the trend side (a rejection), with no close back across it in between. A touch with no earlier cross is not a VWAP re-entry. The entry and the stop follow the 30-second rules below (2026-12-24).
- Each slice realised by an intermediate exit can be bought back, and the trade keeps cycling toward the wall range. This raises the trade's return on the same budget.
- **The touch inside the forming 5-minute candle** (decided 2026-12-27, `decisions/2026-12-27-touch-inside-the-forming-candle.md`; ~~live after its replay, #311~~ **off since 2026-12-27**: the replay with U1 was against it, `decisions/2026-12-27-intra-candle-touch-off.md`; built and kept behind `intra_candle`). A re-entry or pullback slice at EMA 9 or SMA 20 is armed when the price touches the average **while the 5-minute candle is still forming**, not only at its close. It uses the averages and the RSI as of that moment (the forming candle at the last price), the RSI table and the strong-trend test of the last closed candle, and the flow gate go. The order then follows the 30-second entry below. The arming lapses at that 5-minute close, and a close across the average against the trade cancels an unfilled order.
- **Decided on 5 minutes, entered on 30 seconds** (decided 2026-12-24, `decisions/2026-12-24-reentry-on-30s-with-a-time-stop.md`):
  - the pullback is decided on a 5-minute close, which arms it until the next 5-minute close;
  - **a strong trend is required** at that close: the close, EMA 9 and SMA 20 in order on the trade's side, with the close below EMA 9 below SMA 20 for a short (mirrored for a long), the close on the trend side of the VWAP, and EMA 9 apart from SMA 20 by at least the average body of the last 5 candles;
  - **the entry on the 30-second candles** (refined 2026-12-26, `decisions/2026-12-26-reentries-live-with-the-30s-pullback-entry.md`): after a 30-second close (the entry candle), wait for the **next** 30-second candle to move against the trade by at least max(¼ of the entry candle's range, ¼ of the median range of the last 20 closed 30-second candles); then place a sell-stop (a buy-stop for a long) **at the entry candle's close**, no tick added. If the next candle does not move against the trade, no order; the next 30-second close starts again, until the arming ends. It is never at the 5-minute close. The continuous flow gate applies;
  - **it needs a market-flow confirmation;**
  - never more than 5 slices open (C2).
- **The re-entered slice's stop** (decided 2026-12-27, U1): the farther of one tick beyond the running 30-second fill candle (2026-12-26) and **25 bp from the entry trigger**, the pullback slices' minimum. The 25 bp is to be replaced by a volatility-scaled minimum if study #313 shows one. ~~**The re-entered slice's stop:** one tick beyond the high (for a short; the low for a long) of the **running 30-second candle in which the order fills**, as of the fill (refined 2026-12-26; was the candle whose close set the entry, 2026-12-24; replaces the 5-minute touch candle of 2026-12-23).~~
- ~~**The time stop** (decided 2026-12-24): at the third 30-second close after the fill, if that close is not beyond the entry price in the trade's favour, the re-entered slice closes at market.~~ **No time stop** (decided 2026-12-27, U1): the replay showed the tight stop, not the time, killed the re-entries.
- **No re-entry once the trade has reached X5**, and none beyond the trade's X5 (decided 2026-12-24).
- **No VWAP cross or retest in the first hour of the UTC day** (00:00–01:00 UTC; decided 2026-12-24): the session VWAP has just reset.
- **Not yet a rule:** the owner also exits on the flow (exhaustion or a strong reversal closes the whole trade; in doubt and in gain, the re-entered slice). It stays a target for the flow models (E5, #248 in shadow).
- **Live (testnet) since 2026-12-26:** the owner turned the re-entries on, to compare the live trades with the replay of the 30-second entry (`docs/research/live-candle-entry.md`). It is a paper test: C2–C5 apply, and quiet days keep half size. A replay or live result worse than the rules without re-entries over two weeks turns them off again.
- **Before the first exit too** (decided 2026-12-23): with the price on the trend side of EMA 9, SMA 20 or VWAP, a pullback to it re-enters one slice even while the trade is still building, before any exit. It is an exception to the DCA order (§3), still within C2, and it adds one exit. On the same candle as a pullback slice (§3, #222, shadow), one slice is added, not two.
- **After the daily target (C4, +1 % of B):** no re-entries. The day's goal stays protected, and only the open slices and the runner continue (decided).

**Always exit:** stop hit · a high-impact release approaching (C9) · daily loss limit · kill switch.

**8. Defended levels: a flow setup, inside and outside the wall ranges** (decided 2026-12-20, `decisions/2026-12-20-defended-levels-shadow.md`; **shadow mode** until the owner promotes it)
- **Levels:** 5-minute swings (5/5), the previous day's high and low, the day's open and its % levels, the σ levels, round numbers.
- **Defended:** ≥2 tests rejected at the level, plus a flow sign: absorption, the DOM refilling, or delta turning. Each signal has a score and a reason.
- **Entry:** a stop order beyond the rejection candle on a 30-second close. **Stop:** a few ticks beyond the defended extreme, plus a time stop (fail fast).
- **Exits:** break-even at +1R, a partial near 2R, a runner only on a confirmed breakout, trailed by 5-minute swings toward the next wall, σ or % level (run far).
- **Shadow mode:** drawn on the monitor and journaled as hypothetical trades, no orders, for at least 1–2 weeks. Promotion to live is a later owner decision.
- **When live, outside a wall range:** at most 1 slice, risk at most 0.1 % of B. **Against the gamma rule:** only with a high score, at half size.

### E5 · Adaptive models: every "figure it out" becomes a model
<!-- epic: {"id": "E5", "status": "approved", "rank": 5, "rule_areas": ["entry", "exits", "sizing"], "ui": false} -->
**Outcome:** each tier-3 parameter has a model or a study behind it, with a baseline, out-of-sample evidence and a monthly re-fit. Each model must beat a simple baseline, otherwise the baseline is kept.

| Study | Question | Approach (baseline → model) | Feeds |
|---|---|---|---|
| M1 Volatility forecast | How far will price move in this session? | DVOL-implied range and the hourly realised-vol profile (HAR-RV) → a PyTorch sequence model with session, weekday, events and cross-asset inputs | Wall-range width, stop distance, "close" threshold |
| M2 Wall-range width | Which width around each wall catches the reversals and still stops out the breaks? | A grid of widths in σ of M1, per session → choose by expectancy | E4 §1 |
| M3 Flow confirmation | Which flow signal turns a wall touch into a good entry? | Rules (aggression growing, absorption at the level, liquidity pulled or created in the DOM, CVD turn) → gradient boosting → PyTorch on second-by-second sequences of trades and book | E4 §3 |
| M4 Trend and liquidity regime | Is money flowing into crypto today, or out? | Cross-asset factors (DXY, VIX, Nasdaq, yields, ETF flows, stablecoins) → a day-trend classifier | Buy vs sell preference, negative-gamma buys |
| M5 Swing definition | Which swing definition makes the best X4 target and trail? | Fractals (n = 2, 3, 5), ZigZag by ATR, a swing at 5-minute pivots → compare | X4, the runner |
| M6 Stops | Where should the initial stop sit, and when should it move? | The playbook rule vs ATR- and structure-based variants | E4 §4 |
| M7 Entry, exit and re-entry sizing | Are 5 equal slices, 15/20/20/20/25 exits and one-slice re-entries at EMA 9, SMA 20 and VWAP the best split? Which pullback levels pay? | Simulated variants → contextual bandit later | E4 §3, §6 |
| M8 Runner trail | Which trail holds trends best: the impulsive-candle open, a swing, or an ATR multiple? | Compare by regime and volatility | Exit step 5 |
| M9 Session behaviour | What changes at the Asia, Europe and US opens (the US pre-open ramp included)? | Event study by session and weekday | M1, blackouts |
| M11 Higher-timeframe levels | Do the 15-minute and 1-hour swing highs and lows and SMA 20 make a 5-minute wall signal more or less likely to work? Does a low-volume pullback to them mean a test and a return to the main trend? | Event study on history and backtests: outcome of 5-minute signals by distance to each level (in ATR), timeframe and the pullback's volume vs its average → a feature set for M10 | Adds to or takes from the 5-minute decision's probability; how much volume and flow a weakened signal needs |
| M10 Confluence | When the playbook rules, the macro picture, money flow (M4) and price flow (M3) agree, how much does the probability of a good trade rise? Is the rise enough to trade against today's restrictions, such as buys in negative gamma? | A count of agreeing signals → a calibrated probability model (logistic, then gradient boosting or PyTorch), checked for calibration out of sample | A daily and per-setup bias. Later, a proposal to relax the negative-gamma rule (the owner approves). |

Tooling: PyTorch, scikit-learn/LightGBM, MLflow (tracking and model registry), and Evidently (open source) for data and prediction drift.

### E6 · The improvement loop: agents that propose, data that decides
<!-- epic: {"id": "E6", "status": "approved", "rank": 6, "rule_areas": [], "ui": false} -->
**Outcome:** every week the system proposes evidence-backed changes to tier 3 (and occasionally tier 2), runs them as challengers, and asks the owner to promote the winners. Zero manual analysis is needed to find them.

**The loop (LangGraph):**
1. **Analyst agent:** reads the week's journal, metrics and drift reports, and asks the RAG corpus why trades failed. It proposes a hypothesis.
2. **Research agent:** turns the hypothesis into a harness run (E2) and reports the evidence.
3. **Risk agent:** checks the proposal against the constitution. It rejects anything touching tier 1.
4. **Challenger:** a passing proposal runs in paper beside the champion for a set period.
5. **The owner** approves the promotion on a pull request. The orchestrator (E7) merges and deploys.

**RAG corpus:**
- the journal (decisions and their snapshots), research reports, ADRs and the PRD;
- the text of macro releases and FOMC statements.

**Retrieval stack:**
- local embeddings (sentence-transformers) in Qdrant or pgvector;
- retrieval evaluated with Ragas;
- answers always cite journal lines.

**Outcome for the owner:** a weekly report with "what worked, what didn't, what we propose, and the evidence".

### E7 · Agentic SDLC: the agents build the system
<!-- epic: {"id": "E7", "status": "approved", "rank": 7, "rule_areas": [], "ui": false} -->
**Outcome:** the stories of every epic are triaged, planned, implemented, reviewed and fixed by agents, with the owner approving policy, by 2027-02-28.
**Scope:**
- The LangGraph orchestrator moves in from `agentic-options-lab`: triage, policy gate, plan, review, escalation, durable state.
- **Coding agent:** ADR 0005.
- **Merge-conflict and CI-doctor agents.**
- **Tools over MCP:** GitHub and our own tools.
- **Free LLMs routed by tier:** Ollama and Gemini, free tiers only (ADR 0004, ADR 0011; Groq removed 2026-12-31).
- **The coding chain** (decided 2027-01-01, `decisions/2027-01-01-google-then-claude.md`): Gemini Flash → Flash-Lite → Claude Code (the premium step, on by default, at most 2 runs a day). Ollama does light work only; the heavy tier is Gemini Flash → Flash-Lite. No other free provider is tried: the aim is to study the AI tooling.
- **Tracing:** Langfuse.
- **Agent evals:** in CI.

**Policy gate:** any change to tier 1 or tier 2 always goes to the owner (ADR 0006).

### E8 · Macro event playbook (payroll scalp)
<!-- epic: {"id": "E8", "status": "parked", "rank": 8, "rule_areas": ["entry", "exits"], "ui": false} -->
**Outcome:** a separate, explicitly enabled playbook for 1–5 minute trades on high-impact releases (NFP, CPI, FOMC). It goes live only if research shows an edge net of the release's spreads and slippage.
**Scope:**
- **Event study per release type:** the move in the first 1–5 minutes, the surprise against the forecast, and the shift in gamma and in the walls around the release.
- **Rules:** direction from the surprise and the gamma shift; tight time stops.
- **Budget:** its own slice of B.

Until it is enabled, C9 keeps the bot out.

### E9 · Monitor
<!-- epic: {"id": "E9", "status": "approved", "rank": 9, "rule_areas": [], "ui": true} -->
**Outcome:** within 10 seconds of opening the page, on a phone or a desktop, the owner sees the account, the market as the playbook reads it and the flow, all live.
Later versions add the open trade (tranches, average, stops, exit levels), every decision with its reason and champion vs challengers.

**Stack (decided 2026-12-17):** React + Tailwind, mobile-first and responsive; charts with TradingView Lightweight Charts (open source).
**Live, not polled:** the FastAPI back end subscribes to Deribit's WebSocket streams (trades, order book) once, computes candles, indicators and walls, and pushes them to the browser over its own WebSocket.
The browser computes nothing the bot uses, so the screen shows exactly what the bot sees.

**v1 layout, simple first (the owner's spec, 2026-12-17):**

| Area | Content |
|---|---|
| Top bar | Account balance, day P&L, week P&L (USD, in B and against the C3–C5 limits), B itself, data freshness; more strategy metrics as they exist |
| Main chart | 5-minute candles · EMA 9 **green** · SMA 20 **yellow** · VWAP **white** · put and call wall ranges as a **gray band** with **dotted lines** at the range's top and bottom and a **yellow dotted line** at the real wall · swing highs and lows in **purple** |
| Panes under the main chart | Volume · RSI 14 · Delta volume (aggression balance: buy minus sell aggressor volume) |
| Right side (below the chart on a phone) | Times & Trades and the DOM, live |
| Bottom, small | The same candles and indicators on 15 minutes and 1 hour |

**Prototype:** published by the UX agent on the epic issue; the build follows it without waiting for an approval (`docs/process.md`).

**Manual trading** (decided 2026-12-24, `decisions/2026-12-24-manual-trading-from-the-monitor.md`; testnet, C13): on the 5-minute and 30-second charts, Shift + click opens a long of one slice and Alt + click a short, at the clicked price. Above the last price a long is a buy-stop ("the move"), and below it a buy limit ("a region"); a short mirrors it. Buttons: Buy and Sell (arm the next click), Buy at market, Sell at market, Flatten (the whole manual trade at market, every order cancelled). Every entry is an OCO bracket: a stop 50 points against, and a target from the bot's exit rules (§5–§6; 50 points in favour only when there is no such level). Both are drawn as lines the owner drags, and releasing the click confirms the move; a dragged target stays where the owner put it. An X on a pending entry cancels it with its bracket. When the trade ends, every order of it is cancelled. Panels show the open orders and the position. Every manual action is journaled with the market as the bot reads it, so the PM can compare the owner's trades with the rules.

**Taking over a bot trade** (decided 2026-12-28, `decisions/2026-12-28-take-over-a-bot-trade.md`; testnet, C13; v3.45): while Auto is off, the open bot trade shows **Take over**. The confirmation says what changes, and the takeover is journaled with the market as the bot reads it.
- **The bot stops managing it:** no stop moves, no exits placed or moved, no new slice or re-entry for that trade.
- **Its resting orders become the owner's:** the owner drags its stop and targets, cancels a target, or closes the trade with Flatten, exactly as with a manual trade (§ above). The stop can be moved, never removed: every open position keeps a stop on the exchange (C7).
- **Turning Auto back on does not hand the trade back.** It stays the owner's until it closes; the bot takes no new entry while it is open, as for a manual trade.
- **The book:** the trade stays in the **bot's book**, marked **taken over at HH:MM** (the time, the price and the orders at the takeover are kept). Its P&L counts in the bot's book, C3–C5 included. The studies, the analyst and the shadows can split "finished by the bot" from "taken over", and must say which they use.
- **Every takeover is a lesson for the models** (the owner: "this change has a meaning, something was wrong or could be better"):
  - **The reason:** the takeover asks for a short reason (a pick list, for example "stop too far", "target too far", "flow turned against", "news", "other", plus free text); each later change to the trade (a stop or target moved, a target cancelled, Flatten) asks for an optional one too. All are journaled with the market as the bot reads it.
  - **The bot's path, in shadow:** from the takeover on, a shadow keeps managing the trade exactly as the bot would have (stops, exits, slices, re-entries), placing no order. When both end, the journal holds both outcomes: the owner's and the bot's.
  - **The study:** the nightly analyst (E5) compares the two for each takeover (P&L in B, the risk carried, the time) and, over takeovers sharing a reason and a setup, proposes a hypothesis to test (for example "the first target is too far on continuation pullbacks"). It becomes a rule only through a study and the owner's decision, like any other.
- Without a takeover nothing changes: pausing Auto still lets the bot finish its open trade with its own stops and exits.

## 10. Design

- **Every number has its reason**, including every "do nothing".
- **Honesty:** losses are as visible as gains. Backtest, paper and live are labelled and never mixed.
- **UTC everywhere**, with local time beside it.

## 11. Risks, compliance and open questions

**Risks**

| Risk | Mitigation |
|---|---|
| **The loss limits are large for 1,000 USD.** With B = 20 % of the balance, the daily limit is −20 % and the weekly limit −60 % of the account. At 50 % (high DVOL), one bad day is half the account. | The owner's decision: start with these values and calibrate after the first tests. The bot reports the limits in % of the balance next to B. After the first paper weeks, the improvement loop (E6) proposes values from the measured drawdowns. |
| The **+2 B daily / +3 B weekly targets** are 40 % and 60 % of the account at B = 20 %. That is far above what research usually finds. | They are goals, not expectations. Research (§6) sets realistic targets before live trading. No figure is promised anywhere. |
| No edge survives costs (§3) | The research gate; stopping is an acceptable, documented result |
| **Fees against small 30-second stops**, up to 5 tranches each paying fees | Research reports the fee share. Prefer maker orders where the playbook allows. |
| Buy-stops above the market fill on spikes, at worse prices | Slippage measured per tranche; stop-limit orders with a cap |
| Overfitting through many models and parameters | Walk-forward, held-out data, a variant log, baselines that must be beaten, champion/challenger |
| Walls move intraday; a backtest could look ahead | Walls rebuilt per minute from recorded open interest |
| Free intraday cross-asset data is scarce (VIX, DXY, Nasdaq at minute grain) | Daily data from FRED first; an intraday source is verified in E1. M4 works with what is legally free. |

**Compliance:** trading one's own capital is a personal matter. **Needs legal review** before running the bot for others, sharing signals or publishing performance, and for the tax reporting of crypto-derivative results in Brazil. Data sources are used only within their terms. Investing.com is not scraped.

**Open questions**

| # | Question | Recommendation |
|---|---|---|
| Q1 | ✅ B as a % of the balance; −1 B daily, −3 B weekly; calibrate after the first tests | Decided |
| Q2 | ✅ At +2 B no new trades; the open trade's steps 1–4 as usual, the runner to its end | Decided |
| Q3 | ✅ No buys at the put range in negative gamma for now; confluence (M10) may change it later | Decided |
| Q4 | ✅ Initial stop at the lower of the lowest 30-second candle and the range bottom (mirrored for sells) | Decided |
| Q5 | ✅ The payroll scalp (E8) stays parked until its event study is done | Decided |
| Q6 | ✅ A re-entered slice's stop: one tick beyond the high (short) or low (long) of the 30-second candle whose close set the entry, plus a time stop at the third 30-second close (2026-12-24; replaced the 5-minute touch candle) | Decided |
| Q7 | ✅ No re-entries after the daily target (+1 % of B since 2026-12-19) | Decided |
| Q8 | ✅ Flow data at most 1.5 s old (1 s until 2026-12-28); candles 45 s, walls 2 min | Decided |
| Q9 | ✅ After the target, a trade being built finishes its 5 slices | Decided |
| Q10 | ✅ A trade of fewer than 5 slices still exits in the 5 steps (15/20/20/20/25 % of the position), runner included | Decided |

**Decided on 2026-12-17:** the details are in `docs/product/decisions/`:
- wall ranges sized by volatility per session;
- the day budget, with 5 × B ÷ 5 entries counting as one trade;
- no limit on the trade count;
- the entry mechanics and break-even stops;
- the exit sizes 15/20/20/20/25;
- close levels merging;
- decisions only on 5-minute closes;
- the orchestrator moving into this repo.

## 12. Decision log

One file per decision in `docs/product/decisions/`.
