# Design handoff: monitor v1 (prototype https://claude.ai/artifact/PkieM9wbXfvmELqhcYJV2q, issue #26)

Status: waiting for the owner's approval of the prototype. Stack and messages: ADR 0008.

**Task and goal.** The owner opens one page, on a phone or a desktop, and within 5 seconds knows where the money stands today and this week against the limits, and sees the market the way the playbook reads it: the 5-minute chart with its wall ranges, and the flow beside it.
Measured by: the owner can answer "how close am I to the day's loss limit?" and "is the bot allowed to enter now?" from the first screen, without scrolling, on a desktop.

## Layout

| Width | Behaviour |
|---|---|
| ≥ 1200 px | Top bar in one row. Chart column (flexible) with the right rail (340–460 px): aggression, Times & Trades, DOM. 15 m and 1 h side by side under the chart. |
| 768–1199 px | Top bar wraps to two rows. The right rail drops under the charts, full width. |
| < 768 px (phone) | One column: top bar (day and week P&L, balance, B, data age), the 5-minute chart and its three panes, aggression, then one switch for Tape · Book · 15 m and 1 h. |

## Design tokens

| Token | Value | Use |
|---|---|---|
| `bg` | `#0B0E14` | page |
| `surface` | `#121722` | cards |
| `chart` | `#0E121B` | chart background |
| `line` | `#1C2230` | borders, table rules |
| `text` | `#E6E8EB` | text |
| `muted` | `#9AA4B2` | labels (7.4:1 on `surface`) |
| `up` / `down` | `#26A69A` / `#EF5350` | candles, aggression bars |
| `up-text` / `down-text` | `#4CC9B0` / `#FF7A76` | numbers and labels in green or red (≥ 4.5:1 on `surface`) |
| `ema9` | `#3FB950` | EMA 9 |
| `sma20` | `#E3B341` | SMA 20 |
| `vwap` | `#F0F3F6` | VWAP |
| `swing` | `#B48CFF` | swing triangles |
| `wall-band` | `#8B95A3` at 14 % | wall range fill; its edges dotted `2 4` at 100 % |
| `wall` | `#F2C94C` | the wall itself, dotted `2 3` |
| `warn` | `#FF9F43` | 75 % of a limit |
| `info` | `#7AB8FF` | RSI line, notices, focus ring |

Type: Inter (tabular figures for every number), 12–14 px body, 20 px for the P&L figures. Radius 10 px for cards, 6 px for charts.

## Components

`TopBar` (`Balance`, `PnlMeter` for day and week, `FreshnessChips`), `StreamBanner`, `PriceChart` (Lightweight Charts: candles, three line series, swing markers, `WallBand` primitive, price axis tag), `IndicatorPane` (histogram or line, with guides), `HigherTimeframeChart`, `AggressionBar`, `TapeTable`, `BookTable`, `PhoneSwitch` (tabs).

## States

| State | What the page does |
|---|---|
| Loading | Chart area shows "Loading the last 6 hours of 5-minute candles…"; the top bar shows the money as soon as `account` arrives. |
| Live | Green dot, "Live · Deribit stream via our server". |
| Stream lost | Everything below the top bar at 45 % opacity; amber banner: "Stream lost 38 s ago. Showing the data from 14:36:52 UTC, greyed. Reconnecting (attempt 3, next in 4 s). The bot takes no entries on stale data (C10)."; the data-age chips turn amber, or red past their limit. |
| No walls yet | No bands; banner: "No walls yet. The first walls are computed at the next full minute from today's 0DTE chain. Until then the bot does not trade (no wall range)." |
| Market closed | Blue banner: "BTC-PERPETUAL is not trading. Deribit maintenance from 08:00 to 08:30 UTC. The chart shows the last prices; the stream resumes by itself." |
| Bad day | Day P&L in `warn` with "⚠ 75 % of the daily loss limit" from 75 %; at the limit, `down-text` and "Daily loss limit reached: flat until 00:00 UTC". Losses are never smaller or fainter than gains. |

## Accessibility

Colour is never the only signal: sides carry ▲/▼ and "Buy"/"Sell", data-age chips carry ✓ / ! / ×, the P&L meter has a text state and an `aria-label`.
Tables are real `<table>`s with `scope="col"`; the phone switch is a `tablist` of 44 px buttons; focus ring `info` 2 px; the live dot's pulse stops under `prefers-reduced-motion`.

## Acceptance criteria

```gherkin
Scenario: the day against its limits
  Given B = 200 USD and a day P&L of −150 USD
  Then the top bar shows "−150.00 USD", "−0.75 B" and "⚠ 75 % of the daily loss limit"

Scenario: stale data looks stale
  Given the flow is 38 s old
  Then the charts and the tape are greyed, the banner says how old and that the bot takes no entries,
  And the Flow chip is red with "×"

Scenario: phone layout
  Given a 390 px wide screen
  Then the 5-minute chart is under the top bar and Times & Trades, the DOM and the 15 m and 1 h charts are behind one switch
```

## Open questions for the owner

1. SMA 20 (yellow, solid) and the wall line (yellow, dotted) share a hue, as decided. Keep it, or make the wall line orange so the two never look alike where they cross?
2. The 15-minute and 1-hour charts show candles, SMA 20, EMA 9, swings and volume, but not the RSI and delta panes, to stay small. Enough?
3. Should the top bar also show the open trade (slices filled of 5, stops at break-even yes/no)? It is not in v1's decision; it would be the next most useful line.

Out of scope: building the page (#27–#30), trades and decisions on the chart (E9 later).
