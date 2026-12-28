---
id: glossary
title: Glossary
covers:
  - src/agentic_daytrade_lab/trading/constitution.py
  - src/agentic_daytrade_lab/data/indicators.py
checked: 2026-12-28
---

# 08 · Glossary {#glossary}

The words the screen and this guide use, in short.

## B {#b}

The day budget: the full trade's notional, sized at 00:00 UTC from the DVOL band and the collateral, and fixed in BTC for the day. Every slice and every limit is a share of B.

## Slice {#slice}

One fifth of a bot trade (B ÷ 5), or B ÷ 10 on a quiet day. A manual click is 3 slices.

## DVOL {#dvol}

Deribit's 30-day implied volatility index for BTC. It picks B's band.

## Gamma {#gamma}

How option dealers hedge. Positive gamma damps moves; negative gamma chases them.

## Flip {#flip}

The price where the gamma regime changes sign.

## Wall {#wall}

A strike with large 0DTE options open interest. The put and call walls bound the day's ranges.

## VWAP {#vwap}

The volume-weighted average price of the session, from 00:00 UTC.

## EMA 9 / SMA 20 {#averages}

The 9- and 20-period moving averages. The bot reads them on 5-minute candles.

## SMA200 {#sma200}

The 200-period simple moving average, purple on every chart and on the DOM (the 5-minute one). Drawn only: no rule reads it.

## Aggression {#aggression}

Market orders: who is in a hurry.

## Decayed aggression {#decay}

Aggression summed with older prints counting less.

## Absorption {#absorption}

Hard aggression that does not move the price.

## Iceberg {#iceberg}

A resting order that refills after being hit.

## Shadow {#shadow}

Computed and journaled, but used by no order.

## Counted and "Test · not counted" {#counted}

The trading mode. Counted trades are in your results and the C3–C5 limits. Test trades are real testnet orders that count in no book, metric or C3–C5 limit; they have their own limits.

## C10 {#c10}

No entry on stale data.

## Testnet {#testnet}

Deribit's test exchange: test money, real order mechanics.

## bp {#bp}

A basis point: 0.01 %.
