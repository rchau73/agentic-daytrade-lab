"""RAG corpus v0 (#22): chunking, retrieval, cited answers, the hit-rate guard.

Everything here runs in CI with no extra installed: the hashing embedder, the in-memory store
and fake models. Qdrant and the API are in test_rag_qdrant_api.py, the real model and Ragas in
test_rag_eval.py (opt-in).
"""

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableLambda

from agentic_daytrade_lab.rag.answer import NOT_IN_CORPUS, answer, cited
from agentic_daytrade_lab.rag.chunks import load_corpus, split_long, split_markdown
from agentic_daytrade_lab.rag.embeddings import HashingEmbeddings, words
from agentic_daytrade_lab.rag.evaluate import MIN_HITS, golden_set, hit_rate
from agentic_daytrade_lab.rag.retriever import CorpusRetriever, index
from agentic_daytrade_lab.rag.service import HASHING_MIN_SCORE, RagService
from agentic_daytrade_lab.rag.store import InMemoryVectorStore
from tests.conftest import fake

ROOT = Path(__file__).resolve().parents[1]
DAY_BOUNDARY = "docs/product/decisions/2026-12-17-day-boundary.md"
MIDNIGHT = "what happens at 00:00 UTC to open positions?"
OFF_TOPIC = [
    "What is the best recipe for sourdough bread?",
    "How do I configure Kubernetes ingress TLS certificates?",
    "Who painted the Mona Lisa?",
]


def never_called(_: Any) -> BaseMessage:
    raise AssertionError("the model must not be called")


def service(model: Any) -> RagService:
    s = RagService(
        root=ROOT,
        embeddings=HashingEmbeddings(),
        store=InMemoryVectorStore(),
        model=model,
        min_score=HASHING_MIN_SCORE,
    )
    s.reindex()
    return s


@pytest.fixture(scope="module")
def retriever() -> CorpusRetriever:
    store = InMemoryVectorStore()
    embeddings = HashingEmbeddings()
    index(load_corpus(ROOT), embeddings, store)
    return CorpusRetriever(embeddings=embeddings, store=store, min_score=HASHING_MIN_SCORE)


# --- the acceptance scenarios ---------------------------------------------------------------


def test_a_decided_rule_is_cited():
    """Scenario: a decided rule is cited (the answer model is faked; retrieval is real)."""
    rag = service(fake("Positions stay open: 00:00 UTC closes the books, not the positions [1]."))
    top = rag.retriever.invoke(MIDNIGHT)[0]
    assert top.metadata["source"] == DAY_BOUNDARY

    result = rag.ask(MIDNIGHT)
    assert "positions stay open" in result.text.lower()
    assert [c.file for c in result.citations] == [DAY_BOUNDARY]
    assert result.citations[0].date == "2026-12-17"


@pytest.mark.parametrize("question", OFF_TOPIC)
def test_nothing_in_the_corpus(question):
    """Scenario: nothing in the corpus. No chunk is close enough, so no model is even asked."""
    result = service(RunnableLambda(never_called)).ask(question)
    assert result.text == NOT_IN_CORPUS
    assert result.citations == []


def test_retrieval_quality_is_guarded_in_ci(retriever):
    """Scenario: the expected file is in the top 5 for at least 13 of the 15 golden questions."""
    golden = golden_set()
    assert len(golden) == 15
    result = hit_rate(retriever, golden)
    assert result.hits >= MIN_HITS, result.misses


# --- the answer chain -----------------------------------------------------------------------


def test_the_model_may_say_not_in_the_corpus(retriever):
    result = answer(MIDNIGHT, retriever, fake("Not in the corpus."))
    assert result.text == NOT_IN_CORPUS
    assert result.citations == []


def test_an_uncited_reply_gets_one_retry_with_the_reason(retriever):
    seen: list[list[BaseMessage]] = []
    replies = iter(["Positions stay open.", "Positions stay open [1]."])

    def model(messages: list[BaseMessage]) -> BaseMessage:
        seen.append(messages)
        return AIMessage(next(replies))

    result = answer(MIDNIGHT, retriever, RunnableLambda(model))
    assert [c.file for c in result.citations] == [DAY_BOUNDARY]
    assert "cited no source" in str(seen[1][-1].content)


def test_an_answer_that_never_cites_becomes_not_in_the_corpus(retriever):
    result = answer(MIDNIGHT, retriever, fake("Positions stay open.", "They stay open, trust me."))
    assert result.text == NOT_IN_CORPUS
    assert result.citations == []


def test_a_citation_outside_the_sources_does_not_count(retriever):
    docs = retriever.invoke(MIDNIGHT)
    assert cited("see [0] and [99]", docs) == []
    assert [c.file for c in cited("[1] then [1] again", docs)] == [docs[0].metadata["source"]]


def test_a_reasoning_models_scratchpad_is_dropped(retriever):
    reply = "<think>maybe [3]</think>Positions stay open [1]."
    result = answer(MIDNIGHT, retriever, fake(reply))
    assert result.text == "Positions stay open [1]."


def test_the_retriever_returns_the_source_path_and_scores(retriever):
    docs = retriever.invoke(MIDNIGHT)
    assert 1 <= len(docs) <= 5
    for d in docs:
        assert (ROOT / d.metadata["source"]).is_file()
        assert d.metadata["heading"]
        assert d.metadata["score"] >= HASHING_MIN_SCORE
    scores = [d.metadata["score"] for d in docs]
    assert scores == sorted(scores, reverse=True)


def test_every_golden_question_clears_the_score_cut_off(retriever):
    # The cut-off must not turn a real question into "not in the corpus".
    for q in golden_set():
        assert retriever.invoke(q.question), q.question


# --- ingest -----------------------------------------------------------------------------------

DOC = """# 0099. A title

- Status: Accepted
- Date: 2026-12-16

<!-- epic: {"id": "E6"} -->
## Context
Some context.

```bash
# not a heading
echo hi
```

## Decision
### Detail
The detail.
"""


def test_markdown_is_split_by_heading_keeping_file_heading_and_date():
    chunks = split_markdown(DOC, "docs/adr/0099-x.md")
    assert [c.heading for c in chunks] == [
        "0099. A title",
        "0099. A title > Context",
        "0099. A title > Decision > Detail",  # "Decision" has no body of its own
    ]
    assert {c.file for c in chunks} == {"docs/adr/0099-x.md"}
    assert {c.date for c in chunks} == {"2026-12-16"}
    assert "# not a heading" in chunks[1].text
    assert "epic" not in chunks[0].text


def test_the_date_falls_back_to_the_file_name():
    [chunk] = split_markdown("# Title\nbody", "docs/product/decisions/2026-11-30-x.md")
    assert chunk.date == "2026-11-30"
    [chunk] = split_markdown("# Title\nbody", "docs/x.md")
    assert chunk.date is None


def test_a_long_section_is_cut_at_paragraphs():
    text = "\n\n".join(f"paragraph {i} " + "x" * 300 for i in range(10))
    pieces = split_long(text, limit=1000)
    assert len(pieces) > 1
    assert all(len(p) <= 1000 for p in pieces)
    assert "\n\n".join(pieces) == text


def test_the_corpus_covers_the_prd_adrs_and_decisions():
    files = {c.file for c in load_corpus(ROOT)}
    assert "docs/product/PRD.md" in files
    assert DAY_BOUNDARY in files
    assert "docs/adr/0004-llm-providers-ollama-groq-gemini.md" in files
    assert all(f.startswith(("docs/product/", "docs/adr/")) for f in files)


def test_every_golden_file_exists():
    for q in golden_set():
        assert (ROOT / q.expected_file).is_file(), q.expected_file


# --- the hashing embedder -------------------------------------------------------------------


def test_hashing_embeddings_are_deterministic_unit_vectors():
    e = HashingEmbeddings(dims=64)
    a, b = e.embed_documents(["put wall range", "put wall range"])
    assert a == b
    assert sum(x * x for x in a) == pytest.approx(1.0)
    assert e.embed_query("") == [0.0] * 64  # no words: a zero vector, not a division by zero


def test_words_drop_stopwords_and_plurals():
    assert words("The walls of 00:00 UTC") == ["wall", "00:00", "utc"]


# --- the core package stays light -------------------------------------------------------------


def test_the_core_imports_without_the_rag_extras():
    blocked = ["qdrant_client", "fastapi", "uvicorn", "sentence_transformers", "torch", "ragas"]
    code = (
        "import sys\n"
        f"for m in {blocked!r}: sys.modules[m] = None\n"
        "import agentic_daytrade_lab.rag.service, agentic_daytrade_lab.rag.evaluate\n"
        "import agentic_daytrade_lab.rag.cli, agentic_daytrade_lab.llm\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True, cwd=ROOT)
