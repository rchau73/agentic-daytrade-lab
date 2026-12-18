// Every time on the screen, in one zone (#114, ADR 0008 "Times").
//
// The server, the stored files and the WebSocket messages keep UTC (ISO 8601 with Z); only the
// page converts, here, for display. Nothing else in the frontend formats a time: a time shown
// anywhere else goes through these functions, so the display zone is this one constant.
//
// The zone is `America/Sao_Paulo` (Brasília time, BRT): UTC−3, as Brazil has had no daylight
// saving since 2019; the IANA zone follows the law if that changes. The device's own zone never
// matters: Intl formats in the zone named here, whatever the phone or the browser is set to.
//
// The bot's rules stay in UTC (the books at 00:00 UTC, the 0DTE expiry at 08:00 UTC, the
// candles' boundaries): their labels give both zones, "21:00 BRT (00:00 UTC)".
import { TickMarkType, type Time } from "lightweight-charts";

/** The zone every time on the screen is shown in. */
export const DISPLAY_ZONE = "America/Sao_Paulo";
/** Its name on the screen, next to every time: "Time BRT", "10:05:07 BRT". */
export const ZONE_LABEL = "BRT";

/** A time from the server (ISO 8601 UTC string), a chart time (UTC seconds), or a Date. */
export type Instant = string | number | Date;

interface Parts {
  year: string;
  month: string;
  day: string;
  hour: string;
  minute: string;
  second: string;
  millis: string;
}

const zoned = new Intl.DateTimeFormat("en-GB", {
  timeZone: DISPLAY_ZONE,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

function toDate(t: Instant): Date {
  if (t instanceof Date) return t;
  // Lightweight Charts' times are UTC seconds (ADR 0008: the charts get UTC timestamps).
  return typeof t === "number" ? new Date(t * 1000) : new Date(t);
}

function parts(t: Instant): Parts {
  const date = toDate(t);
  const out: Record<string, string> = {};
  for (const p of zoned.formatToParts(date)) out[p.type] = p.value;
  // Every zone offset in use is whole minutes, so the milliseconds are the same in any zone.
  const millis = String(((date.getTime() % 1000) + 1000) % 1000).padStart(3, "0");
  return {
    year: out.year ?? "",
    month: out.month ?? "",
    day: out.day ?? "",
    hour: out.hour ?? "",
    minute: out.minute ?? "",
    second: out.second ?? "",
    millis,
  };
}

/** "10:05" in BRT. */
export function hhmm(t: Instant): string {
  const p = parts(t);
  return `${p.hour}:${p.minute}`;
}

/** "10:05:07" in BRT. */
export function clock(t: Instant): string {
  const p = parts(t);
  return `${p.hour}:${p.minute}:${p.second}`;
}

/** "10:05:07.250" in BRT: the tapes' rows. */
export function clockMs(t: Instant): string {
  const p = parts(t);
  return `${p.hour}:${p.minute}:${p.second}.${p.millis}`;
}

/** "17/12 21:00" in BRT (day/month, as the owner reads dates). */
export function dayTime(t: Instant, seconds = false): string {
  const p = parts(t);
  return `${p.day}/${p.month} ${p.hour}:${p.minute}${seconds ? `:${p.second}` : ""}`;
}

/** The exact time in UTC, for a tooltip: "2026-12-18 13:05:07.250 UTC". */
export function utcExact(t: Instant): string {
  const iso = toDate(t).toISOString();
  return `${iso.slice(0, 10)} ${iso.slice(11, 23)} UTC`;
}

/** "13:05" in UTC. */
function utcHhmm(t: Instant): string {
  return toDate(t).toISOString().slice(11, 16);
}

/** A UTC rule's time in both zones: "21:00 BRT (00:00 UTC)". */
export function bothZones(t: Instant): string {
  return `${hhmm(t)} ${ZONE_LABEL} (${utcHhmm(t)} UTC)`;
}

/** A rule's UTC time of day ("00:00", "08:00") in both zones: "21:00 BRT (00:00 UTC)". Read on
 * today's UTC date, so a change of the zone's law shows from the day it applies. */
export function utcRule(utcTime: string, day: string = new Date().toISOString().slice(0, 10)): string {
  return bothZones(`${day}T${utcTime}:00Z`);
}

/** The books' reset, 00:00 UTC: "21:00 BRT (00:00 UTC)". */
export const BOOKS_RESET = utcRule("00:00");

const weekdayName = new Intl.DateTimeFormat("en-GB", { timeZone: DISPLAY_ZONE, weekday: "long" });

/** The week's reset, Monday 00:00 UTC, in both zones: "Sunday 21:00 BRT (Monday 00:00 UTC)". */
export const WEEK_RESET = (() => {
  const monday = "2026-12-21T00:00:00Z"; // any Monday
  return `${weekdayName.format(new Date(monday))} ${hhmm(monday)} ${ZONE_LABEL} (Monday ${utcHhmm(monday)} UTC)`;
})();

/** Where the day's cumulative delta counts from (#113): the UTC day's start in both zones,
 * "21:00 BRT (00:00 UTC)", or a later start in BRT, "11:02 BRT" (the server started counting
 * after midnight). Null: the day's start. */
export function sinceLabel(since: string | null): string {
  if (since === null || /T00:00:00(\.000)?Z$/.test(since)) return BOOKS_RESET;
  return `${hhmm(since)} ${ZONE_LABEL}`;
}

// --- Lightweight Charts -------------------------------------------------------------------------
// The charts get UTC timestamps and keep them (the candles' boundaries are UTC); only their
// labels are formatted here, through `localization.timeFormatter` (the crosshair) and
// `timeScale.tickMarkFormatter` (the axis).

function chartSeconds(time: Time | number): number {
  if (typeof time === "number") return time;
  if (typeof time === "string") return Date.parse(`${time}T00:00:00Z`) / 1000;
  return Date.UTC(time.year, time.month - 1, time.day) / 1000;
}

/** The crosshair's label: "17/12 21:00 BRT", with seconds on the 30 s chart. */
export function crosshairTime(seconds: boolean): (time: Time | number) => string {
  return (time) => `${dayTime(chartSeconds(time), seconds)} ${ZONE_LABEL}`;
}

/** The time axis' labels. The chart picks its ticks on UTC days, so a day, month or year tick
 * falls at 00:00 UTC: it reads "17/12 21:00", the BRT date and time of that UTC midnight. */
export function tickMark(time: Time | number, tickMarkType: TickMarkType): string {
  const t = chartSeconds(time);
  if (tickMarkType === TickMarkType.TimeWithSeconds) return clock(t);
  if (tickMarkType === TickMarkType.Time) return hhmm(t);
  return dayTime(t);
}
