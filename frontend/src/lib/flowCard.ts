// The Flow card under the 30 s chart (#347): the flow state, the buy/sell aggression bar, the
// big players' net and the day's range in one line. Pure words from the page's flow store; the
// figures are the aggression meter's and the tapes' own (lib/aggression.ts, lib/tape.ts).
import type { Meter } from "./aggression";
import { formatBtc, formatSigned, type Summary } from "./tape";
import { formatThreshold } from "./tapeFilters";

/** "Buy 1.52× sell", "Sell 1.30× buy", "Buy only", "No aggression yet": which side leads the
 * decayed aggression, and by how much. */
export function ratioText(m: Meter): string {
  if (m.buy <= 0 && m.sell <= 0) return "No aggression yet";
  const buyLeads = m.buy >= m.sell;
  const [lead, other] = buyLeads ? [m.buy, m.sell] : [m.sell, m.buy];
  const word = buyLeads ? "Buy" : "Sell";
  if (other <= 0) return `${word} only`;
  return `${word} ${(lead / other).toFixed(2)}× ${buyLeads ? "sell" : "buy"}`;
}

/** The side whose decayed aggression clears the entries' gate (`trading/entries.py`, tier 2,
 * served read-only by `GET /api/entry-gate`): at least `min_ratio` x the other side's and more
 * than it. `m` must be the gate's own meter (its half-life, every print), not the page's. The
 * gate's `min_net_usd` is 0 today; a positive one is not checked here (the meter counts BTC). */
export function gateSide(m: Meter, minRatio: number): "buy" | "sell" | null {
  if (m.buy > m.sell && m.buy >= minRatio * m.sell) return "buy";
  if (m.sell > m.buy && m.sell >= minRatio * m.buy) return "sell";
  return null;
}

/** "Gate 1.2× met · buy", "Gate 1.2× not met". */
export function gateText(m: Meter, minRatio: number): string {
  const side = gateSide(m, minRatio);
  return side ? `Gate ${minRatio}× met · ${side}` : `Gate ${minRatio}× not met`;
}

/** "Big players ≥ 1 BTC · 5 min: net +5.50 BTC (buy 7.50 · sell 2.00)". */
export function bigNetText(s: Summary, minBtc: number): string {
  return (
    `Big players ≥ ${formatThreshold(minBtc)} BTC · 5 min: net ${formatSigned(s.net)} BTC ` +
    `(buy ${formatBtc(s.buy)} · sell ${formatBtc(s.sell)})`
  );
}
