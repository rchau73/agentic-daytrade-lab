# Open-anchored % levels as reaction zones (#157, E5)

**Question.** Do the day's open ±0.5, 1, 1.5 and 2 % act like the walls, where the price either reverses or runs through, more often than other levels the same distance from the open?

**Status: too few cases to conclude.**
The study has not yet run on the recorded history.
The data lives in the recorders' Docker volume, and this study's first version was built without touching Docker on the owner's machine (the live testnet bot runs there).
The recorders have only a few days of history, so even after it runs, expect most buckets, and probably the overall result, to say "too few cases to conclude".
Until a bucket shows a 95 % interval above zero with at least 30 cases on each side, nothing here is a reason to trade these levels.

**Decision rule (from the issue).** Only if the % levels' reaction rate beats the control's (the 95 % interval of the difference above zero) are they proposed to the owner as extra ranges in E4 §1 (tier 2).
Meanwhile the chart draws them behind the **Open % levels** switch (off by default), so the owner can watch them.

## Method

Code: `src/agentic_daytrade_lab/research/open_levels.py`. Tests on a synthetic fixture: `tests/test_research_open_levels.py`.

| Step | What |
|---|---|
| The open | The sigma store's `open` (the price at 00:00 UTC); on a day with no sigma row, the open of the 5-minute candle at 00:00 UTC. A day with neither is skipped. |
| The % levels | The open ±0.5, 1, 1.5 and 2 %, rounded to 0.1 USD: the same function the chart's lines come from (`data.sigma.open_pct_levels`). |
| The control | For every % level and day, 4 random levels on the same side of the open, 0.10–0.25 % away from the level, half above and half below on average. They are matched for the distance from the open (±0.5 % gets controls in 0.25–0.40 % and 0.60–0.75 %), and never sit on a % level. Seeded (`--seed`, default 157), so a run repeats exactly. Each control is reported in the bucket of the % level it matches. |
| The candles | The recorded 5-minute candles; where a day has only 30 s candles, they are rolled up to 5 minutes (complete buckets only). |
| A touch | A 5-minute candle whose high (coming from below) or low (from above) reaches the level, the close before it being on the other side. After the outcome, the next touch of the same level is looked for. |
| Reversal | A later candle goes back at least **one range half-width** (`half_width_pct` of the walls row known at the touch: 0.10 / 0.20 / 0.30 % by day type, #99), measured from the level, before a break. |
| Break | A 5-minute close beyond the level (the touch candle's own close counts). |
| Unresolved | Neither by the end of the UTC day: counted, but left out of the rates. |
| Reaction rate | Reversals / (reversals + breaks). |
| Context | The distance from the level to the nearest of the six ranked walls (in % of the level), the regime, the level's place in the day's σ, the time of day (UTC sessions), and the side the price came from. |
| Comparison | The % levels' rate minus the control's, with a 95 % interval (normal approximation for two proportions). Below **30 resolved touches** on either side, the bucket says "too few cases to conclude". |

**No look-ahead.**
- The walls row used is the newest one stamped **before the touch candle opened** (a row stamped at its start was fetched after it opened).
- The σ position is used only when the σ was known before the touch candle opened: a late σ (#119) is unknown before its `iv_at`.
- The open is known from 00:00 UTC.
- Only the outcome looks forward, as it must; the tests check that changing what comes after a touch changes its outcome and nothing else.

**Intrabar order.**
- A candle's high and low come before its close. So a later candle that reaches the reversal and then closes beyond the level counts as a **reversal**.
- The touch candle's own far extreme may have come before the touch, so it never counts as a reversal; only its close can break.

## Caveats

- **The sample is tiny.** A few recorded days, eight levels a day, and on a quiet day the price never reaches ±1.5 or ±2 %. Most buckets will stay under 30 for weeks.
- **The interval is optimistic.** Touches of one day share that day's trend, and the control has four levels per % level, so the cases are not independent. The normal-approximation interval is narrower than the truth. A day-clustered bootstrap is the next step once there are enough days for it to mean anything.
- **Many buckets, many comparisons.** About 20 buckets at 95 % each: one may "win" by chance. Read a single bucket's win as a hypothesis for the next weeks, not a result.
- **The reversal needs a half-width, the break only a close beyond.** On normal days a reversal is 0.2 % and a break any close past the level, so reaction rates are low for every level. That is why the control matters, not the absolute rate.
- **Walls and % levels overlap.** Round strikes sit near round % levels on some days. The "Nearest wall" buckets separate them, but with few days they cannot separate them well.
- **5-minute resolution.** A touch and its reversal inside one candle are not seen; neither are wicks shorter than a candle.

## Pipeline check on a synthetic random walk (not a result)

A random walk has no level effect by construction, so the % levels and the controls should react alike.
Sixty synthetic days (5-minute candles of a Gaussian random walk, hourly walls rows, a σ row a day) give, with seed 157:

| Bucket | % levels: reversals / breaks | Rate | Control: reversals / breaks | Rate | Difference [95 % CI] | Verdict |
|---|---|---|---|---|---|---|
| all | 522 / 2355 | 18 % | 2095 / 9441 | 18 % | about 0 pts [−2, +2] | no difference shown |
| ±0.5 % | 194 / 888 | 18 % | 810 / 3553 | 19 % | −1 pts [−3, +2] | no difference shown |
| ±2.0 % | 58 / 242 | 19 % | 224 / 1139 | 16 % | +3 pts [−2, +8] | no difference shown |

The control does what it should: no false effect on data without one.
These numbers are about the method only, not about BTC.

## How to run it on the recorded history

The study only reads the data root; it writes nothing there.
Run it at night, not while the price is at a wall or a trade is open. It reads every recorded candle, so it is a heavy job.

1. Copy the data out of the volume (read-only mount):

   ```sh
   docker run --rm -v adl-btc_data:/data:ro -v "$PWD":/out alpine cp -r /data /out/data-copy
   ```

   Or, with `ADL_DATA_DIR` pointing at a host folder, use that folder directly.
2. Fill the results below:

   ```sh
   PYTHONPATH=src .venv/bin/python -m agentic_daytrade_lab.research.open_levels \
       --root data-copy --report docs/research/open-percent-levels.md
   ```

   Without `--report`, it prints the tables. Options: `--seed` (157), `--controls` (4 per % level), `--asset` (BTC), `--instrument` (BTC-PERPETUAL).
3. Update the status line at the top from the conclusion, and delete `data-copy`.

## Results

<!-- results:start -->
Not run on the recorded history yet (see "How to run it").
With only a few recorded days, the expected answer is **too few cases to conclude**.
<!-- results:end -->
