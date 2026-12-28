// The anchored volume profile's drawing (#247), from `GET /api/volume-profile`: a horizontal
// histogram at the chart's right edge (each bin's length its share of the busiest bin's volume,
// the value area's bins stronger), the POC line and the node band. `volumeProfilePrimitive.ts`
// paints it. Pure, so the tests read the model without a canvas.
// #396: the day's profile (`GET /api/volume-profile/day`, from 00:00 UTC) is drawn the same way
// in its own tint, with no node and no anchor line; each profile has its POC, VAH and VAL lines
// (red, pink since #416, orange), the day's dashed. With "Both" the two histograms sit side by side
// (`profileSlots`).
import type { VolumeProfileData } from "../schema";
import type { ProfileMark } from "../lib/domProfile";
import type { ChartSpan } from "../lib/profileSpan";
import { profileTooltip } from "../lib/volumeProfile";

export type ProfileKind = "swing" | "day";

/** #396: one of the profile's lines: the POC, the value area's high or its low. */
export interface ProfileLine {
  mark: ProfileMark;
  price: number;
}

export interface ProfileBar {
  low: number;
  high: number;
  /** The bin's volume over the busiest bin's: 0 to 1. */
  share: number;
  /** The buyers' part of the bin's volume: 0 to 1. */
  buyShare: number;
  /** Inside the 70 % value area. */
  value: boolean;
}

export interface ProfileModel {
  /** #396: the anchored profile ("swing") or the UTC day's ("day"). */
  kind: ProfileKind;
  bars: ProfileBar[];
  poc: number | null;
  node: { low: number; high: number } | null;
  /** #396: the POC, VAH and VAL lines, those the profile has. */
  lines: ProfileLine[];
  /** The anchor, in UTC seconds and its price: a dotted line marks where the profile starts. */
  anchor: { time: number; price: number | null } | null;
  /** What hovering the histogram or the POC shows. */
  tooltip: string;
}

export const EMPTY_PROFILE: ProfileModel = { kind: "swing", bars: [], poc: null, node: null, lines: [], anchor: null, tooltip: "" };
export const EMPTY_DAY_PROFILE: ProfileModel = { ...EMPTY_PROFILE, kind: "day" };

/** #396: the profile's lines, high first: VAH, POC, VAL (a missing one is not drawn). */
export function profileLines(data: Pick<VolumeProfileData, "poc" | "va_low" | "va_high">): ProfileLine[] {
  const out: ProfileLine[] = [];
  if (data.va_high !== null) out.push({ mark: "VAH", price: data.va_high });
  if (data.poc !== null) out.push({ mark: "POC", price: data.poc });
  if (data.va_low !== null) out.push({ mark: "VAL", price: data.va_low });
  return out;
}

/** The model to draw: empty with the switch off, or with no profile yet. #396: `kind` "day" is
 * the UTC day's profile: no node band, no anchor line (its start is 00:00 UTC). */
export function buildProfile(data: VolumeProfileData | null, show: boolean, kind: ProfileKind = "swing"): ProfileModel {
  const empty = kind === "day" ? EMPTY_DAY_PROFILE : EMPTY_PROFILE;
  if (!show || !data || !data.found || data.bins.length === 0) return empty;
  const most = Math.max(...data.bins.map((b) => b.buy + b.sell));
  if (!(most > 0)) return empty;
  const day = kind === "day";
  const inValue = (low: number, high: number) =>
    data.va_low !== null && data.va_high !== null && low >= data.va_low - 1e-9 && high <= data.va_high + 1e-9;
  return {
    bars: data.bins.map((b) => {
      const volume = b.buy + b.sell;
      return {
        low: b.low,
        high: b.high,
        share: volume / most,
        buyShare: volume > 0 ? b.buy / volume : 0,
        value: inValue(b.low, b.high),
      };
    }),
    kind,
    poc: data.poc,
    node: !day && data.node_low !== null && data.node_high !== null ? { low: data.node_low, high: data.node_high } : null,
    lines: profileLines(data),
    anchor: day || data.anchor_time === null ? null : { time: Date.parse(data.anchor_time) / 1000, price: data.anchor_price },
    tooltip: profileTooltip(data),
  };
}

/** Where the anchor's dotted line goes on a chart's time axis (#257): at `x` inside the pane;
 * "left" when the anchor is older than the view (the 30 s chart opens on one hour, and the swing
 * may be hours back), so only an "◂ VPVR anchor" tag at the left edge says it is earlier; "right"
 * past the pane; null when the chart cannot place it (no bars yet). */
export type AnchorMark = { x: number } | "left" | "right" | null;

export function anchorMark(x: number | null, width: number): AnchorMark {
  if (x === null || !Number.isFinite(x)) return null;
  if (x < 0) return "left";
  if (x > width) return "right";
  return { x };
}

/** #396: where a profile's histogram goes, as shares of the pane's width from its right edge:
 * `offset` from the edge, at most `share` long. One profile takes the 22 % it always had; with
 * "Both" the swing's stays at the edge and the day's sits just left of it, each 13 %. */
export interface ProfileSlot {
  offset: number;
  share: number;
}
export const FULL_SLOT: ProfileSlot = { offset: 0, share: 0.22 };
export function profileSlots(span: ChartSpan): Record<ProfileKind, ProfileSlot> {
  if (span !== "both") return { swing: FULL_SLOT, day: FULL_SLOT };
  return { swing: { offset: 0, share: 0.13 }, day: { offset: 0.14, share: 0.13 } };
}
