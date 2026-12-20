# Half size on weekends and holidays; no daily trade cap; watch BTC's link to traditional markets

Date: 2026-12-20 · Decided by: the owner · Recorded by: PM · PRD v3.25

## Context

On 2026-12-20, a Sunday, the bot had its first drawdown day: −371 USD, −0.50 % of B, so C3 stopped it at about 09:10 UTC. The trades themselves lost about 120 USD; about 250 USD was taker fees on ~560,000 USD traded (16 trades). The owner suspects that on weekends and in the Christmas–New Year weeks the thin book lets large players hunt liquidity, and asked for a conservative stance.

Evidence (`docs/research/` session notes, 2026-12-20):
- BTC spot 5 min, 2024-12-20 → 2026-12-18 (729 days): weekends and holiday days are **calmer**, not wilder. Median high–low range: 3.4 % on weekdays, 1.9 % on weekends, 3.2 % on holiday weekdays, 1.6 % on holiday weekends. Stop hunts per breakout are fewer on weekends (17 % vs 25 %).
- The playbook replay on 74 days (v3.24 exits): **weekends have no edge even before fees** (−0.4 bp gross, −9.5 bp net, 27 % wins, n = 159) against +2.2 bp gross on weekdays (−6.9 bp net, n = 709). Small sample.
- Nov–Dec 2026 is the most volatile stretch of the two years (median range 6 %, 44 % of breakouts are stop hunts), so this season starts from a different regime than the last two, which were in a bull market (the owner).

## Decision

1. **Half size on quiet days.** On a quiet day (UTC), **B is halved**: each slice is B ÷ 10 instead of B ÷ 5. The limits C3, C4 and C5 stay computed on the **full** B, so a quiet day can only lose less.
   - **Quiet days:** Saturday and Sunday; the NYSE full-day holidays already in the config (`NYSE_HOLIDAYS`, the same list that gives the 0.10 % wall-range width); and the **year-end window, 24 December to 1 January** inclusive.
   - A trade opened before 00:00 keeps the size it was built with; new slices follow the day's size.
   - The day's book records the factor (1 or 0.5) and the reason ("weekend", "holiday", "year-end"), and the monitor shows it next to B.
2. **No daily trade cap.** C6 stays: the budget is the limit.
3. **Watch BTC's link to traditional markets** (E1 cross-asset, E9). The owner's view: the institutions and the ETFs have tied BTC's cycle to traditional markets; this bear market behaves unlike the past ones. The system tracks rolling correlations of BTC with the Nasdaq-100, the S&P 500, the dollar index, gold, the VIX and the US 10-year yield, flags regime changes, and reports them in the analyst's weekly report and on the Research page. Read only: no rule uses it until a study shows it helps.

## Open points (the owner confirms on the PR)

- The year-end window: **24 Dec – 1 Jan** (proposed). The study used 20 Dec – 5 Jan.
- Review in December 2027 with this season's live journal.

## Evidence still owed

The half-size rule is a risk choice, not an edge claim. The weekend replay sample (21 days) is small; the analyst keeps the weekday/weekend split in its weekly report.
