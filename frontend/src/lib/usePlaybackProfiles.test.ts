// #396: both profiles as of the playback time, read once a 30 s step.
import { afterEach, describe, expect, it, vi } from "vitest";
import { profileStep, readProfilesAt } from "./usePlaybackProfiles";

afterEach(() => vi.unstubAllGlobals());

describe("the playback's profiles (#396)", () => {
  it("takes the playback time to its 30 s step", () => {
    const t = Date.parse("2026-12-18T14:00:29Z") / 1000;
    expect(profileStep(t)).toBe(Date.parse("2026-12-18T14:00:00Z") / 1000);
    expect(profileStep(t + 1)).toBe(Date.parse("2026-12-18T14:00:30Z") / 1000);
  });

  it("reads both routes at that time, and a failed one as nothing", async () => {
    const urls: string[] = [];
    vi.stubGlobal("fetch", (url: string) => {
      urls.push(url);
      if (url.includes("/day")) return Promise.resolve({ ok: false, status: 500 });
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ found: true }) });
    });
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const step = Date.parse("2026-12-18T14:00:00Z") / 1000;
    const got = await readProfilesAt(step);
    expect(urls.sort()).toEqual([
      "/api/volume-profile/day?at=2026-12-18T14%3A00%3A00.000Z",
      "/api/volume-profile?at=2026-12-18T14%3A00%3A00.000Z",
    ]);
    expect(got).toEqual({ step, swing: { found: true }, day: null });
    expect(warn).toHaveBeenCalledOnce();
    warn.mockRestore();
  });
});
