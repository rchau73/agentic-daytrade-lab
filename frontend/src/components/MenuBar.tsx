import type { MouseEvent } from "react";
import { HELP_PATH, navigate, ROUTES, type RouteId } from "../lib/route";

/** The menu bar (#154): Overview · Detail · Performance · Research (#180) · Settings (#166). Real links, so Tab, Enter, a middle
 * click and "open in a new tab" all work; a plain click changes the page without a reload. The
 * current page is marked with `aria-current` and an underline, not by colour alone. On the
 * Overview at desktop widths, "Reset layout" (#156) puts its panels back where they start.
 * #372: "? Help" is last, at the right end (the `?` key opens it too). */
export function MenuBar({ current, onResetLayout }: { current: RouteId; onResetLayout?: () => void }) {
  const onClick = (path: string) => (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(path);
  };
  return (
    <nav aria-label="Pages" className="flex flex-wrap items-center gap-x-1 rounded-[var(--radius-card)] border border-line bg-surface px-2">
      <span className="mr-2 text-[12px] font-semibold text-muted">ADL monitor</span>
      {ROUTES.map((route) => {
        const here = route.id === current;
        return (
          <a
            key={route.id}
            href={route.path}
            onClick={onClick(route.path)}
            aria-current={here ? "page" : undefined}
            data-testid={`nav-${route.id}`}
            className={`inline-flex min-h-[36px] items-center border-b-2 px-2 text-[13px] sm:px-3 ${
              here ? "border-info font-semibold text-text" : "border-transparent text-muted hover:text-text"
            }`}
          >
            {route.label}
          </a>
        );
      })}
      <span className="ml-auto flex items-center gap-1">
        {onResetLayout && (
          <button
            type="button"
            onClick={onResetLayout}
            title="Puts the Overview's panels back where they start, at this width and every other, and every chart's zoom; saved on this device only."
            data-testid="reset-layout"
            className="min-h-[28px] rounded-full border border-line px-3 text-[12px] text-muted hover:text-text"
          >
            Reset layout
          </button>
        )}
        <a
          href={HELP_PATH}
          onClick={onClick(HELP_PATH)}
          aria-current={current === "help" ? "page" : undefined}
          aria-keyshortcuts="?"
          title="The guide, in English or Portuguese (key ?)"
          data-testid="nav-help"
          className={`inline-flex min-h-[36px] items-center border-b-2 px-2 text-[13px] sm:px-3 ${
            current === "help" ? "border-info font-semibold text-text" : "border-transparent text-muted hover:text-text"
          }`}
        >
          ? Help
        </a>
      </span>
    </nav>
  );
}
