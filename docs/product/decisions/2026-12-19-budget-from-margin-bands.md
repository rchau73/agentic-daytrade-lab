# B from the margin bands, targets and drawdowns in % of B, every trade capped by the drawdown left

- Date: 2026-12-19
- Decided by: the owner, in the session of 2026-12-18/19 (simulation of 2026-12-19, DVOL 65.6)
- Epic: E3 constitution (tier 1): C1, C2, C3, C4, C5; PRD §4 metrics

## Decision

1. **B is the full trade's position (USD notional).** It is set so that the trade's **initial margin** equals the DVOL band's share of the collateral:

   | DVOL (daily close) | Margin band |
   |---|---|
   | ≤ 45 | 5 % of the collateral |
   | 45 < DVOL ≤ 70 | 10 % |
   | > 70 | 15 % |

   B = band × collateral (USD, open P&L included) ÷ the exchange's initial-margin rate for BTC-PERPETUAL.
   - The rate is quoted at the 00:00 UTC book with `private/get_margins`; it was 3.09 % on 2026-12-19.
   - B is recomputed at each book (C8).
   - Initial margin, not maintenance margin: the conservative choice (the owner, "the second simulation").
2. **A trade is up to 5 slices of B ÷ 5 notional.** The leverage setting no longer sizes a slice.
3. **Targets and drawdowns, in % of the day's B:**

   | | Value | Effect |
   |---|---|---|
   | Daily target | **+1 % of B** | No new trades and no re-entries that day (C4 as before) |
   | Daily drawdown | **−0.5 % of B** | Flat, no entries until 00:00 UTC (C3) |
   | Weekly target | **+3 % of B** | A goal, not a limit (C5 as before) |
   | Weekly drawdown | **−1.5 % of B** | No entries until Monday 00:00 UTC (C5) |

   The day's and the week's P&L count realized and open P&L, net of fees.
   - **Week:** the week's P&L is the sum of its days, each day in USD. Its limit uses the current day's B.
4. **The drawdown cap on every slice:** a slice is placed only if the trade still fits in the drawdown left.
   - **The test:** the loss if every filled slice and this slice were stopped at the trade's stop must be no more than the smaller of:
     - the **daily drawdown left**: 0.5 % of B plus the day's P&L, realized and open;
     - the **weekly drawdown left**.
   - **Costs:** the loss includes the taker fee and one tick of slippage.
   - **If the full slice does not fit:** it is made smaller, down to the exchange's minimum (10 USD).
   - **If nothing fits:** no slice. The journal says "capped by the drawdown left".
   - **Why:** a full trade stopped at an ordinary stop distance can otherwise exceed the daily drawdown on its own.

## Simulation (2026-12-19, collateral 22,979 USD, DVOL 65.6 → 10 %)

- **Size:** B ≈ 74.4K USD and a slice ≈ 14.9K, 1.9 × the old full trade.
- **Targets and limits:**

  | | USD | % of collateral |
  |---|---|---|
  | Daily target | +744 | +3.2 % |
  | Daily drawdown | −372 | −1.6 % |
  | Weekly target | +2,231 | +9.7 % |
  | Weekly drawdown | −1,115 | −4.9 % |

- **Yesterday's 7 testnet trades scaled 1.86 ×:** +93 USD, 12.5 % of the daily target. The day's low was −29 USD.
- **Trade 4 at its stop (46,230) would have lost about −680 USD at the new B,** above the daily drawdown. The cap would have made its later slices smaller.
- **Liquidation:** a full position is about 3.2 × the collateral (4.9 × at 15 %). It needs roughly a 28 % move against it (17 % at 15 %).

## Reason

The owner, 2026-12-18/19:
- **B:** let's rebuild all of them. B should fulfil the margin rules: DVOL ≤ 45 → 5 %, 45–70 → 10 %, > 70 → 15 %. B equals that margin share of the current collateral.
- **Targets:** daily 1 % of B, daily drawdown 0.5 %, weekly 3 %, weekly drawdown 1.5 %.
- **Margin basis:** take the second simulation.
- **Cap:** stick to the cap, so the drawdown stays under control.

This replaces C1 (B = 20–50 % of the margin balance) and the targets of C3–C5 (−1 B, +2 B, −3 B, +3 B) decided on 2026-12-17.
