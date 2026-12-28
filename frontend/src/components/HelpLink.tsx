// The contextual "?" (#372): beside a status chip or a panel title, a 28 px "?" (a 44 px touch
// target) opens two lines from the guide and a deep link to the section, in the saved language.
// The link changes the page without a reload, so the Overview's streams keep their state.
import { useCallback, useState, type MouseEvent } from "react";
import { helpUrl, loadHelpLang, section } from "../lib/guide";
import { GUIDE } from "../lib/guideFiles";
import { navigate } from "../lib/route";
import { Popover } from "./Popover";

function target(to: string) {
  const [id, anchor = ""] = to.split("#");
  const lang = loadHelpLang(window.localStorage, window.navigator.language);
  const chapter = GUIDE[lang].find((c) => c.id === id) ?? null;
  return { lang, chapter, view: chapter ? section(chapter, anchor || chapter.id) : null };
}

function go(to: string, then?: () => void) {
  return (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    then?.();
    navigate(helpUrl(to));
  };
}

/** The "?" button and its popover. `to` is a help link, "chapter#anchor"; `name` is what it
 * helps with, for its accessible name ("Help: Day P&L"). */
export function HelpLink({ to, name, className = "inline-flex", align = "left" }: { to: string; name: string; className?: string; align?: "left" | "right" }) {
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const { lang, chapter, view } = open ? target(to) : { lang: null, chapter: null, view: null };
  return (
    <span className={`shrink-0 ${className}`}>
      <Popover
        open={open}
        onOpen={() => setOpen(true)}
        onClose={close}
        testId={`help-${to.replace("#", "-")}`}
        panelLabel={`Help: ${name}`}
        buttonLabel={`Help: ${name}`}
        buttonTitle={`Help: ${name}`}
        align={align}
        width="w-[300px]"
        buttonClass="group -my-[12px] inline-flex size-[44px] items-center justify-center rounded-full focus-visible:outline-none"
        button={
          <span
            aria-hidden
            className="inline-flex size-[28px] items-center justify-center rounded-full border border-line text-[13px] font-semibold text-muted group-hover:text-text group-focus-visible:outline-2 group-focus-visible:outline-info"
          >
            ?
          </span>
        }
      >
        {open && (
          <div lang={lang ?? undefined} className="flex flex-col gap-1">
            <p className="text-[13px] font-semibold text-text">{view?.title ?? name}</p>
            {view?.summary && <p className="line-clamp-3 text-[12px] text-muted">{view.summary}</p>}
            <a
              href={helpUrl(to)}
              onClick={go(to, close)}
              className="inline-flex min-h-[28px] items-center text-[12px] text-info underline"
              data-testid="help-link-go"
            >
              Help › {chapter?.title ?? "Guide"}
              {view && view.anchor !== chapter?.id ? ` › ${view.title}` : ""} →
            </a>
          </div>
        )}
      </Popover>
    </span>
  );
}

/** A plain "? Help: …" link: the last line of each status chip's popover (a "?" beside the chips
 * would widen the strip, wrap it and push the charts down). */
export function HelpText({ to, name }: { to: string; name: string }) {
  return (
    <a href={helpUrl(to)} onClick={go(to)} className="inline-flex min-h-[44px] items-center text-[12px] text-info underline" data-testid="help-text-go">
      ? Help: {name} →
    </a>
  );
}
