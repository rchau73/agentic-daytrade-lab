"""The `VectorStore` interface, and an in-memory store for tests and small corpora.

The retriever and the API speak only to this interface, so Qdrant (`qdrant_store`, today) can be
replaced by pgvector later without touching them.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from agentic_daytrade_lab.rag.chunks import Chunk


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float  # cosine similarity, higher is closer


class VectorStore(Protocol):
    def replace(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        """Drop everything and store these chunks. A reindex is a full rebuild: the corpus is
        small (hundreds of chunks), and a rebuild never keeps a chunk whose file was deleted."""

    def search(self, vector: Sequence[float], k: int) -> list[Hit]:
        """The `k` closest chunks, best first."""

    def count(self) -> int: ...


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


class InMemoryVectorStore:
    """Exact search by brute force: fine for a few thousand chunks, and nothing to install."""

    def __init__(self) -> None:
        self._rows: list[tuple[Chunk, Sequence[float]]] = []

    def replace(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError(f"{len(chunks)} chunks but {len(vectors)} vectors")
        self._rows = list(zip(chunks, vectors, strict=True))

    def search(self, vector: Sequence[float], k: int) -> list[Hit]:
        hits = [Hit(chunk, cosine(vector, v)) for chunk, v in self._rows]
        return sorted(hits, key=lambda h: h.score, reverse=True)[:k]

    def count(self) -> int:
        return len(self._rows)
