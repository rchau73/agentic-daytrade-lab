// The anchored volume profile's drawing (#247), from `GET /api/volume-profile`: a horizontal
// histogram at the chart's right edge (each bin's length its share of the busiest bin's volume,
// the value area's bins stronger), the POC line and the node band. `volumeProfilePrimitive.ts`
// paints it. Pure, so the tests read the model without a canvas.
import type { VolumeProfileData } from "../schema";
import { profileTooltip } from "../lib/volumeProfile";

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
  bars: ProfileBar[];
  poc: number | null;
  node: { low: number; high: number } | null;
  /** The anchor, in UTC seconds and its price: a dotted line marks where the profile starts. */
  anchor: { time: number; price: number | null } | null;
  /** What hovering the histogram or the POC shows. */
  tooltip: string;
}

export const EMPTY_PROFILE: ProfileModel = { bars: [], poc: null, node: null, anchor: null, tooltip: "" };

/** The model to draw: empty with the switch off, or with no profile yet. */
export function buildProfile(data: VolumeProfileData | null, show: boolean): ProfileModel {
  if (!show || !data || !data.found || data.bins.length === 0) return EMPTY_PROFILE;
  const most = Math.max(...data.bins.map((b) => b.buy + b.sell));
  if (!(most > 0)) return EMPTY_PROFILE;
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
    poc: data.poc,
    node: data.node_low !== null && data.node_high !== null ? { low: data.node_low, high: data.node_high } : null,
    anchor: data.anchor_time === null ? null : { time: Date.parse(data.anchor_time) / 1000, price: data.anchor_price },
    tooltip: profileTooltip(data),
  };
}
