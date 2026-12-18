"""Qdrant in local mode: no server, the index lives in a folder (or in memory for tests).

Needs the `rag` extra. Local mode locks its folder, so one process at a time opens an index:
stop `adl-rag serve` before running `adl-rag index` on the same path.
"""

import uuid
from collections.abc import Sequence
from pathlib import Path

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

from agentic_daytrade_lab.rag.chunks import Chunk
from agentic_daytrade_lab.rag.store import Hit

COLLECTION = "corpus"
_IDS = uuid.UUID("6f1c2b0e-22e6-4c8a-9a52-0d7d1a0b0022")  # namespace for stable point ids


class QdrantVectorStore:
    """`VectorStore` on Qdrant. `path=None` keeps the index in memory."""

    def __init__(self, path: Path | None = None, collection: str = COLLECTION) -> None:
        if path is not None:
            path.mkdir(parents=True, exist_ok=True)
        self._client = QdrantClient(path=str(path)) if path else QdrantClient(location=":memory:")
        self._collection = collection

    def replace(self, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> None:
        if len(chunks) != len(vectors):
            raise ValueError(f"{len(chunks)} chunks but {len(vectors)} vectors")
        if self._client.collection_exists(self._collection):
            self._client.delete_collection(self._collection)
        if not chunks:
            return
        self._client.create_collection(
            self._collection,
            vectors_config=VectorParams(size=len(vectors[0]), distance=Distance.COSINE),
        )
        points = [
            PointStruct(
                id=str(uuid.uuid5(_IDS, f"{chunk.file}#{i}")),
                vector=list(vector),
                payload={
                    "file": chunk.file,
                    "heading": chunk.heading,
                    "date": chunk.date,
                    "text": chunk.text,
                },
            )
            for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True))
        ]
        self._client.upsert(self._collection, points=points)

    def search(self, vector: Sequence[float], k: int) -> list[Hit]:
        if not self._client.collection_exists(self._collection):
            return []
        result = self._client.query_points(
            self._collection, query=list(vector), limit=k, with_payload=True
        )
        return [
            Hit(
                Chunk(
                    file=str(p["file"]),
                    heading=str(p["heading"]),
                    date=p["date"],
                    text=str(p["text"]),
                ),
                point.score,
            )
            for point in result.points
            if (p := point.payload) is not None
        ]

    def count(self) -> int:
        if not self._client.collection_exists(self._collection):
            return 0
        return self._client.count(self._collection).count

    def close(self) -> None:
        self._client.close()
