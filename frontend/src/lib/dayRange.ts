// The day's range card (handoff "Flow column": 1σ in USD, the 68 % and 95 % ranges, and where
// the price is now in σ), from the `sigma` message. Pure: the copy is unit-tested.
import type { SigmaData } from "../schema";
import { BOOKS_RESET, hhmm, ZONE_LABEL } from "./time";

/** The σ day starts at 00:00 UTC, as the books do: "21:00 BRT (00:00 UTC)". */
export const NO_SIGMA = `No day σ: the 0DTE chain had no IV at ${BOOKS_RESET}`;

export interface DayRange {
  sd: number;
  iv: number;
  r68: [number, number];
  r95: [number, number];
  /** Where the price is, in σ from the open; null without a price yet. */
  now: number | null;
}

export function dayRange(sigma: SigmaData, price: number | null): DayRange | null {
  const level = (k: string) => sigma.levels[k];
  const [m2, m1, p1, p2] = [level("-2"), level("-1"), level("1"), level("2")];
  if (m2 === undefined || m1 === undefined || p1 === undefined || p2 === undefined) return null;
  return {
    sd: sigma.sd,
    iv: sigma.iv,
    r68: [m1, p1],
    r95: [m2, p2],
    now: price === null || sigma.sd <= 0 ? null : (price - sigma.open) / sigma.sd,
  };
}

/** "+0.32σ" or "−1.50σ" (a real minus sign). */
export function formatSigma(z: number): string {
  const text = Math.abs(z).toFixed(2);
  return `${z < 0 ? "−" : "+"}${text}σ`;
}

/** A late σ (#119): "IV at 11:04 BRT", the time its IV was taken. Null for a σ taken at the open. */
export function lateIv(sigma: SigmaData): string | null {
  if (!sigma.late || sigma.iv_at === null) return null;
  return `IV at ${hhmm(sigma.iv_at)} ${ZONE_LABEL}`;
}

/** The tooltip of a late σ: why its IV is not the open's. Null for a σ taken at the open. */
export function lateNote(sigma: SigmaData): string | null {
  if (!sigma.late || sigma.iv_at === null) return null;
  const at = `${hhmm(sigma.iv_at)} ${ZONE_LABEL}`;
  return (
    `Recorded late: the recorder was not running at ${BOOKS_RESET}. ` +
    `The open is the day's open; the IV was taken at ${at}, not at the open.`
  );
}
