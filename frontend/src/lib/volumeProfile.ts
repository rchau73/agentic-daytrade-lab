// The anchored volume profile (VPVR, #247): `GET /api/volume-profile`.
//
// The server computes it from the closed 30 s candles since the anchor (the 5/5 swing where the
// move started, else the UTC day's open), with the same module the bot journals it with: the bins,
// the POC, the 70 % value area and the high-volume node (ADR 0008: no trading arithmetic in the
// browser). This file fetches it and turns it into words; `chart/volumeProfile.ts` turns it into
// the 5 min and 30 s charts' drawing (#257). Recorded and drawn only: no rule reads it.
import type { VolumeProfileData, VpAnchorKind, VpPosition } from "../schema";
import { price } from "./journal";
import { hhmm, ZONE_LABEL } from "./time";

/** `GET /api/volume-profile`; with `at` (ISO UTC: the trade playback, #321, #396) as it stood then. */
export async function fetchVolumeProfile(signal?: AbortSignal, at?: string): Promise<VolumeProfileData> {
  const url = at ? `/api/volume-profile?${new URLSearchParams({ at }).toString()}` : "/api/volume-profile";
  const response = await fetch(url, { signal });
  if (!response.ok) throw new Error(`GET ${url}: ${response.status}`);
  return (await response.json()) as VolumeProfileData;
}

const ANCHOR_WORD: Record<VpAnchorKind, string> = {
  "swing high": "the swing high",
  "swing low": "the swing low",
  "day open": "the day's open (00:00 UTC)",
};

const POSITION_WORD: Record<VpPosition, string> = {
  inside: "inside the node",
  above: "above the node",
  below: "below the node",
};

/** Where the profile starts: "the swing high 48,900.0 · 07:00 BRT · 1 range back". */
export function anchorText(p: Pick<VolumeProfileData, "anchor_kind" | "anchor_price" | "anchor_time" | "ranges_crossed">): string {
  if (p.anchor_kind === null) return "–";
  const where = p.anchor_kind === "day open" ? ANCHOR_WORD["day open"] : `${ANCHOR_WORD[p.anchor_kind]} ${price(p.anchor_price)}`;
  const when = p.anchor_time === null ? "" : ` · ${hhmm(p.anchor_time)} ${ZONE_LABEL}`;
  const back = p.ranges_crossed ? ` · ${p.ranges_crossed} range${p.ranges_crossed === 1 ? "" : "s"} back` : "";
  return `${where}${when}${back}`;
}

/** The price against the node, in words: "inside the node". */
export function positionText(position: VpPosition | null): string {
  return position === null ? "–" : POSITION_WORD[position];
}

/** The chart header's short line: "VPVR · POC 47,505.3 · node 47,450.0–47,560.0 · inside". */
export function profileLegend(p: VolumeProfileData | null): string | null {
  if (!p || !p.found || p.poc === null) return null;
  const node = p.node_low !== null && p.node_high !== null ? ` · node ${price(p.node_low)}–${price(p.node_high)}` : "";
  return `VPVR · POC ${price(p.poc)}${node}${p.position ? ` · ${p.position}` : ""}`;
}

/** #396: the day's profile's short line: "Day VP · POC 47,505.3 · VA 47,450.0–47,560.0". */
export function dayLegend(p: VolumeProfileData | null): string | null {
  if (!p || !p.found || p.poc === null) return null;
  const va = p.va_low !== null && p.va_high !== null ? ` · VA ${price(p.va_low)}–${price(p.va_high)}` : "";
  return `Day VP · POC ${price(p.poc)}${va}`;
}

/** What hovering the histogram shows: the anchor, the POC, the value area, the node, the price. */
export function profileTooltip(p: VolumeProfileData): string {
  const lines = [
    `Volume profile from ${anchorText(p)}`,
    `POC ${price(p.poc)} (the most volume)`,
    p.va_low !== null && p.va_high !== null ? `Value area (70 %) ${price(p.va_low)}–${price(p.va_high)}` : null,
    p.node_low !== null && p.node_high !== null ? `Node ${price(p.node_low)}–${price(p.node_high)}` : null,
    p.position ? `Last close ${price(p.close)}: ${positionText(p.position)}` : null,
    "Recorded and drawn only: no rule reads it yet",
  ];
  return lines.filter(Boolean).join("\n");
}
