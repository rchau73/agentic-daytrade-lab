# Agentic Day-Trade Lab — Product Requirements
Version 2 (draft) · 2026-12-17 · owner: PM · status: approved on merge

## 1. Summary

- **Who:** one trader, the product owner, trading their own capital (starting balance 1,000 USD). No other users, no clients.
- **Problem:** the owner wants to day trade crypto 24/7 on rules instead of feelings:
  - trade the range between the options market's **put and call walls**, in the direction of the flow;
  - step aside around macro releases;
  - finish every day flat.
- **Solution:** a bot that makes three decisions: **ENTER**, **EXIT** and **DO NOTHING**.
  - Strategy decisions use 5-minute candles; entries are timed on 30-second candles, always with a flow confirmation.
  - Positions are closed in five steps, the last one riding a trend beyond the last wall.
  - Hard risk rules can never be broken. Signal rules are measured against history before they trade.
- **Why now:** optionsBot already computes dealer gamma (GEX), walls and the gamma flip from Deribit open interest. It also has a margin policy, a perpetual-futures engine, a market recorder, a decision journal and a kill switch.
- **Decision this version asks for:** approve the strategy as written in §9 E4, the hard rules in §9 E3, and epics E1–E4 as the MVP. Answer the open questions in §11.

## 2. Vision and strategy

**Vision.** A day-trading system that trades only when the evidence says so, and that explains every decision, including every "do nothing", with the numbers behind it.

**Principles**
1. **Do nothing is the default.** An entry needs every condition to pass, including the flow confirmation.
2. **No guessing, no hoping.** Every rule that decides a trade is a hypothesis until history shows positive expectancy **after fees and slippage**, out of sample (§9 E2).
3. **Hard rules never break; they improve only through a gate.** A hard rule can be tightened at any time. It can be loosened only with evidence and the owner's written approval.
4. **Flat at the end of the day:** 00:00 UTC (decision 2026-12-17).
5. **Judged by the week, not by the win rate.** The strategy expects more stops than wins and needs the winners to pay for them. It is measured on payoff and expectancy (§7). A losing day is acceptable.

**What we will not do**
- Hold positions overnight, or invest for the long term.
- Trade for other people, sell signals or publish performance as anything but labelled personal research (§11).
- Let a model, a hunch or the bot itself change a hard rule on the live system.
- Average down, or raise size after losses.

## 3. Customer

| | |
|---|---|
| Persona | Experienced crypto options trader (optionsBot) who reads gamma walls and flow, and wants that reading automated intraday |
| Job to be done | "When price is inside today's walls, help me join the side the flow is on, with a small stop, and keep me out when the odds aren't there." |
| Today | Discretionary reading of walls, candles and flow; optionsBot for theta income |
| Pain | Discretionary trading is hard to repeat and to measure. **The base rate is brutal:** in Brazil's mini-index futures, 97 % of individuals who day traded for more than 300 days lost money (Chague, De-Losso & Giovannetti, 2019). In Taiwan, fewer than 1 % of day traders were predictably profitable net of fees (Barber, Lee, Liu & Odean, 2014). |

The product's first duty is to find out cheaply whether the edge exists.

## 4. Alternatives

| Alternative | Why not enough |
|---|---|
| TradingView strategies and alerts | Candles only; no options walls or flow; execution is outside |
| Freqtrade, NautilusTrader, vectorbt | Engines, not strategies. They are candidates to build on (§11 Q5). |
| Signal groups, copy trading | Hope, not evidence |

## 5. Value proposition

For a trader who already reads gamma walls, the bot trades the wall-to-wall range only when the flow confirms. It uses small stops, scales out in five steps, and leaves a runner for the days the market breaks out. It never breaks its risk rules, and every trade, and every trade not taken, is explained.

## 6. Validation ladder

| Step | What runs | Gate to the next step |
|---|---|---|
| 0. Research | Backtest on ≥ 1 year of 30-second data built from trades, plus the 0DTE walls rebuilt from recorded open interest. Fees and slippage included, walk-forward, last 3 months held out. | The full strategy (§9 E4) has positive expectancy out of sample, net of costs |
| 1. Paper (Deribit testnet, mainnet data) | Live decisions, simulated money | 8 weeks: net positive overall, ≥ 5 of 8 weeks positive, zero hard-rule breaches |
| 2. Live, 1,000 USD | Real capital | 8 weeks within the paper band; slippage within the backtest assumption |
| 3. Scale | Balance or size raised | The owner's call, one step a month at most |

**Kill criterion:** if research shows no edge, or paper fails its gate twice, the product stops. The measured result is published as the portfolio piece.

**Data caveat:** 0DTE walls change through the day with open interest. Historical walls exist only where open interest was recorded (optionsBot has recorded BTC/ETH books since 2026; §9 E1). The usable backtest window is therefore whatever the recorder holds. Before relying on it, measure how far back the recorder goes; that is a story in E1.

## 7. Metrics

All figures are net of fees and slippage, in R (multiples of the risk at entry), coin and USD.

| Metric | Definition | Target (to set after step 0) |
|---|---|---|
| **North star: weekly net expectancy** | Σ net P&L ÷ Σ initial risk, per ISO week | > 0 every rolling 4 weeks |
| Payoff ratio | Mean winning trade ÷ mean losing trade (whole position, all five exits) | Above break-even for the measured win rate: payoff > (1 − p) ÷ p |
| Expectancy per trade | p × mean win − (1 − p) × mean loss, in R, with its 95 % confidence interval | Lower bound > 0 after ≥ 100 trades |
| Profit factor | Gross wins ÷ gross losses | ≥ 1.3 |
| Profitable weeks | Share of weeks with net P&L > 0 | ≥ 60 % |
| Max drawdown | Peak-to-trough equity | ≤ 3 × the daily loss limit |
| Fee share | Fees ÷ gross P&L | Reported per setup; a setup whose fees exceed a third of its gross edge is reviewed |
| Runner contribution | P&L of the 5th exit ÷ total P&L | Reported: it shows whether the "surprise" exit pays for the stops |
| **Guardrail:** hard-rule breaches | Any trade or position against E3 | **0** |
| **Guardrail:** positions across 00:00 UTC | Count | **0** |

The win rate is reported for context, never as a goal (decision 2026-12-17).

## 8. Roadmap

| Now (MVP: research → paper) | Next (live, 1,000 USD) | Later |
|---|---|---|
| E1 data · E2 research harness · E3 hard rules · E4 the strategy on testnet | E5 monitor · go-live checklist | E6 ML study of the exits and the runner (PyTorch) · more assets |

The agentic orchestrator (LangGraph, prototyped in `agentic-options-lab`) builds the stories; whether it moves to this repository is open question Q10.

## 9. Epics

### E1 · Market memory at 30 seconds, walls included
<!-- epic: {"id": "E1", "status": "approved", "rank": 1, "rule_areas": ["marketdata", "gex"], "ui": false} -->
**Outcome:** every input the strategy needs, live and historical, for every tradable Deribit asset (Q1), reproducible for backtests, by 2027-01-31.
**Scope:**
- **Candles:**
  - 30-second candles are built from the trades feed, since Deribit's chart API has no 30-second resolution.
  - 5-minute candles come from Deribit's chart data.
- **Indicators on 5 minutes:** EMA 9, SMA 20, RSI 14 (period to confirm, Q9), session VWAP anchored at 00:00 UTC, and swing highs and lows.
- **0DTE walls:**
  - From the options expiring today, compute the gamma per strike from mainnet open interest (optionsBot's `gex.Build`).
  - The **put wall** is the put strike with the most gamma below spot; the **call wall** is the call strike with the most gamma above it. Further walls are the next levels.
  - Also record the gamma flip and the regime (positive or negative).
  - Recomputed every minute, because the walls move during the day.
- **Wall zone:** the band around each wall where entries are considered. Its width is a setting, with a default of 0.1 (its unit is open question Q2).
- **Flow:**
  - aggressor-side volume and its running sum (CVD, cumulative volume delta);
  - large prints;
  - open interest change;
  - funding and basis;
  - order-book imbalance.
  These make up the confirmation in E4.
- **Volume:** a per-candle volume baseline (median of the last N candles) for "volume confirms" and "small candle" (E4).
- **Macro calendar:** high-impact US events (FOMC, Fed chair, CPI, PCE, GDP, NFP, PMI), with time, impact, forecast and actual (source: Q4).
- **Asset list:** the Deribit assets that have options expiring today, checked daily. An asset without a 0DTE chain has no walls, so it is not tradable by this strategy.
- **Recording and coverage:** everything the live bot sees is recorded. One story measures how much wall history the optionsBot recorder already holds.

**Stories (seed):** 30-second candles from trades · 0DTE walls per minute, ported from optionsBot · indicator set on 5 minutes · flow features · macro calendar ingest · recorder coverage report.

### E2 · Research harness: prove it before it trades
<!-- epic: {"id": "E2", "status": "approved", "rank": 2, "rule_areas": [], "ui": false} -->
**Outcome:** a backtest that runs the *same* decision functions as the live bot on recorded data, and a verdict on the strategy and each of its parts, by 2027-02-28.
**Method:**
- **Costs:** Deribit fees (maker and taker) and a slippage model.
- **Walk-forward:** rules are fitted on one window and tested on the next; the last 3 months are held out.
- **Multiple testing:** every variant tried is logged, and the significance bar is adjusted for it.
- **Sample size:** at least 100 trades for a verdict.

**Questions the research answers:**

| # | Question | Why it matters |
|---|---|---|
| H1 | In positive gamma, does price travel from wall to wall more often than chance, and how far inside the zone do reversals start? | The core assumption of the strategy |
| H2 | In negative gamma, how often does price break through the put wall to the next level, compared with the call wall? | Sizes the "conservative on buys" rule |
| H3 | Which flow confirmation (CVD turn, OI change, book imbalance, or a combination) improves entries at a wall, net of costs? | Defines "flow confirms" in E4 |
| H4 | Does the five-step exit beat simpler exits? Compare it with one target plus a runner, and with a runner only. | Scaling out early cuts the winners that must pay the stops (§11 risk) |
| H5 | Which trailing rule for the runner holds trends best: the open of the last impulsive candle, a swing, or an ATR multiple? | The 5th exit; later the ML study (E6) |
| H6 | Volatility around macro releases and session opens (Asia, Europe, US pre-open) | Blackout windows and stop sizes |
| H7 | Do small 30-second stops survive fees? What is the fee share at each stop size? | With a taker fee on both sides, a tight stop can lose much of its edge to fees (§11 risk) |

### E3 · The constitution: hard rules that never break
<!-- epic: {"id": "E3", "status": "approved", "rank": 3, "rule_areas": ["margin", "sizing", "orders", "killswitch"], "ui": false} -->
**Outcome:** a trade that violates a hard rule cannot be sent. Tests prove it, and a weekly journal audit shows 0 breaches.

| # | Rule | Value |
|---|---|---|
| R1 | **Margin policy from optionsBot:** total margin within the limit of the DVOL band; 20 % of the margin balance normally, up to 50 % when DVOL is high. Bands are confirmed on daily closes. A breach reduces positions at once. | 20 % / 50 % (decision 2026-12-17; IM or MM: Q3) |
| R2 | Risk per trade (entry to stop, fees included) | Q3: proposed ≤ 1 % of the balance |
| R3 | Daily loss limit: reached → flat, no entries until 00:00 UTC | Q3: proposed 3 % |
| R4 | Weekly loss limit: reached → no entries until Monday 00:00 UTC | Q3: proposed 6 % |
| R5 | Every position has a stop **on the exchange** from the moment it opens | always |
| R6 | Flat before 00:00 UTC; no entries after 23:30 UTC | decision 2026-12-17 |
| R7 | **Close every position before a high-impact release**; no entries from T−15 min to T+5 min | decision 2026-12-17 |
| R8 | Max trades per day; max one position per asset | Q3: proposed 8 |
| R9 | No averaging down, no size increase after a loss | always |
| R10 | No entry on stale data (walls, candles or flow older than their limit) or a degraded connection | always |
| R11 | Kill switch: cancel, flatten, stay idle (optionsBot) | always |

**How a hard rule changes:** a pull request carrying the evidence (backtest and paper), the old and new value, and the owner's approval. Tightening can ship at once. Loosening needs the evidence and waits a full paper week. The bot never changes a value.

### E4 · The strategy: walls, flow, five exits
<!-- epic: {"id": "E4", "status": "approved", "rank": 4, "rule_areas": ["entry", "exits", "orders", "reconcile", "gateway"], "ui": false} -->
**Outcome:** the bot runs this strategy on Deribit testnet every 30 seconds, 24/7, and journals every decision with its reason, by 2027-03-31.

**Where it trades**
- Only between today's put wall and call wall (E1). Outside that range it does nothing.

**Direction (decided on 5 minutes)**
- **Positive gamma:** price tends to travel from wall to wall.
  - Near the put wall, with the market turning up → look for a **buy**.
  - Near the call wall, with the market turning down → look for a **sell**.
- **Negative gamma:** price tends to break through the put wall to the next level.
  - Be **more conservative on buys** at the put wall (Q5 sets how much: stricter confirmation, smaller size, or no buys).
  - Sells keep the normal rules.

**Entry (timed on 30 seconds)**
- Every one of these must hold:
  1. the 5-minute direction above;
  2. price inside the wall zone;
  3. a 30-second entry signal (Q6);
  4. **a market-flow confirmation** in the trade's direction (E1 flow, as defined by research H3). A buy signal at the put wall without buying flow is **not** an entry.
- **Stop:** small, placed on the 30-second structure (Q7), and sent to the exchange with the entry.
- **Size:** the risk per trade (R2) ÷ the stop distance, capped by the margin policy (R1).

**Exit levels (on 5 minutes)**

My reading of the owner's rules is that these are the targets the price meets as it moves in the trade's favour. Q9 confirms or corrects it.

| Level | Long trade (exit = sell) | Short trade (exit = buy) |
|---|---|---|
| X1 | EMA 9, when RSI ≤ 35 | EMA 9, when RSI ≥ 65 |
| X2 | SMA 20, when 40 ≤ RSI ≤ 60 | SMA 20, when 40 ≤ RSI ≤ 60 |
| X3 | VWAP | VWAP |
| X4 | The previous swing high | The previous swing low |
| X5 | The next wall (call wall). **Exception:** inside the range, a sell signal on 30 seconds triggers this exit early. | The next wall (put wall), mirrored |

**Five exit steps**

| Step | When | Size |
|---|---|---|
| 1 | The first exit level reached, whichever it is: cuts the risk | Q8 (small) |
| 2 | X2 or X3 | Q8 |
| 3 | X4 | Q8 |
| 4 | X5 | Q8 |
| 5 | **The surprise:** the market is strong in our favour and has passed the last wall target. Keep it, target the next wall, and trail the stop at the **open of the last impulsive candle** (its volume must confirm). The stop never trails to a small candle. | The rest |

**Exit always:** stop hit · 00:00 UTC · a high-impact release approaching (R7) · the kill switch.
**Journal:** every decision, every "do nothing" (summarised per 5-minute candle) and every order, with its market snapshot (the optionsBot journal rule).
**One code path:** the same pure decision functions run in the backtest and live, with `now` passed in.

### E5 · See every decision (monitor)
<!-- epic: {"id": "E5", "status": "parked", "rank": 5, "rule_areas": [], "ui": true} -->
**Outcome:** within 10 seconds of opening the page, the owner sees:
- today's walls, the range and the gamma regime;
- the open position and its five exit levels;
- each decision with its reason;
- P&L in R, coin and USD, with losses as visible as gains;
- the weekly §7 metrics.

FastAPI back end. **Prototype:** needed.

### E6 · ML study of exits and the runner (PyTorch)
<!-- epic: {"id": "E6", "status": "parked", "rank": 6, "rule_areas": ["exits"], "ui": false} -->
**Outcome:** a model that studies, and keeps re-studying monthly, which exit sizes and which runner trailing rule fit each market state (regime, volatility, distance to the next wall). The owner asked for this study.
**Guardrails:**
- The model proposes and the research harness (E2) verifies.
- A proposal reaches live trading only as a reviewed rule change.
- It never overrides E3.

## 10. Design

- **Every number has its reason:** each action and each "do nothing" names the rule and the values that decided it.
- **Honesty:** losses are shown first-class. Backtest, paper and live figures are labelled and never mixed.
- **UTC everywhere,** with local time beside it.

## 11. Risks, compliance and open questions

**Risks**

| Risk | Mitigation |
|---|---|
| No edge survives costs (§3) | The research gate (§6); stopping is an acceptable, documented result |
| **Fees against small stops:** with a taker fee on entry and on the stop, a tight 30-second stop can lose a large share of each trade's risk to fees | Research H7. Prefer limit (maker) entries. Every backtest shows fees per trade. |
| **Scaling out vs paying for stops:** a low win rate needs large winners, but steps 1–4 take profit early, so the runner carries the whole edge | Research H4 compares the ladder with simpler exits before it trades |
| **More margin when DVOL is high** suits selling options (optionsBot) but is the opposite of usual practice for directional trades: high volatility means larger moves against a small stop | The R2 risk-per-trade cap applies whatever the margin band. Research H6 tests whether the 50 % band helps or hurts. |
| Walls move intraday, and a backtest on today's final walls would look ahead | Walls are rebuilt per minute from recorded open interest, never from end-of-day data |
| Thin 0DTE chains on smaller assets give unstable walls | E1 asset check: a minimum open interest on the day's chain before an asset is tradable |
| Testnet books are thin | Mainnet data for signals; testnet only for orders (the optionsBot pattern) |

**Compliance:** trading one's own capital is a personal matter. **Needs legal review** before running the bot for others, sharing signals or publishing performance, and for the tax reporting of crypto-derivative results in Brazil.

**Open questions for the owner**

| # | Question | Recommendation |
|---|---|---|
| Q1 | ✅ Any Deribit asset; the day ends at 00:00 UTC | Decided. An asset needs options expiring that day (walls). |
| Q2 | "A range of 0.1 gamma up and down" around each wall: 0.1 of what? | The zone = the strikes around the wall whose gamma is ≥ 10 % of the wall's gamma? Or a price band? An example would settle it. |
| Q3 | R1 is "20 % of MM": the margin *usage* limit (IM, as optionsBot's bands) or the maintenance-margin cut? And the values for R2–R4, R8 | IM limit 20 %/50 % as optionsBot; MM cut at optionsBot's `max_mm_pct`; risk per trade 1 %, daily loss 3 %, weekly 6 %, 8 trades |
| Q4 | ✅ Close before releases (decided). Which calendar source? | See §11 note A |
| Q5 | Negative gamma, "conservative on buys": stricter confirmation, half size, or no buys at all? | Start with "no buys at the put wall in negative gamma" until research H2 says otherwise |
| Q6 | The 30-second entry signal: a candle pattern, a break of the last 30-second high/low, a reclaim of VWAP? | A break of the previous 30-second candle's high (buy) or low (sell), with the flow confirmation |
| Q7 | Where does the initial stop go, and does it move to break-even after step 1? | Beyond the wall zone or the 30-second swing, whichever is further. Break-even after step 2, not step 1, so a small pullback doesn't stop out a good trade. |
| Q8 | The size of each of the five steps | 15 % · 20 % · 20 % · 20 % · 25 % runner, to be studied in E6 |
| Q9 | The exit levels X1–X5: are they targets in our favour, as §9 E4 reads them? Which RSI period? | Confirm with one long example |
| Q10 | Move the LangGraph orchestrator into this repository? | Yes: "agentic" in the name is true only if the agents build this repo |

**Note A — macro calendar sources (Q4)**

| Source | Cost | Has the forecast? | Fit for a bot |
|---|---|---|---|
| Investing.com | Free website | Yes | **No.** No documented free API; scraping its private endpoint is likely against its terms (to check) and breaks often. Fine for reading by hand. |
| Official calendars: BLS (CPI, NFP), BEA (GDP, PCE), the Fed (FOMC, speeches) | Free | No | **Yes**, for exact times. They are the primary source, and stable. |
| FRED / ALFRED (St. Louis Fed API) | Free key | No | **Yes**, for history and scheduled release dates |
| Forex Factory weekly calendar export (JSON) | Free | Yes, with impact levels | Good for forecasts; unofficial, so it is checked against the official times |
| TradingView economic calendar | Free to view | Yes | Connected to this workspace for research; no official API for the bot |
| Trading Economics, Finnhub, FMP | Free tiers are limited; mostly paid | Yes | Later, if forecasts matter more than expected |

Recommendation: official calendars plus FRED for the time of every release (they decide R7), and Forex Factory for forecast and impact. R7 needs only the time; the forecast matters only for research.

**Note B — engines (Q5)**

| Option | What it is | Fit |
|---|---|---|
| **NautilusTrader** | Open-source, event-driven trading engine: Rust core, Python strategies; the same code backtests and trades live; tick and order-book data, custom bars such as 30 s. **Has a Deribit adapter** (options, futures, perpetuals, testnet). | Strong fit: 30-second bars, Deribit, backtest = live. Steeper learning curve, smaller community. A recognised name in quant hiring. |
| **Freqtrade** | Popular open-source Python crypto bot: candle-based strategies, backtesting, hyperopt, FreqAI (ML, PyTorch), Telegram and web UI | Weak fit: candle-close logic, futures on a few exchanges, and **Deribit support not confirmed**. It has no options data, so the walls would come from outside. |
| **vectorbt** | Fast vectorised backtesting in pandas/NumPy | Research only (E2 sweeps); no live trading |
| Our own engine | The optionsBot patterns in Python | Full control; the most work and the most risk of backtest bugs |

Recommendation: **NautilusTrader** for the backtest and live engine, with the walls and flow computed in our own Python modules and fed to it as custom data. vectorbt for quick research sweeps. Decide in an ADR after a one-week spike: 30-second bars, a Deribit testnet order and a custom wall data type.


## 12. Decision log

One file per decision in `docs/product/decisions/`.
