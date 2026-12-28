// The Help page (#372, design direction A, approved 2026-12-28): the guide's chapters in English
// or Portuguese (pt-BR), bundled with the page (`lib/guideFiles.ts`), a search over them, and a
// switch for the language remembered on this device. The monitor's own words stay English: the
// guide quotes them. Nothing here talks to the server: it only reads the bundled chapters.
import { Fragment, useEffect, useState, type MouseEvent, type ReactNode } from "react";
import {
  helpTarget,
  HELP_LANGS,
  LANG_NAME,
  loadHelpLang,
  saveHelpLang,
  searchGuide,
  section,
  type Block,
  type Chapter,
  type HelpLang,
  type Inline,
  type ListItem,
} from "../lib/guide";
import { GUIDE } from "../lib/guideFiles";
import { HELP_PATH, navigate } from "../lib/route";

const CARD = "rounded-[var(--radius-card)] border border-line bg-surface";

/** The words of the page around the guide, in the guide's language. */
const WORDS: Record<HelpLang, Record<"chapters" | "search" | "results" | "none" | "moved" | "chapterMoved" | "prev" | "next" | "intro", string>> = {
  en: {
    chapters: "Chapters",
    search: "Search the guide",
    results: "Results",
    none: "Nothing found.",
    moved: "This section moved: here is the chapter.",
    chapterMoved: "This chapter moved: here are the chapters.",
    prev: "Previous",
    next: "Next",
    intro: "How to operate the monitor, in short chapters. Start with 00, then Training (07).",
  },
  "pt-BR": {
    chapters: "Capítulos",
    search: "Buscar no guia",
    results: "Resultados",
    none: "Nada encontrado.",
    moved: "Esta seção mudou de lugar: aqui está o capítulo.",
    chapterMoved: "Este capítulo mudou de lugar: aqui estão os capítulos.",
    prev: "Anterior",
    next: "Próximo",
    intro: "Como operar o monitor, em capítulos curtos. Comece pelo 00 e depois o Treinamento (07).",
  },
};

function linkTo(url: string) {
  return (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(url);
  };
}

const chapterUrl = (id: string, anchor?: string) => `${HELP_PATH}/${id}${anchor ? `#${anchor}` : ""}`;

function InlineView({ inline, chapter }: { inline: readonly Inline[]; chapter: Chapter | null }) {
  return (
    <>
      {inline.map((x, i) => {
        if (x.kind === "text") return <Fragment key={i}>{x.text}</Fragment>;
        if (x.kind === "code") {
          return (
            <code key={i} className="rounded bg-line/60 px-1 text-[0.92em]">
              {x.text}
            </code>
          );
        }
        if (x.kind === "strong") {
          return (
            <strong key={i} className="font-semibold text-text">
              <InlineView inline={x.children} chapter={chapter} />
            </strong>
          );
        }
        if (x.href.startsWith("https://")) {
          return (
            <a key={i} href={x.href} target="_blank" rel="noreferrer noopener" className="text-info underline">
              <InlineView inline={x.children} chapter={chapter} />
            </a>
          );
        }
        const url = x.href.startsWith("#") && chapter ? chapterUrl(chapter.id, x.href.slice(1)) : x.href;
        return (
          <a key={i} href={url} onClick={linkTo(url)} className="text-info underline">
            <InlineView inline={x.children} chapter={chapter} />
          </a>
        );
      })}
    </>
  );
}

function Items({ items, ordered, chapter }: { items: readonly ListItem[]; ordered: boolean; chapter: Chapter }) {
  const Tag = ordered ? "ol" : "ul";
  return (
    <Tag className={`flex flex-col gap-1 pl-5 ${ordered ? "list-decimal" : "list-disc"}`}>
      {items.map((item, i) => (
        <li key={i}>
          <InlineView inline={item.inline} chapter={chapter} />
          {item.children.length > 0 && <Items items={item.children} ordered={false} chapter={chapter} />}
        </li>
      ))}
    </Tag>
  );
}

const HEADING_CLASS = { 1: "text-[20px] font-semibold", 2: "mt-4 text-[16px] font-semibold", 3: "mt-2 text-[14px] font-semibold" } as const;

function BlockView({ block, chapter }: { block: Block; chapter: Chapter }) {
  switch (block.kind) {
    case "heading": {
      const Tag = (["h1", "h2", "h3"] as const)[block.level - 1] ?? "h3";
      return (
        <Tag id={block.id ? `help-${block.id}` : undefined} className={`scroll-mt-2 text-text ${HEADING_CLASS[block.level]}`} data-anchor={block.id ?? undefined}>
          <InlineView inline={block.inline} chapter={chapter} />
        </Tag>
      );
    }
    case "paragraph":
      return (
        <p>
          <InlineView inline={block.inline} chapter={chapter} />
        </p>
      );
    case "list":
      return <Items items={block.items} ordered={block.ordered} chapter={chapter} />;
    case "note":
      return (
        <p className="rounded-[var(--radius-card)] border border-dashed border-info/60 bg-info/10 px-3 py-2 text-[13px]" role="note">
          <InlineView inline={block.inline} chapter={chapter} />
        </p>
      );
  }
}

function ChapterNav({ chapters, current, words }: { chapters: readonly Chapter[]; current: string | null; words: (typeof WORDS)["en"] }) {
  return (
    <nav aria-label={words.chapters}>
      <ol className="flex flex-col">
        {chapters.map((c) => (
          <li key={c.id}>
            <a
              href={chapterUrl(c.id)}
              onClick={linkTo(chapterUrl(c.id))}
              aria-current={c.id === current ? "page" : undefined}
              data-testid={`help-chapter-${c.id}`}
              className={`flex min-h-[36px] items-center gap-2 border-l-2 px-2 text-[13px] ${
                c.id === current ? "border-info font-semibold text-text" : "border-transparent text-muted hover:text-text"
              }`}
            >
              <span className="tabular-nums">{c.number}</span> {c.title}
            </a>
          </li>
        ))}
      </ol>
    </nav>
  );
}

/** The page: the chapters (a column on a desktop, "Chapters ▾" on a phone), the language switch,
 * the search, and the chapter or the list of chapters. */
export function HelpPage({ path, hash }: { path: string; hash: string }) {
  const [lang, setLang] = useState<HelpLang>(() => loadHelpLang(window.localStorage, window.navigator.language));
  const [query, setQuery] = useState("");
  const words = WORDS[lang];
  const chapters = GUIDE[lang];
  const target = helpTarget(path, hash);
  const chapter = target.chapter ? (chapters.find((c) => c.id === target.chapter) ?? null) : null;
  const anchorMissing = chapter !== null && target.anchor !== null && !chapter.anchors.includes(target.anchor);
  const searching = query.trim() !== "";
  const hits = searching ? searchGuide(chapters, query) : [];

  useEffect(() => {
    const el = target.anchor ? document.getElementById(`help-${target.anchor}`) : null;
    if (el) el.scrollIntoView({ block: "start" });
    else window.scrollTo({ top: 0 });
  }, [chapter?.id, target.anchor, lang]);

  const choose = (next: HelpLang) => {
    setLang(next);
    saveHelpLang(window.localStorage, next);
  };

  let body: ReactNode;
  if (searching) {
    body = (
      <section aria-label={words.results} data-testid="help-results">
        <h1 className="text-[16px] font-semibold">{words.results}</h1>
        {hits.length === 0 ? (
          <p className="text-muted">{words.none}</p>
        ) : (
          <ul className="mt-2 flex flex-col gap-2">
            {hits.map((h) => {
              const url = chapterUrl(h.chapter.id, h.anchor === h.chapter.id ? undefined : h.anchor);
              return (
                <li key={`${h.chapter.id}#${h.anchor}`}>
                  <a
                    href={url}
                    onClick={(event) => {
                      linkTo(url)(event);
                      if (event.defaultPrevented) setQuery("");
                    }}
                    className="text-info underline"
                  >
                    {h.chapter.number} {h.chapter.title} › {h.title}
                  </a>
                  {h.snippet && <p className="text-[12px] text-muted">{h.snippet}</p>}
                </li>
              );
            })}
          </ul>
        )}
      </section>
    );
  } else if (chapter) {
    const at = chapters.indexOf(chapter);
    const prev = chapters[at - 1];
    const next = chapters[at + 1];
    body = (
      <article className="flex flex-col gap-2" data-testid="help-chapter" data-chapter={chapter.id}>
        {anchorMissing && (
          <p className="text-[12px] text-muted" role="status" data-testid="help-moved">
            {words.moved}
          </p>
        )}
        {chapter.blocks.map((b, i) => (
          <BlockView key={i} block={b} chapter={chapter} />
        ))}
        <div className="mt-4 flex justify-between gap-2 border-t border-line pt-2 text-[13px]">
          {prev ? (
            <a href={chapterUrl(prev.id)} onClick={linkTo(chapterUrl(prev.id))} className="text-info underline">
              ← {words.prev}: {prev.title}
            </a>
          ) : (
            <span />
          )}
          {next && (
            <a href={chapterUrl(next.id)} onClick={linkTo(chapterUrl(next.id))} className="text-info underline">
              {words.next}: {next.title} →
            </a>
          )}
        </div>
      </article>
    );
  } else {
    body = (
      <section className="flex flex-col gap-2" data-testid="help-home">
        {target.chapter && (
          <p className="text-[12px] text-muted" role="status" data-testid="help-moved">
            {words.chapterMoved}
          </p>
        )}
        <h1 className="text-[20px] font-semibold">Help</h1>
        <p>{words.intro}</p>
        <ol className="grid gap-2 sm:grid-cols-2">
          {chapters.map((c) => (
            <li key={c.id} className={`${CARD} px-3 py-2`}>
              <a href={chapterUrl(c.id)} onClick={linkTo(chapterUrl(c.id))} className="font-semibold text-info underline">
                {c.number} · {c.title}
              </a>
              <p className="line-clamp-2 text-[12px] text-muted">{section(c, c.id)?.summary}</p>
            </li>
          ))}
        </ol>
      </section>
    );
  }

  return (
    <div className="flex flex-col gap-2 md:flex-row md:items-start" data-testid="help-page">
      <aside className={`${CARD} hidden w-[240px] shrink-0 py-2 md:block`}>
        <ChapterNav chapters={chapters} current={chapter?.id ?? null} words={words} />
      </aside>
      <details className={`${CARD} px-2 md:hidden`} data-testid="help-chapters-menu">
        <summary className="flex min-h-[44px] cursor-pointer items-center text-[13px]">{words.chapters} ▾</summary>
        <ChapterNav chapters={chapters} current={chapter?.id ?? null} words={words} />
      </details>
      <div className="flex min-w-0 max-w-[760px] flex-1 flex-col gap-2">
        <div className={`${CARD} flex flex-wrap items-center gap-2 px-3 py-2`}>
          <div role="group" aria-label="Language of the guide" className="flex gap-1">
            {HELP_LANGS.map((l) => (
              <button
                key={l}
                type="button"
                aria-pressed={l === lang}
                onClick={() => choose(l)}
                data-testid={`help-lang-${l}`}
                className={`min-h-[36px] rounded-full border px-3 text-[12px] ${l === lang ? "border-info bg-info/15 font-semibold text-text" : "border-line text-muted hover:text-text"}`}
              >
                {LANG_NAME[l]}
              </button>
            ))}
          </div>
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={words.search}
            aria-label={words.search}
            data-testid="help-search"
            className="ml-auto min-h-[36px] w-full min-w-0 rounded-full border border-line bg-bg px-3 text-[13px] sm:w-[260px]"
          />
        </div>
        <div lang={lang} className={`${CARD} min-w-0 overflow-x-auto px-4 py-3 text-[14px] leading-relaxed`} data-testid="help-content">
          {body}
        </div>
      </div>
    </div>
  );
}
