"""Defended levels in shadow mode (E4 §8, #178): detect, score and journal hypothetical trades.

The setup is a tier-2 rule the owner has not promoted to live (decision 2026-12-20), so it lives
here, beside the playbook and outside `trading/`: nothing in this package can place an order.

- `settings.py`: every threshold in one object, `DefendedSettings`, reread from
  `settings/defended_levels.json` once a minute (like the wall ranges' widths, #166).
- `defended.py`: the pure detector. The candidate levels from closed data only, the tests
  counted per level on the 30-second candles, the flow signs from the recorded per-second flow
  (absorption, the DOM refilling, delta turning), a score 0-100 and a reason that names them.
- `simulator.py`: the pure hypothetical trade: entry, stop, time stop, break-even, partial,
  the runner on a confirmed breakout, the result in R and in BTC (inverse, taker fees).
- `live.py` (#197): the marks every second, beside the 30 s path and read by nothing in it:
  an iceberg's refills, absorption anywhere, the levels being tested (from the first rejected
  test), the breakout area. The monitor streams them (`monitor/shadow_live.py`); never journaled.
- `runner.py`: reads the recorders' stores and writes `shadow signal`, `shadow entry` and
  `shadow exit` lines (`shadow: true`) into the bot's journal. It is built from the stores and
  the journal only: it holds no order client, and nothing it imports can reach one.
- `flow_exits.py` (#248): the flow-trailed last target and the exit on reversal (E4 §6), pure;
  `flow_exits_live.py` follows the live trade in shadow from the bot's tick and journals
  `shadow entry`/`update`/`exit` lines with `setup` "flow exit" (the reversal closes every slice
  and the runner). Never an order.
- `first_exit_edge.py` (PRD v3.43): the range edge as the first target of a continuation
  pullback, pure: the live trade's exits copied with `ExitSettings.first_exit_target="edge"`;
  `first_exit_edge_live.py` follows each such live trade from the bot's tick and journals
  `shadow entry`/`update`/`exit` lines with `setup` "edge first exit". Never an order.
- `direction.py` (PRD v3.48): two other direction rules beside the live one, pure. "sigma
  defence" takes the wall's defence when the wall range is within one width of a +-1 or +-2
  sigma level of the day, in either gamma regime; "phase A" takes the live decision only in
  Wyckoff phase A (`data/wyckoff.py`). Each simulates its own trade on today's entries, stops,
  targets and exits. `direction_live.py` records the sigma distance and the phase on every
  5-minute decision line and journals `shadow decision` lines and the trades' `shadow entry`/
  `update`/`exit` lines (`setup` "sigma defence", "phase A"). Never an order.

- `dte1_live.py` (PRD v3.50): the 1DTE walls (`data/walls_1dte/`, recorded beside the 0DTE
  ones from the same response) traded in shadow: the playbook's decision on them at each
  5-minute close and the direction shadows' simulated trade on their ranges, `setup` "1DTE
  walls", `trade` "1D-<n>". Never an order.

Shadow lines never count in the books: their `trade` is a string id, never a live trade's int
number, and the books, the Detail page and the restart read only their own events. The AI
analyst (#180) reads them as shadow trades.
"""
