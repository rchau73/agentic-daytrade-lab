import { describe, expect, it } from "vitest";
import { ROUTES, routeOf } from "./route";

describe("the routes (#154)", () => {
  it("maps each path to its page; anything else is the Overview", () => {
    expect(routeOf("/")).toBe("overview");
    expect(routeOf("/detail")).toBe("detail");
    expect(routeOf("/detail/")).toBe("detail");
    expect(routeOf("/performance")).toBe("performance");
    expect(routeOf("/settings")).toBe("settings");
    expect(routeOf("/nowhere")).toBe("overview");
    expect(routeOf("")).toBe("overview");
  });

  it("#372: /help and /help/<chapter> are the Help page", () => {
    expect(routeOf("/help")).toBe("help");
    expect(routeOf("/help/")).toBe("help");
    expect(routeOf("/help/auto-test-paused")).toBe("help");
    expect(routeOf("/helpful")).toBe("overview");
  });

  it("names the menu in its order", () => {
    expect(ROUTES.map((r) => r.label)).toEqual(["Overview", "Detail", "Performance", "Research", "Settings"]);
  });
});
