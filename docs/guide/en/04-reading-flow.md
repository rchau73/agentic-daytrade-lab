---
id: reading-flow
title: Reading flow on the T&T and the DOM
covers:
  - frontend/src/components/Tape.tsx
  - frontend/src/lib/cockpitTape.ts
  - frontend/src/lib/tapeFit.ts
  - frontend/src/components/FlowCard.tsx
  - frontend/src/lib/flowCard.ts
  - frontend/src/lib/flowState.ts
  - frontend/src/components/BookColumn.tsx
  - frontend/src/lib/profileSpan.ts
  - frontend/src/lib/ladderScroll.ts
  - frontend/src/lib/averages.ts
  - frontend/src/lib/levelMemory.ts
  - frontend/src/lib/domProfile.ts
  - frontend/src/lib/netLiquidity.ts
  - frontend/src/lib/domColumns.ts
checked: 2026-12-28
---

# 04 · Reading flow on the T&T and the DOM {#reading-flow}

The bot enters only with the flow on its side. You should too.

## Two tapes {#tapes}

Each row is one aggressive order: the fills of one millisecond and one side make one row.
▲ on green means a buyer paid the ask. ▼ on red means a seller hit the bid. Read the colours first.
Your tape choices are remembered on this device only.
In the Cockpit each tape fills its panel: drag the panel taller for more rows, wider for wider columns. Each column is at least as wide as its text in the font your browser uses. On a narrow tape the text gets a little smaller (down to 10 px); narrower still, the time loses its tenths, then its seconds, before the price or the size is cut (the row's tooltip has the exact time).

### T&T · big players {#big-players}

Orders of at least your minimum: 0.5, 1, 2, 5, 10 or 20 BTC, chosen in the header. On a very quiet day, 0.5 BTC shows the biggest orders there are.
The size's colour: orange ≥ 10, purple ≥ 20, blue ≥ 50, yellow ≥ 100 BTC. Under 10 BTC it is white.
Block trades show on this tape only, and they count in no aggression figure.

### T&T · flow {#flow-tape}

The noise out: orders in your band, by default from 0.1 to under 1 BTC.
Both bounds are yours. A quiet Asia session suits 0.1–1; US hours may need 0.5–5.

### The pulse {#pulse}

Under the flow tape: 60 cells, one a second. Each is green or red by that second's net aggression in the band.

## The Flow card {#flow-card}

The card shows the flow state, the aggression, the bot's gate and the big players' net.

### Aggression {#aggression}

"Buy 1.52× sell": which side leads the decayed aggression, and by how much.

### The gate {#gate}

"Gate 1.2× met · buy" is the bot's entry gate: one side's decayed aggression is at least 1.2 × the other's.
"Gate 1.2× not met" means no entry, and a working entry is cancelled.
The card reads the gate's ratio from the bot. It does not check a net minimum (the bot's is 0 today).

### Big players' net {#big-net}

"Big players ≥ 1 BTC · 5 min: net +5.50 BTC": the big players' net over the last 5 minutes.

### The flow state {#flow-state}

Long or Short: For · Neutral · Turning · Against.
It runs in shadow: it is journaled, but no order reads it. Your flow labels are what it will be judged against.

## The DOM {#dom}

The columns: VP · Δ | Bid | Price | Ask | memory mark | +/− 5m (Right 1, Right 2).
◀ marks the last price. Levels of 25 BTC or more are bold.
Behind each Bid and Ask number, a depth bar: green from the right for bids, red from the left for asks, against the largest size on screen. The big resting orders stand out at a glance; the number stays on top.
"Group by" sets the row size in USD.

### Scrolling the ladder {#dom-scroll}

To look at other levels, scroll the ladder: the mouse wheel or the trackpad, a drag on the ladder (a touch drag on the phone), or ↑ ↓ and Page Up / Page Down once you click the ladder.
- The sizes, the VP column, the delta, the flags and the marks follow their rows. A level with no data stays empty.
- Right 1 and Right 2 keep their 10 rows on each side of the price, even with the price off the screen.
- While scrolled, the chip "↕ scrolled · back in 3s" counts down. Each new movement starts the count again.
- With Auto-center on, the ladder comes back to the price after the "Back after" delay (3 s by default, 1 to 10 s, saved on this device). With Auto-center off it stays until you press ⟳ Center.
- ⟳ Center always brings it back at once.

### VP · Δ (Swing or Day) {#dom-profile}

The left column answers: where did the volume trade, and who won each price?
Pick the span with "VP · Δ Swing | Day" above the ladder. Each DOM keeps its own choice on this device.
- Swing: the anchored volume profile (VPVR), from the swing where the move started. It is the same one the 5 min chart draws.
- Day: from 00:00 UTC (21:00 BRT) to now.
- Gray bar: the volume at that price, against the span's busiest price.
- Over it, a thin bar: the aggression delta (buy − sell) of the same span. Green: buyers dominated. Red: sellers did. It is measured against the span's most one-sided price, over the whole span and not only the prices on screen: that price fills the "Δ bar width", and every other price is in proportion. So on a breakout into prices not yet traded, the new prices show small bars unless their delta really rivals the span's biggest.
- "Δ bar width" (beside the span): how wide the delta bar may get, as a share of the column, 20 to 100 % (30 % by default). The span's most one-sided price fills it; the gray bar keeps the whole column. Lower it to keep the volume profile readable under the delta; raise it to see small deltas better. Each DOM keeps its own choice on this device.
- A delta that is not zero is always at least 2 px wide, so it never disappears.
- Lines in this column only: POC red (through the middle of its row), VAH pink (at the top of its row), VAL orange (at the bottom of its row). The names POC, VAH and VAL are written too.
- A price with no data has no bar. Hover a cell for its exact figures (USD).

### +/− 5m {#dom-net}

BTC added minus pulled at each price in the last 5 minutes, one number per price: +12.4 green (added), −8.1 red (pulled).
- Prices below the current price go in Right 1, prices above it in Right 2. Only the 10 rows on each side fill.
- The current price's own row goes on the side the last trade hit: Right 2 after a buy, Right 1 after a sell.
- Each amount leaves the sum when it is 5 minutes old. The page counts from when it opened: after a reload the columns are empty and fill over 5 minutes.
- Only changes of 5 BTC or more count. Size that traded at the price is consumed, not pulled.
- The yellow ⚑ flag (5 BTC or more added or pulled in the last second) shows here too, before the row's number: ⚑ +26.0. With the "Shadow" switch on, the flags show in the Shadow lane instead.
- How to read it: a large + at a price that aggression keeps hitting is an iceberg or a refill holding the price.

### Column widths {#dom-widths}

Drag a column's edge in the header to resize it; the column next to it gives or takes the width, so the ladder keeps its size.
Or focus the edge and press ← or → (4 px a press). Double-click an edge to put that column back; "Reset widths" puts back all of them.
No column goes narrower than its numbers. The widths are kept on this device, apart for the Cockpit's DOM and the phone's.
The Cockpit's DOM is 4 grid columns wide from 1600 px and 5 from 1280 px. Each number column is at least as wide as its widest number in the font your browser uses (fonts differ by system). When they do not all fit, the profile and the Shadow lane narrow first, then the ladder's text gets a little smaller (down to 10 px), so a number is never cut. Widen the panel for 12 px text with the "Shadow" switch on.

### Averages on the ladder {#averages}

EMA 9 (green), SMA 20 (yellow), SMA200 (purple) and VWAP (white) sit on their rows, tagged with their names. They come from the last closed 5-minute candle. The SMA200 shows once the 5-minute chart has 200 closed candles.
An average outside the ladder is pinned above or below it, with its distance.

### Level memory {#memory}

What each level did before, kept for 5 days:
⊠ absorbed · ↺ delta turned · S defended (R for a resistance) · ◇ iceberg? · ⇣ pulled.
Click a mark for its line, for example "Revisited once since: held."

## The method: DOM, then T&T, then decide {#method}

The owner's method, in one line: **the DOM indicates the trend and suggests the flow. The T&T validates the suggestion: the aggression must confirm the reading. Then a decision must be made.**

1. **DOM: the suggestion.** Read where the book is heavier, where liquidity is created or pulled (⇣), and where it absorbs (⊠). That suggests a direction.
2. **T&T: the confirmation.** Check that the aggressive orders, market buys or sells on the big players' tape and on the flow tape, push in that same direction and grow: more and bigger rows of that colour, the pulse filling, the ratio rising. **No confirmation, no trade.**
3. **Decide.** Enter, wait or stand aside, within the playbook's rules.

Absorption reads both ways: one side hits hard and the price does not move while the passive side refills. At your level, in your favour, it is good. Against your trade, it is a warning.

What the bot does today: its live entry gate reads the T&T's aggression (the Flow card's "Gate 1.2×"). The DOM side is read by the flow state, in shadow, and is recorded for the models. The rules are in the PRD, E4 §3 and the M3 study ([PRD](https://github.com/rchau73/agentic-daytrade-lab/blob/main/docs/product/PRD.md)); this guide only explains them.

### The two tapes' jobs {#tape-jobs}

A hypothesis the owner trades by (the authority is the PRD, E4 §3, and the decision "DOM suggests, T&T confirms" of 2026-12-28, [PR #377](https://github.com/rchau73/agentic-daytrade-lab/pull/377)):

1. **T&T · big players**: the larger prints (the 1, 5 and 10 BTC tiers and up), the institutional or "smart money" aggression. It matters most for strong moves. It should turn quickly: red in a selling trend, green in a buying trend.
2. **T&T · flow**: the smaller prints. It confirms the current trend while you are in a trade.
3. **Both agree, and the DOM "runs like crazy"** (levels pulled or eaten fast): this usually marks a breakout, and its direction.
4. **The same combination can mark a reversal.** When it is strong and against your open trade, it is a signal to get out, not to wait for the stop. The PRD's "Flow against" (E4 §4) says it for the playbook. The bot's own exit on reversal ([decision 2026-12-23](https://github.com/rchau73/agentic-daytrade-lab/blob/main/docs/product/decisions/2026-12-23-exits-beyond-the-range.md)) runs in shadow today: it is journaled, but it does not close a live trade.

## Stale data {#stale}

If the Data chip is red for the flow (older than 1 s), do not read the tape. The bot does not.
