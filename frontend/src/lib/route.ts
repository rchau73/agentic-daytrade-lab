// The page's routes (#154, #166, #180): Overview `/`, Detail `/detail`, Performance
// `/performance`, Research `/research`, Settings `/settings`; #372: Help `/help` and
// `/help/<chapter>#<anchor>`, linked at the right of the menu bar, not in `ROUTES`.
//
// Client-side: a link changes the URL with `history.pushState` and nothing reloads, so the
// Overview's charts and streams keep their state while another page shows. The server answers
// every route with the same index.html, so a reload or a shared link opens the right page.
import { useSyncExternalStore } from "react";

export type RouteId = "overview" | "detail" | "performance" | "research" | "settings" | "help";

export const ROUTES: readonly { id: RouteId; path: string; label: string }[] = [
  { id: "overview", path: "/", label: "Overview" },
  { id: "detail", path: "/detail", label: "Detail" },
  { id: "performance", path: "/performance", label: "Performance" },
  { id: "research", path: "/research", label: "Research" },
  { id: "settings", path: "/settings", label: "Settings" },
];

/** #372: the Help page; `/help/<chapter>` opens a chapter. */
export const HELP_PATH = "/help";

/** The route of a URL path; an unknown path is the Overview (the server serves only these). */
export function routeOf(pathname: string): RouteId {
  const path = pathname.replace(/\/+$/, "") || "/";
  if (path === HELP_PATH || path.startsWith(`${HELP_PATH}/`)) return "help";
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

/** Go to `url` (a path, with a query or a hash if any) without reloading the page. */
export function navigate(url: string, replace = false): void {
  if (url === `${window.location.pathname}${window.location.search}${window.location.hash}`) return;
  if (replace) window.history.replaceState(null, "", url);
  else window.history.pushState(null, "", url);
  for (const listener of listeners) listener();
}

/** The current URL's path, query and hash, re-read on every navigation and on Back/Forward. */
export function useLocation(): { route: RouteId; search: string; path: string; hash: string } {
  const href = useSyncExternalStore(subscribe, () => `${window.location.pathname}${window.location.search}${window.location.hash}`);
  const url = new URL(href, "http://page");
  return { route: routeOf(url.pathname), search: url.search, path: url.pathname, hash: url.hash };
}
