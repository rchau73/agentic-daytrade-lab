"""Embedders behind LangChain's `Embeddings` interface: the local model, and a fake for CI.

`SentenceTransformerEmbeddings` is the real one (a small local PyTorch model, no API, no cost).
`HashingEmbeddings` is a deterministic bag of words: no model, no download, no randomness, so
the tests and CI exercise the whole pipeline in milliseconds. It is a fair lexical baseline,
not a semantic one: the real model's quality is measured by the opt-in eval (`-m embeddings`).
"""

import hashlib
import itertools
import math
import re
from typing import Any

from langchain_core.embeddings import Embeddings

DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

_WORD = re.compile(r"[a-z0-9]+(?:[.:][0-9]+)*")
_STOPWORD_TEXT = """
    a about after all also an and any are as at be been before being but by can could did
    do does done each for from had has have how i if in into is it its may more most must no not of
    on once one only or other our own same should so some such than that the their them then there
    these they this those to too under until up very was we were what when where which while who
    why will with would you your"""
_STOPWORDS = frozenset(_STOPWORD_TEXT.split())


def words(text: str) -> list[str]:
    """Lower-case words without stopwords, with a plural `s` dropped so "walls" meets "wall"."""
    out = []
    for word in _WORD.findall(text.lower()):
        if word in _STOPWORDS:
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        out.append(word)
    return out


def _bucket(token: str, dims: int) -> int:
    # hashlib, not hash(): Python salts hash() per process, which would change every vector.
    return int.from_bytes(hashlib.blake2b(token.encode(), digest_size=8).digest(), "big") % dims


class HashingEmbeddings(Embeddings):
    """Feature hashing of words and word pairs into a unit vector.

    Word pairs (bigrams) keep a little order: "daily target" is not "target daily".
    The weight is 1 + log(count), so a word repeated in a long section does not drown the rest.
    """

    def __init__(self, dims: int = 1024) -> None:
        self.dims = dims

    def _embed(self, text: str) -> list[float]:
        tokens = words(text)
        counts: dict[int, float] = {}
        for token in [*tokens, *(f"{a} {b}" for a, b in itertools.pairwise(tokens))]:
            i = _bucket(token, self.dims)
            counts[i] = counts.get(i, 0.0) + 1.0
        vector = [0.0] * self.dims
        for i, count in counts.items():
            vector[i] = 1.0 + math.log(count)
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)


class SentenceTransformerEmbeddings(Embeddings):
    """A local sentence-transformers model (needs the `rag-embed` extra).

    The first use downloads the model (about 90 MB for all-MiniLM-L6-v2) into the Hugging Face
    cache; later runs read the cache and work offline.
    """

    def __init__(self, model_name: str = DEFAULT_MODEL, **model_kwargs: Any) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self._model = SentenceTransformer(model_name, **model_kwargs)

    def _encode(self, texts: list[str]) -> list[list[float]]:
        # Normalised, so the cosine similarity the store computes is a plain dot product.
        vectors = self._model.encode(
            texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False
        )
        return [[float(x) for x in row] for row in vectors]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._encode([text])[0]
