import { describe, expect, it } from "vitest";
import {
  buildGuide,
  guideProblems,
  helpTarget,
  helpUrl,
  HELP_LANG_KEY,
  HELP_LANGS,
  loadHelpLang,
  parseBlocks,
  parseInline,
  resolves,
  saveHelpLang,
  searchGuide,
  section,
} from "./guide";
import { GUIDE } from "./guideFiles";

// Every source file of the page, as text: the helpLink() calls are read from them.
const SOURCES = import.meta.glob<string>(["../**/*.ts", "../**/*.tsx", "!../**/*.test.ts"], {
  query: "?raw",
  import: "default",
  eager: true,
});

const chapter = (id: string, anchors: string[]) =>
  [
    "---",
    `id: ${id}`,
    "title: A chapter",
    "covers:",
    "  - frontend/src/App.tsx",
    "checked: 2026-12-28",
    "---",
    "",
    `# 04 · A chapter {#${id}}`,
    "",
    "Some words.",
    ...anchors.flatMap((a) => ["", `## Section ${a} {#${a}}`, "", `About ${a}.`]),
  ].join("\n");

describe("the guide's parity (#372, runs in CI)", () => {
  it("has the chapters 00 to 10 in both languages", () => {
    for (const lang of HELP_LANGS) {
      expect(GUIDE[lang].map((c) => c.number)).toEqual(["00", "01", "02", "03", "04", "05", "06", "07", "08", "09", "10"]);
    }
  });

  it("every chapter is in both languages, with the same anchors in the same order, and none is empty", () => {
    expect(guideProblems(GUIDE)).toEqual([]);
  });

  it("every helpLink() in frontend/src resolves in both languages", () => {
    const calls = Object.entries(SOURCES).flatMap(([path, text]) =>
      [...text.matchAll(/helpLink\(\s*"([^"]+)"\s*\)/g)].map((m) => ({ path, target: m[1]! })),
    );
    expect(calls.length).toBeGreaterThan(10);
    const broken = calls.filter(({ target }) => HELP_LANGS.some((lang) => !resolves(GUIDE[lang], target)));
    expect(broken).toEqual([]);
    // a helpLink with anything but a string literal could not be checked here
    const dynamic = Object.entries(SOURCES).flatMap(([path, text]) =>
      [...text.matchAll(/helpLink\((?!\s*"[^"]+"\s*\))/g)].map(() => path),
    );
    expect(dynamic.filter((p) => !p.endsWith("/guide.ts"))).toEqual([]);
  });

  it("a missing anchor fails, naming the file and the anchor", () => {
    const guide = buildGuide({
      "docs/guide/en/04-reading-flow.md": chapter("reading-flow", ["tapes", "pulse"]),
      "docs/guide/pt-BR/04-reading-flow.md": chapter("reading-flow", ["tapes"]),
    });
    expect(guideProblems(guide)).toEqual(["pt-BR/04-reading-flow.md: anchor #pulse is missing (en has it)"]);
  });

  it("a chapter in one language only, anchors out of order and an empty chapter fail", () => {
    const guide = buildGuide({
      "docs/guide/en/02-auto-test-paused.md": chapter("auto-test-paused", ["auto", "restart"]),
      "docs/guide/pt-BR/02-auto-test-paused.md": chapter("auto-test-paused", ["restart", "auto"]),
      "docs/guide/en/03-manual.md": chapter("manual", []),
      "docs/guide/en/05-empty.md": "---\nid: empty\ntitle: Empty\ncovers:\n  - x\nchecked: 2026-12-28\n---\n\n# 05 · Empty {#empty}\n",
      "docs/guide/pt-BR/05-empty.md": "---\nid: empty\ntitle: Vazio\ncovers:\n  - x\nchecked: 2026-12-28\n---\n\n# 05 · Vazio {#empty}\n",
    });
    const problems = guideProblems(guide);
    expect(problems).toContain("02-auto-test-paused.md: anchor 2 is #auto in en but #restart in pt-BR (not the same order)");
    expect(problems).toContain("pt-BR/03-manual.md: missing (it exists in the other language)");
    expect(problems).toContain("en/05-empty.md: the chapter is empty");
    expect(problems).toContain("pt-BR/05-empty.md: the chapter is empty");
  });

  it("the contextual link of the Auto chip opens the Portuguese section 'O chip Auto'", () => {
    const pt = GUIDE["pt-BR"].find((c) => c.id === "auto-test-paused")!;
    expect(pt.title).toBe("Auto, Teste e pausado");
    expect(section(pt, "auto-chip")?.title).toBe("O chip Auto");
    expect(helpUrl("auto-test-paused#auto-chip")).toBe("/help/auto-test-paused#auto-chip");
  });
});

describe("the markdown subset", () => {
  it("bold, code and links; an unsafe link stays text", () => {
    expect(parseInline("a **b** `c` [d](/help/manual#flatten) [e](javascript:alert(1)) <b>f</b>")).toEqual([
      { kind: "text", text: "a " },
      { kind: "strong", children: [{ kind: "text", text: "b" }] },
      { kind: "text", text: " " },
      { kind: "code", text: "c" },
      { kind: "text", text: " " },
      { kind: "link", href: "/help/manual#flatten", children: [{ kind: "text", text: "d" }] },
      { kind: "text", text: " " },
      { kind: "text", text: "e" },
      { kind: "text", text: ") <b>f</b>" },
    ]);
  });

  it("headings with ids, paragraphs, nested lists, ordered lists and notes", () => {
    const blocks = parseBlocks(
      ["## Title {#title}", "One line", "and its next.", "- a", "  - a1", "- b", "", "1. one", "2. two", "", "> A note", "> on two lines."].join("\n"),
    );
    expect(blocks.map((b) => b.kind)).toEqual(["heading", "paragraph", "list", "list", "note"]);
    expect(blocks[0]).toMatchObject({ level: 2, id: "title" });
    expect(blocks[1]).toEqual({ kind: "paragraph", inline: [{ kind: "text", text: "One line and its next." }] });
    expect(blocks[2]).toMatchObject({ ordered: false, items: [{ children: [{ inline: [{ text: "a1" }] }] }, { children: [] }] });
    expect(blocks[3]).toMatchObject({ ordered: true });
    expect(blocks[4]).toEqual({ kind: "note", inline: [{ kind: "text", text: "A note on two lines." }] });
  });
});

describe("the help language", () => {
  const store = (value: string | null) => ({ getItem: (key: string) => (key === HELP_LANG_KEY ? value : null) });

  it("defaults from the browser: pt* is pt-BR, anything else English", () => {
    expect(loadHelpLang(store(null), "pt-BR")).toBe("pt-BR");
    expect(loadHelpLang(store(null), "pt")).toBe("pt-BR");
    expect(loadHelpLang(store(null), "en-US")).toBe("en");
    expect(loadHelpLang(undefined, undefined)).toBe("en");
  });

  it("the saved choice wins; an unknown one is ignored", () => {
    expect(loadHelpLang(store("en"), "pt-BR")).toBe("en");
    expect(loadHelpLang(store("fr"), "pt-BR")).toBe("pt-BR");
    const saved = new Map<string, string>();
    saveHelpLang({ setItem: (k, v) => saved.set(k, v) }, "pt-BR");
    expect(saved.get(HELP_LANG_KEY)).toBe("pt-BR");
  });
});

describe("help links and search", () => {
  it("reads the chapter and the anchor from the URL", () => {
    expect(helpTarget("/help/manual", "#flatten")).toEqual({ chapter: "manual", anchor: "flatten" });
    expect(helpTarget("/help", "")).toEqual({ chapter: null, anchor: null });
  });

  it("finds a section in either language, accents ignored", () => {
    const en = searchGuide(GUIDE.en, "flatten confirmation");
    expect(en.some((h) => h.chapter.id === "manual" && h.anchor === "flatten")).toBe(true);
    const pt = searchGuide(GUIDE["pt-BR"], "confirmacao flatten");
    expect(pt.some((h) => h.chapter.id === "manual" && h.anchor === "flatten")).toBe(true);
    expect(searchGuide(GUIDE.en, "  ")).toEqual([]);
  });
});
