// The Help guide (#372): the bilingual markdown chapters of `docs/guide/<lang>/NN-slug.md`, bundled
// at build time (`guideFiles.ts`) and parsed here. Pure, so the parser, the parity checks and the
// search are unit-tested without a page.
//
// The renderer is our own on purpose: the guide uses a small subset of markdown (headings with an
// explicit `{#id}`, paragraphs, `-` and `1.` lists one level deep, `>` notes, **bold**, `code` and
// [links](href)). It produces a tree of plain values, never HTML: the page turns it into React
// elements, so a chapter's text can never become markup or script. A link is kept only when it
// points into the guide (`/help/…`, `#…`) or to an https page; anything else stays plain text.

export type HelpLang = "en" | "pt-BR";
export const HELP_LANGS: readonly HelpLang[] = ["en", "pt-BR"];
export const LANG_NAME: Record<HelpLang, string> = { en: "English", "pt-BR": "Português (BR)" };

/** The guide's language, remembered on this device only. */
export const HELP_LANG_KEY = "adl.monitor.helpLang.v1";

export type Inline =
  | { kind: "text"; text: string }
  | { kind: "code"; text: string }
  | { kind: "strong"; children: Inline[] }
  | { kind: "link"; href: string; children: Inline[] };

export interface ListItem {
  inline: Inline[];
  children: ListItem[];
}

export type Block =
  | { kind: "heading"; level: 1 | 2 | 3; id: string | null; inline: Inline[] }
  | { kind: "paragraph"; inline: Inline[] }
  | { kind: "list"; ordered: boolean; items: ListItem[] }
  | { kind: "note"; inline: Inline[] };

export interface Chapter {
  /** The file name, e.g. "02-auto-test-paused.md": the same in both languages. */
  file: string;
  /** "02". */
  number: string;
  /** The front matter's id, e.g. "auto-test-paused": the chapter in a help link. */
  id: string;
  title: string;
  /** The code files the chapter describes: a PR changing one updates the chapter. */
  covers: string[];
  checked: string | null;
  blocks: Block[];
  /** Every heading's `{#id}`, in order. */
  anchors: string[];
}

export type Guide = Record<HelpLang, Chapter[]>;

// --- inline ----------------------------------------------------------------------------------

/** Whether a link may be rendered as one: into the guide, or an https page. */
export function safeHref(href: string): boolean {
  return href.startsWith("/help") || href.startsWith("#") || href.startsWith("https://");
}

/** **bold**, `code` and [text](href); everything else is text. */
export function parseInline(source: string): Inline[] {
  const out: Inline[] = [];
  let text = "";
  const flush = () => {
    if (text) out.push({ kind: "text", text });
    text = "";
  };
  let i = 0;
  while (i < source.length) {
    const rest = source.slice(i);
    if (rest.startsWith("`")) {
      const end = source.indexOf("`", i + 1);
      if (end > i) {
        flush();
        out.push({ kind: "code", text: source.slice(i + 1, end) });
        i = end + 1;
        continue;
      }
    }
    if (rest.startsWith("**")) {
      const end = source.indexOf("**", i + 2);
      if (end > i + 2) {
        flush();
        out.push({ kind: "strong", children: parseInline(source.slice(i + 2, end)) });
        i = end + 2;
        continue;
      }
    }
    if (rest.startsWith("[")) {
      const link = /^\[([^\]]+)\]\(([^)\s]+)\)/.exec(rest);
      if (link) {
        flush();
        const [whole, label = "", href = ""] = link;
        if (safeHref(href)) out.push({ kind: "link", href, children: parseInline(label) });
        else out.push(...parseInline(label));
        i += whole.length;
        continue;
      }
    }
    text += source[i];
    i += 1;
  }
  flush();
  return out;
}

/** The inline's words, without markup. */
export function plainText(inline: readonly Inline[]): string {
  return inline.map((x) => (x.kind === "text" || x.kind === "code" ? x.text : plainText(x.children))).join("");
}

// --- blocks ----------------------------------------------------------------------------------

const HEADING = /^(#{1,3})\s+(.*?)(?:\s+\{#([a-z0-9-]+)\})?\s*$/;
const ITEM = /^(\s*)(-|\d+\.)\s+(.*)$/;

/** The front matter (`---` … `---`): `key: value` lines and `covers:` with `  - path` lines. */
export function parseFrontMatter(raw: string): { meta: Record<string, string>; covers: string[]; body: string } {
  const lines = raw.replace(/\r\n/g, "\n").split("\n");
  const meta: Record<string, string> = {};
  const covers: string[] = [];
  if (lines[0] !== "---") return { meta, covers, body: raw };
  let i = 1;
  let inCovers = false;
  for (; i < lines.length && lines[i] !== "---"; i += 1) {
    const line = lines[i] ?? "";
    const entry = /^\s+-\s+(.+)$/.exec(line);
    if (inCovers && entry?.[1]) {
      covers.push(entry[1].trim());
      continue;
    }
    const pair = /^([a-z]+):\s*(.*)$/.exec(line);
    if (pair?.[1]) {
      inCovers = pair[1] === "covers";
      if (!inCovers) meta[pair[1]] = (pair[2] ?? "").trim();
    }
  }
  return { meta, covers, body: lines.slice(i + 1).join("\n") };
}

export function parseBlocks(body: string): Block[] {
  const blocks: Block[] = [];
  let paragraph: string[] = [];
  let note: string[] = [];
  let list: { ordered: boolean; items: ListItem[] } | null = null;
  const flush = () => {
    if (paragraph.length) blocks.push({ kind: "paragraph", inline: parseInline(paragraph.join(" ")) });
    if (note.length) blocks.push({ kind: "note", inline: parseInline(note.join(" ")) });
    if (list) blocks.push({ kind: "list", ...list });
    paragraph = [];
    note = [];
    list = null;
  };
  for (const line of body.split("\n")) {
    if (!line.trim()) {
      flush();
      continue;
    }
    const heading = HEADING.exec(line);
    if (heading) {
      flush();
      const level = (heading[1] ?? "#").length as 1 | 2 | 3;
      blocks.push({ kind: "heading", level, id: heading[3] ?? null, inline: parseInline(heading[2] ?? "") });
      continue;
    }
    const item = ITEM.exec(line);
    if (item) {
      if (paragraph.length || note.length) flush();
      const nested = (item[1] ?? "").length >= 2;
      const ordered = item[2] !== "-";
      const entry: ListItem = { inline: parseInline(item[3] ?? ""), children: [] };
      const parent = list?.items.at(-1);
      if (nested && parent) parent.children.push(entry);
      else if (list && list.ordered === ordered) list.items.push(entry);
      else {
        flush();
        list = { ordered, items: [entry] };
      }
      continue;
    }
    if (line.startsWith(">")) {
      if (paragraph.length || list) flush();
      note.push(line.replace(/^>\s?/, ""));
      continue;
    }
    if (list || note.length) flush();
    paragraph.push(line.trim());
  }
  flush();
  return blocks;
}

export function parseChapter(file: string, raw: string): Chapter {
  const { meta, covers, body } = parseFrontMatter(raw);
  const blocks = parseBlocks(body);
  const anchors = blocks.flatMap((b) => (b.kind === "heading" && b.id ? [b.id] : []));
  return {
    file,
    number: file.slice(0, 2),
    id: meta.id ?? "",
    title: meta.title ?? "",
    covers,
    checked: meta.checked ?? null,
    blocks,
    anchors,
  };
}

/** The chapters of `files` (path → raw markdown, the paths ending `<lang>/<file>.md`), by language
 * and file name. A file in another folder is ignored. */
export function buildGuide(files: Record<string, string>): Guide {
  const guide: Guide = { en: [], "pt-BR": [] };
  for (const [path, raw] of Object.entries(files)) {
    const match = /([^/]+)\/([^/]+\.md)$/.exec(path);
    const lang = match?.[1] as HelpLang | undefined;
    const file = match?.[2];
    if (!lang || !file || !HELP_LANGS.includes(lang)) continue;
    guide[lang].push(parseChapter(file, raw));
  }
  for (const lang of HELP_LANGS) guide[lang].sort((a, b) => a.file.localeCompare(b.file));
  return guide;
}

// --- the checks the parity test runs (#372) ----------------------------------------------------

/** What is wrong with the guide, in words naming the file and the anchor; empty when all is well:
 * every chapter in both languages, the same id and the same anchors in the same order, a title,
 * `covers:` and `checked:`, no anchor twice in a chapter, and no empty chapter. */
export function guideProblems(guide: Guide): string[] {
  const problems: string[] = [];
  const files = new Set(HELP_LANGS.flatMap((lang) => guide[lang].map((c) => c.file)));
  for (const file of [...files].sort()) {
    const [en, pt] = HELP_LANGS.map((lang) => guide[lang].find((c) => c.file === file));
    for (const lang of HELP_LANGS) {
      const chapter = guide[lang].find((c) => c.file === file);
      if (!chapter) {
        problems.push(`${lang}/${file}: missing (it exists in the other language)`);
        continue;
      }
      const where = `${lang}/${file}`;
      if (!/^\d\d-/.test(file)) problems.push(`${where}: the file name must start with two digits`);
      if (`${chapter.number}-${chapter.id}.md` !== file) problems.push(`${where}: front matter id "${chapter.id}" does not match the file name`);
      if (!chapter.title) problems.push(`${where}: no title in the front matter`);
      if (chapter.covers.length === 0) problems.push(`${where}: no covers: list in the front matter`);
      if (!chapter.checked) problems.push(`${where}: no checked: date in the front matter`);
      const body = chapter.blocks.filter((b) => b.kind !== "heading");
      if (body.length === 0) problems.push(`${where}: the chapter is empty`);
      const first = chapter.blocks[0];
      if (first?.kind !== "heading" || first.level !== 1 || first.id !== chapter.id) {
        problems.push(`${where}: must start with "# … {#${chapter.id}}"`);
      }
      const seen = new Set<string>();
      for (const anchor of chapter.anchors) {
        if (seen.has(anchor)) problems.push(`${where}: anchor #${anchor} appears twice`);
        seen.add(anchor);
      }
      for (const block of chapter.blocks) {
        if (block.kind === "heading" && block.level > 1 && !block.id) {
          problems.push(`${where}: heading "${plainText(block.inline)}" has no {#id}`);
        }
      }
    }
    if (!en || !pt) continue;
    if (en.id !== pt.id) problems.push(`${file}: id "${en.id}" (en) differs from "${pt.id}" (pt-BR)`);
    const length = Math.max(en.anchors.length, pt.anchors.length);
    for (let i = 0; i < length; i += 1) {
      const a = en.anchors[i];
      const b = pt.anchors[i];
      if (a === b) continue;
      if (a !== undefined && !pt.anchors.includes(a)) problems.push(`pt-BR/${file}: anchor #${a} is missing (en has it)`);
      else if (b !== undefined && !en.anchors.includes(b)) problems.push(`en/${file}: anchor #${b} is missing (pt-BR has it)`);
      else problems.push(`${file}: anchor ${i + 1} is #${a ?? "none"} in en but #${b ?? "none"} in pt-BR (not the same order)`);
      break;
    }
  }
  return problems;
}

// --- help links ------------------------------------------------------------------------------

/** A link into the guide: "chapter-id" or "chapter-id#anchor". Every call is checked by the
 * parity test (`guide.test.ts`), so write it as a literal: `helpLink("reading-flow#gate")`. */
export function helpLink(target: string): string {
  return target;
}

/** The page's URL of a help link. */
export function helpUrl(target: string): string {
  const [chapter = "", anchor] = target.split("#");
  return `/help/${chapter}${anchor ? `#${anchor}` : ""}`;
}

/** Whether `target` names a chapter (and an anchor of it) in `chapters`. */
export function resolves(chapters: readonly Chapter[], target: string): boolean {
  const [id, anchor] = target.split("#");
  const chapter = chapters.find((c) => c.id === id);
  return !!chapter && (anchor === undefined || chapter.anchors.includes(anchor));
}

/** The URL path's chapter id and its hash's anchor: "/help/manual" + "#flatten". */
export function helpTarget(path: string, hash: string): { chapter: string | null; anchor: string | null } {
  const match = /^\/help\/([^/]+)\/?$/.exec(path);
  return { chapter: match?.[1] ? decodeURIComponent(match[1]) : null, anchor: hash.replace(/^#/, "") || null };
}

export interface SectionView {
  chapter: Chapter;
  anchor: string;
  title: string;
  /** The section's first lines, plain. */
  summary: string;
}

/** The section under the heading `{#anchor}`: its title and its first paragraph or list item. */
export function section(chapter: Chapter, anchor: string): SectionView | null {
  const at = chapter.blocks.findIndex((b) => b.kind === "heading" && b.id === anchor);
  const heading = chapter.blocks[at];
  if (at < 0 || heading?.kind !== "heading") return null;
  let summary = "";
  for (const block of chapter.blocks.slice(at + 1)) {
    if (block.kind === "heading") break;
    if (block.kind === "list") summary = block.items.map((i) => plainText(i.inline)).slice(0, 2).join(" ");
    else summary = plainText(block.inline);
    if (summary) break;
  }
  return { chapter, anchor, title: plainText(heading.inline), summary };
}

// --- the language ----------------------------------------------------------------------------

/** The saved language, else the browser's: pt* → pt-BR, anything else → en. */
export function loadHelpLang(storage: Pick<Storage, "getItem"> | undefined, browser: string | undefined): HelpLang {
  let saved: string | null = null;
  try {
    saved = storage?.getItem(HELP_LANG_KEY) ?? null;
  } catch (error) {
    console.warn("help language: cannot read the saved choice", error);
  }
  if (saved && HELP_LANGS.includes(saved as HelpLang)) return saved as HelpLang;
  return browser?.toLowerCase().startsWith("pt") ? "pt-BR" : "en";
}

export function saveHelpLang(storage: Pick<Storage, "setItem"> | undefined, lang: HelpLang): void {
  try {
    storage?.setItem(HELP_LANG_KEY, lang);
  } catch (error) {
    console.warn("help language: cannot save the choice", error);
  }
}

// --- search ----------------------------------------------------------------------------------

export interface SearchHit {
  chapter: Chapter;
  anchor: string;
  title: string;
  snippet: string;
}

const fold = (text: string) =>
  text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();

function blockText(block: Block): string {
  if (block.kind === "list") return block.items.map((i) => [plainText(i.inline), ...i.children.map((c) => plainText(c.inline))].join(" ")).join(" ");
  return plainText(block.inline);
}

/** The sections whose title or text holds every word of `query` (accents and case ignored), in
 * the guide's order, at most `limit`. */
export function searchGuide(chapters: readonly Chapter[], query: string, limit = 20): SearchHit[] {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (words.length === 0) return [];
  const hits: SearchHit[] = [];
  for (const chapter of chapters) {
    let current: { anchor: string; title: string; text: string[] } | null = null;
    const close = () => {
      if (!current) return;
      const all = fold(`${current.title} ${current.text.join(" ")}`);
      if (words.every((w) => all.includes(w))) {
        const body = current.text.join(" ");
        const at = fold(body).indexOf(words[0] ?? "");
        const start = Math.max(0, at - 40);
        const snippet = body ? `${start > 0 ? "…" : ""}${body.slice(start, start + 140)}${start + 140 < body.length ? "…" : ""}` : "";
        hits.push({ chapter, anchor: current.anchor, title: current.title, snippet });
      }
    };
    for (const block of chapter.blocks) {
      if (block.kind === "heading" && block.id) {
        close();
        current = { anchor: block.id, title: plainText(block.inline), text: [] };
      } else if (current) current.text.push(blockText(block));
    }
    close();
    if (hits.length >= limit) break;
  }
  return hits.slice(0, limit);
}
