// The Flow card under the 30 s chart (#347): the flow state, the buy/sell aggression bar, the
// big players' net and the day's range in one line. Pure words from the page's flow store; the
// figures are the aggression meter's and the tapes' own (lib/aggression.ts, lib/tape.ts).
import type { Meter } from "./aggression";
import { formatBtc, formatSigned, type Summary } from "./tape";
import { formatThreshold } from "./tapeFilters";

/** "Buy 1.52× sell", "Sell 1.30× buy", "Buy only", "No aggression yet": which side leads the
 * decayed aggression, and by how much. With the entry gate's ratio (`gate`, when the page knows
 * it), whether that side clears it: "· gate 1.2× met". The gate itself is the bot's (tier 2,
 * `trading/entries.py`); this only reads the same meter. */
export function ratioText(m: Meter, gate: number | null = null): string {
  if (m.buy <= 0 && m.sell <= 0) return "No aggression yet";
  const buyLeads = m.buy >= m.sell;
  const [lead, other] = buyLeads ? [m.buy, m.sell] : [m.sell, m.buy];
  const word = buyLeads ? "Buy" : "Sell";
  if (other <= 0) return `${word} only`;
  const ratio = lead / other;
  const text = `${word} ${ratio.toFixed(2)}× ${buyLeads ? "sell" : "buy"}`;
  if (gate === null) return text;
  return `${text} · gate ${gate}× ${ratio >= gate ? "met" : "not met"}`;
}

/** "Big players ≥ 1 BTC · 5 min: net +5.50 BTC (buy 7.50 · sell 2.00)". */
export function bigNetText(s: Summary, minBtc: number): string {
  return (
    `Big players ≥ ${formatThreshold(minBtc)} BTC · 5 min: net ${formatSigned(s.net)} BTC ` +
    `(buy ${formatBtc(s.buy)} · sell ${formatBtc(s.sell)})`
  );
}
