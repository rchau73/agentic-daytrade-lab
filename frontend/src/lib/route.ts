// The page's routes (#154, #166, #180): Overview `/`, Detail `/detail`, Performance
// `/performance`, Research `/research`, Settings `/settings`.
//
// Client-side: a link changes the URL with `history.pushState` and nothing reloads, so the
// Overview's charts and streams keep their state while another page shows. The server answers
// every route with the same index.html, so a reload or a shared link opens the right page.
import { useSyncExternalStore } from "react";

export type RouteId = "overview" | "detail" | "performance" | "research" | "settings";

export const ROUTES: readonly { id: RouteId; path: string; label: string }[] = [
  { id: "overview", path: "/", label: "Overview" },
  { id: "detail", path: "/detail", label: "Detail" },
  { id: "performance", path: "/performance", label: "Performance" },
  { id: "research", path: "/research", label: "Research" },
  { id: "settings", path: "/settings", label: "Settings" },
];

/** The route of a URL path; an unknown path is the Overview (the server serves only these). */
export function routeOf(pathname: string): RouteId {
  const path = pathname.replace(/\/+$/, "") || "/";
  return ROUTES.find((r) => r.path === path)?.id ?? "overview";
}

const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener("popstate", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("popstate", listener);
  };
}

/** Go to `url` (a path, with a query if any) without reloading the page. */
export function navigate(url: string, replace = false): void {
  if (url === `${window.location.pathname}${window.location.search}`) return;
  if (replace) window.history.replaceState(null, "", url);
  else window.history.pushState(null, "", url);
  for (const listener of listeners) listener();
}

/** The current URL's path and query, re-read on every navigation and on Back/Forward. */
export function useLocation(): { route: RouteId; search: string } {
  const href = useSyncExternalStore(subscribe, () => `${window.location.pathname}${window.location.search}`);
  const url = new URL(href, "http://page");
  return { route: routeOf(url.pathname), search: url.search };
}
