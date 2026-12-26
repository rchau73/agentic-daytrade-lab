# The retest of the VPVR node with the SMA 20, the flow decides (#303)

**Status:** research only (E5). Nothing here changes the bot: no rule reads the node (PRD v3.28 E4 §5). A candidate becomes a rule only by the owner's decision (tier 2, E4).

## The owner's words

26/12, 18:57–19:05 BRT, practising on the 5-minute chart:

> "A pullback, possibly up to the SMA 20 at the exit of the volume node. It would be a retest of the node confirming the fall."
>
> "An important point is the flow. It is the king. If a lot of buying comes in out of nowhere, it will break upward."

On the live case, 19:00–19:10 BRT:

> "It broke up with volume and continued buying flow. On the second 5 m candle a rejection is forming. But the price went deep into the volume node. I would have been stopped, but I would sell again."

At 19:15 BRT:

> "On flow reading, it is important to always assess the volume. The last two sell candles grow in result but shrink in volume, which makes me doubt the move is strong. We must watch the averages: they have to act as resistance; if not, I would exit the trade, keeping a balance, even a small one. I just confirmed the retest at the SMA 20 and the price is collapsing."

## What was tested

`adl-research node-retest` (`src/agentic_daytrade_lab/research/node_retest.py`), an event study on the research store, 07/10–19/12, in sample to 25/11, out of sample from 26/11. All parameters were fixed before the run:

- **The node** is the bot's own (`data/volume_profile.py`, #247), rebuilt as of every 5-minute close: the anchor from the 5/5 swings known by then and the walls repriced at that close, the profile of the closed 30 s candles from the anchor, the node nearest the wall range. Each 5-minute candle's profile is built once and the running sum moves on with the closes (a test checks it is the bot's profile bin for bin). The POC is the node's own peak bin; it is the profile's POC when that lies in the node.
- **The exit:** a 5-minute close outside the node after a close inside it. Below is a fall (a sell on the retest); above is a rise (a buy).
- **The retest:** the price first goes at least 0.10 % beyond the edge. The retest is then the first 30 s bar back within 0.04 % of the edge, within 2 hours. The decision is that bar's close.
- **SMA 20 at the edge:** the 5-minute SMA 20 (as of the close before) within 10 bp of the edge.
- **The flow:** the flow gate's net against the trade at the decision, in the meter's scale. "No opposing flow" means under 150K against.
- **R:** from the edge to one bin beyond the POC. **Continued** means 1R (or 2R) is reached before a 5-minute close back past the POC. **Broke** means that close comes first.
- **Baselines:** every retest, and the move without a retest (the same outcome from each exit's own close).
- **Costs:** the bracket enters taker at the decision close plus a tick. Stops are taker with a tick of slippage; the target exit is maker. These are `playbook_replay`'s fees.
- **The owner's additions on 26/12:**
  1. three stop placements (beyond the POC, the node's far edge, the value area's far edge);
  2. a re-entry on the rejection candle after the POC stop;
  3. the opposing flow's persistence over two 5-minute candles;
  4. the averages (EMA 9 and SMA 20) as the exit;
  5. bodies growing on falling vs rising volume.
- **Missing data:** filler 5-minute candles (no volume or a flat OHLC, #294) are dropped, never filled, and counted. 30 s bars with no volume are in no profile.
- **Walls:** the history has hourly chain snapshots, not the recorder's per-minute rows. The walls are those snapshots repriced at each 5-minute close (for the anchor) and at the decision's 30 s close (for the next wall and the regime), as in #280 and #296.

## The worked example: 26/12, 19:00–19:20 BRT

This day is after the research store ends (19/12), and the copy of the live store on this machine stops at 08:28 BRT on 26/12. The example is therefore read from the owner's monitor numbers (the node, the POC and the deltas) and from Deribit's public 5-minute candles (prices, the EMA 9 and the SMA 20). It is not a replay.

| 5 m candle (BRT) | Open | High | Low | Close | EMA 9 | SMA 20 | Delta (owner) |
|---|---|---|---|---|---|---|---|
| 18:55 | 49,211.5 | 49,238.5 | 49,194.0 | 49,197.5 | 49,226 | 49,317 | |
| 19:00 | 49,197.0 | 49,362.5 | 49,187.5 | 49,327.0 | 49,246 | 49,315 | +243K |
| 19:05 | 49,326.5 | 49,414.0 | 49,307.0 | 49,317.5 | 49,261 | 49,311 | −122K |
| 19:10 | 49,317.5 | 49,323.0 | 49,229.0 | 49,260.0 | 49,261 | 49,303 | |
| 19:15 | 49,260.0 | 49,307.0 | 49,125.5 | 49,153.0 | 49,239 | 49,288 | |
| 19:20 | 49,152.5 | 49,204.0 | 49,139.0 | 49,158.0 | 49,223 | 49,275 | |

Node 49,290–49,440, POC 49,395, a bin of 10 USD at this price.

How the study's rules read it:

- **The retest.** The fall left the node (low 49,101 at 18:30). The 19:00 candle came back to the lower edge, 49,290, so the sell's decision falls inside it. The SMA 20 at the 18:55 close was 49,317: +5.5 bp on the node's side, so it counts as **at the edge**.
- **R.** The POC stop sits at 49,405, so R = 115. 1R is 49,175 and 2R is 49,060.
- **The stop's place.**
  - The POC stop (49,405) is hit by the 19:05 high, 49,414.
  - The node's far-edge stop (49,450) survives.
  - The value-area stop cannot be read here (the value area is not in the owner's numbers).
- **The outcome as the event study counts it: continued.** The 19:15 low of 49,125.5 reached 1R. No 5-minute close came back above the POC, so the retest held even though the POC stop was touched. The study measures that gap between "touched" and "closed past" in the stop table.
- **The flow's persistence: a fade.** The retest candle had +243K against the sell (strong, ≥ 150K). The next candle had −122K, for the sell: the owner's "trap rather than a break".
- **The re-entry.** The 19:05 candle is the stop's own candle. It closed at 49,317.5: back below the POC, and within 10 bp of the edge (5.6 bp), though not below its SMA 20 (49,311). Its delta, −122K, was for the sell. So it is a re-entry:
  - the entry is 49,317, the stop 49,414.5 above the wick (a risk of 97.5), the 2R target 49,122;
  - the 19:15 low, 49,125.5, missed that target by 3.5 USD, so by 19:20 the re-entry is open at about +1.6R.
- **The averages as the exit.** After the re-entry, the 19:10 close (49,260) stayed just under the EMA 9 (49,260.5) and under the SMA 20. The 19:15 and 19:20 closes stayed under both. The exit holds.
- **Bodies and volume.** The 19:05 body was −9 and the 19:10 body −58, while the volume fell from 1.9× to 1.5× the median. That is "bodies growing for the trade on falling volume", the case the owner doubted, and the price still fell at 19:15.

## Results

<!-- node-retest:start -->
<!-- node-retest:end -->
