"""The answer chain: retrieved chunks in, an answer that cites them (or "not in the corpus") out.

Runs on the light tier (ADR 0004): the model only rephrases what the chunks say, which a small
local model does well, and it is called on every question.

The rule that every answer cites at least one chunk is checked in code, not trusted to the
model: a reply whose citations do not point at a retrieved chunk gets one retry with the
reason (as in ADR 0003), then becomes "not in the corpus". An uncited claim about the owner's
decisions is worse than no answer, because a proposal could be built on it.
"""

import logging
import re
from dataclasses import dataclass
from typing import Any

from langchain_core.documents import Document
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.retrievers import BaseRetriever
from langchain_core.runnables import Runnable

NOT_IN_CORPUS = "not in the corpus"

SYSTEM = f"""You answer questions about a trading system's product requirements (PRD),
architecture decision records (ADRs) and the owner's decisions, using ONLY the numbered
sources given. After every claim, cite its source by number in square brackets, like [1] or
[2][3]. If the sources do not answer the question, reply exactly: {NOT_IN_CORPUS}
Be brief: at most four sentences."""

RETRY = (
    "Your reply cited no source. Cite the sources by number in square brackets, "
    f"for example [1], or reply exactly: {NOT_IN_CORPUS}"
)

_CITE = re.compile(r"\[(\d+)\]")
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)  # reasoning models' scratchpad

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Citation:
    file: str
    heading: str
    date: str | None
    score: float


@dataclass(frozen=True)
class Answer:
    text: str
    citations: list[Citation]

    @property
    def found(self) -> bool:
        return bool(self.citations)


def not_found() -> Answer:
    return Answer(NOT_IN_CORPUS, [])


def format_sources(documents: list[Document]) -> str:
    return "\n\n".join(
        f"[{i}] {d.metadata['source']} — {d.metadata['heading']}\n{d.page_content}"
        for i, d in enumerate(documents, start=1)
    )


def says_not_in_corpus(text: str) -> bool:
    return text.strip().strip(".\"'`* ").lower() == NOT_IN_CORPUS


def cited(text: str, documents: list[Document]) -> list[Citation]:
    """The documents a reply cites by number, in order of first mention, without repeats.
    A number outside the list (a model inventing [7] of 5) is ignored."""
    seen: list[int] = []
    for match in _CITE.finditer(text):
        n = int(match.group(1))
        if 1 <= n <= len(documents) and n not in seen:
            seen.append(n)
    return [
        Citation(
            file=documents[n - 1].metadata["source"],
            heading=documents[n - 1].metadata["heading"],
            date=documents[n - 1].metadata["date"],
            score=float(documents[n - 1].metadata["score"]),
        )
        for n in seen
    ]


def reply_text(message: BaseMessage) -> str:
    return _THINK.sub("", str(message.content)).strip()


def answer(question: str, retriever: BaseRetriever, model: Runnable[Any, BaseMessage]) -> Answer:
    """Answer from the corpus with citations, or say it is not in the corpus."""
    documents = retriever.invoke(question)
    if not documents:
        return not_found()  # nothing close enough: no model call, nothing to cite
    messages: list[BaseMessage] = [
        SystemMessage(SYSTEM),
        HumanMessage(f"Sources:\n\n{format_sources(documents)}\n\nQuestion: {question}"),
    ]
    for attempt in range(2):
        text = reply_text(model.invoke(messages))
        if says_not_in_corpus(text):
            return not_found()
        citations = cited(text, documents)
        if citations:
            return Answer(text, citations)
        log.info("answer attempt %d cited no source: %.200s", attempt + 1, text)
        messages = [*messages, AIMessage(text), HumanMessage(RETRY)]
    return not_found()
