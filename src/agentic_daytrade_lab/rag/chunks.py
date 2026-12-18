"""Split the Markdown corpus into chunks, one per heading, each keeping its file, heading and date.

A heading is the unit because the owner's documents are written that way: one decision, one
rule table or one ADR section under each heading. A citation then points at a place a person can
open, not at an arbitrary window of characters.
"""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

SOURCES = ("docs/product", "docs/adr")
"""Folders indexed, relative to the repository root. `docs/product` includes `decisions/`."""

MAX_CHARS = 1500
"""A longer section is cut at paragraph breaks. Small embedding models read about 256 tokens
(all-MiniLM-L6-v2 truncates there), so a long PRD section would otherwise lose its tail."""

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_DATE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
DATE_LINES = 8
"""A document's date is the first ISO date in its first lines: `- Date:` in ADRs and decisions,
the version line in the PRD, the title of an owner's-answers file."""


@dataclass(frozen=True)
class Chunk:
    file: str  # repository-relative, POSIX: what a citation shows
    heading: str  # the heading trail, e.g. "E3 · The constitution"
    date: str | None  # the document's date (YYYY-MM-DD), None if it has none
    text: str

    @property
    def embed_text(self) -> str:
        """What the embedder reads: the heading belongs to the meaning of the section."""
        return f"{self.heading}\n\n{self.text}"


def document_date(text: str, file_name: str) -> str | None:
    """The first ISO date near the top of the file, else a date in its name, else None."""
    head = "\n".join(text.splitlines()[:DATE_LINES])
    found = _DATE.search(head) or _DATE.search(file_name)
    return found.group(1) if found else None


def sections(text: str) -> Iterator[tuple[list[str], str]]:
    """Yield (heading trail, body) per heading. A `#` inside a code fence is not a heading."""
    trail: list[str] = []
    body: list[str] = []
    fenced = False
    for line in _COMMENT.sub("", text).splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        heading = None if fenced else _HEADING.match(line)
        if heading is None:
            body.append(line)
            continue
        yield list(trail), "\n".join(body).strip()
        level = len(heading.group(1))
        trail = [*trail[: level - 1], heading.group(2)]
        body = []
    yield list(trail), "\n".join(body).strip()


def split_long(text: str, limit: int = MAX_CHARS) -> list[str]:
    """Cut at blank lines into pieces of at most about `limit` characters.

    A single paragraph longer than the limit stays whole: cutting a table row in half
    would make both halves unreadable.
    """
    pieces: list[str] = []
    current = ""
    for paragraph in re.split(r"\n\s*\n", text):
        if current and len(current) + len(paragraph) + 2 > limit:
            pieces.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        pieces.append(current)
    return pieces


def split_markdown(text: str, file: str) -> list[Chunk]:
    """Chunks of one Markdown document. A heading with no body of its own is skipped; its title
    still reaches the chunks below it through their heading trail."""
    date = document_date(text, Path(file).name)
    chunks: list[Chunk] = []
    for trail, body in sections(text):
        if not body:
            continue
        heading = " > ".join(trail) if trail else Path(file).stem
        chunks.extend(Chunk(file, heading, date, piece) for piece in split_long(body))
    return chunks


def corpus_files(root: Path, sources: Iterable[str] = SOURCES) -> list[Path]:
    """Every Markdown file under the sources, sorted so an index is reproducible."""
    return sorted({p for source in sources for p in (root / source).rglob("*.md")})


def load_corpus(root: Path, sources: Iterable[str] = SOURCES) -> list[Chunk]:
    return [
        chunk
        for path in corpus_files(root, sources)
        for chunk in split_markdown(
            path.read_text(encoding="utf-8"), path.relative_to(root).as_posix()
        )
    ]
