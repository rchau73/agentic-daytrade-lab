# Entries: a stop at the last 30-second close, moved with each new close, only inside the range or its edge, behind a continuous flow gate

- Date: 2026-12-18
- Decided by: the owner, in the session of 2026-12-18, after the replay of the call-range rejection at 14:50 UTC
- Epic: E4 playbook §3 (replaces the entry mechanics of 2026-12-17); also settles the chase limit asked on PR #126

## Decision (a sell; a buy mirrors it)

1. **The decision is taken at the 5-minute close:** a close inside the range, or a rejection (2026-12-18). This is unchanged.
2. **The flow is a go/no-go gate.**
   - It is read **continuously** after the 5-minute close, with no fixed period, and is not tied to the 30-second candles.
   - **Go** means the aggression is on our side. Start with the decayed net aggression of the monitor's meter (#113); E5 M3 calibrates it.
   - While the gate says **no-go**, there is no working entry: a pending stop is cancelled. The decision still stands until the next 5-minute close.
3. **The entry.**
   - With the decision and the gate both go, a **sell stop is placed at the close of the last 30-second candle**.
   - If the price comes back our way through it, the slice fills. If not, it was not a trade.
4. **Moving the stop.**
   - While the stop has not filled, each new 30-second close inside the range or its edge **moves the stop to that close**.
   - An unfilled sell stop means the price stayed above it, so the move always improves the entry and shortens the distance to the stop.
5. **Only inside the range or its edge.**
   - The edge is **one half-width of the range beyond its border**, on the side the price leaves toward. For a sell at the call range, the zone runs from the range's bottom minus one half-width up to its top. On Friday 2026-12-18 the call range 45,272.5–45,727.5 had an edge from 45,045.
   - No slice is placed or moved beyond the edge. This is the chase limit.
6. **The next slice** follows the same rule from the next 30-second close, always within the range or its edge, up to 5 slices of B ÷ 5. A trade may stay smaller.
7. **The initial stop** follows §4 as before.

## Replay of 2026-12-18

The rejection was decided at the 14:50 UTC close (11:50 BRT). At that moment the flow showed 3.40M USD sold against 2.24M bought, so the gate was go.

| 30 s close (BRT) | Sell stop | Next candle's low | Result |
|---|---|---|---|
| 11:49:30, 45,136.5 | 45,136.5 | 45,028.5 | slice 1 |
| 11:50:00, 45,113.5 | 45,113.5 | 45,041.5 | slice 2 |
| 11:50:30, 45,087.0 | 45,087.0 | 45,034.0 | slice 3 |
| 11:51:00, 45,040.0 | beyond the edge | – | the build ends |

Three slices averaged about 45,112, with the stop at 45,727.5. The previous mechanics (a pullback after a 30-second close against us, flow checked on each candle) would have filled 5 slices between 44,644 and 44,773, about 1.5 % below the wall.

## Reason

The owner, 2026-12-18:
- Entries happen only inside the range or as the price leaves it, at its edge.
- The flow gate has no period: it is the flow after the 5-minute close, not the 30-second candles.
- The stop sits at the last 30-second close and moves with each new close while still inside the range. This improves the average entry and shortens the stop.

## Exits on touch (decided later the same day)

- **Exits X1–X4 execute on touch:** the price reaching the level fills the exit, without waiting for the 5-minute close. The exit order rests on the exchange as a reduce-only limit at the level, and moves when the level is re-read at each 5-minute close.
- **No RSI filter on exits:** X1 (EMA 9) and X2 (SMA 20) rest like X3 and X4. The owner corrected this the same day: "the RSI does not apply to exits, only to entries." The X1 ≤ 35 / ≥ 65 and X2 40–60 conditions are removed.
- **X5 is unchanged:** its 30-second signal inside the next wall range.
- **The replay of 2026-12-18:** EMA 9 (44,584.7) was touched at 11:57:30 BRT. A short in place by then would have taken X1 there.

Owner, 2026-12-18: "the exits always on touch, no need to wait for the close." Then: "the RSI does not apply to exits, only to entries."

- **The RSI applies to re-entries only** (owner, 2026-12-18): not to the first entry (§3) and not to exits.
  - Once the market has taken a direction, EMA 9 and SMA 20 mark how far a pullback goes. A re-entry there is filtered by the RSI (§7): EMA 9 with RSI ≤ 35 for a long (≥ 65 for a short), SMA 20 with 40 ≤ RSI ≤ 60.
  - Owner: "the RSI does not apply to the first entry. It is only for re-entries, considering that the market has taken a direction. That's why EMA 9 and SMA 20 are the pullback limits that should be re-entries."
