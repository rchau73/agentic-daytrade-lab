"""The narrative (#180): a model writes what worked, what failed and what it proposes, from the
statistics JSON only; code checks every number it wrote.

The model gets the statistics (`AnalystStatistics`, which hold each trade's selected journal
lines) and nothing else, and answers JSON:

    {"worked": ["..."], "failed": ["..."],
     "proposals": [{"parameter": "...", "change": "...", "evidence": "..."}]}

**The number check** (`check_numbers`) is code, not trust: every number in the reply must be a
number of the statistics, within rounding (the reply's 0.49 matches the statistics' 0.4901; the
reply's 66.67 matches 66.7, but 0.3 is not 0), signs ignored ("lost 0.002 BTC" for -0.002).
Dates and times must be ones the statistics name (a journal line's time, `20:40` for
`20:40:10`). Not numbers: a label's digit (X1, E2, C3, §8) and the chart timeframes (30 s,
5 min, 15 min, 1 h). One retry names the numbers that failed; failing again, the narrative is
rejected and the report is the statistics only. As in the RAG answers (ADR 0009): an invented
number is worse than no narrative, because a proposal could be built on it.

No model configured or reachable: the report is the statistics only, `check` "no_llm".
"""

import json
import logging
import re
from collections.abc import Iterator
from decimal import Decimal, InvalidOperation
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import ValidationError

from agentic_daytrade_lab.monitor.schema import (
    AnalystNarrative,
    AnalystProposal,
    AnalystStatistics,
)

log = logging.getLogger(__name__)

SYSTEM = """You are the analyst of a crypto day-trading bot. You get one period's statistics as
JSON, computed in code: trades per setup, session, gamma regime and weekday or weekend, in R and
in BTC, net of the exchange's fees (each trade's and table's `fees_btc` are what was paid);
each trade's selected journal lines; the studies' results. Live trades are real; shadow
trades are hypothetical (a setup in shadow mode) and never count in the books.

Write, from these statistics ONLY:
- "worked": what worked, each point citing the trades by id and journal time (UTC), e.g.
  "(trade 5992083, 20:15 UTC)";
- "failed": what failed and why, citing the journal lines the same way;
- "proposals": parameter changes, each {"parameter", "change", "evidence"}; the evidence quotes
  the statistics (and a study's result when there is one). A proposal is only a proposal: the
  owner approves it, and it runs as a shadow challenger first.

Rules: every number you write must be copied from the statistics (you may round it). Do not
compute new numbers (no sums, differences or percentages of your own). Few trades: say the
sample is too small rather than conclude. Answer with the JSON object only:
{"worked": [...], "failed": [...], "proposals": [{"parameter": "...", "change": "...",
"evidence": "..."}]}"""

RETRY = (
    "These numbers in your reply are not in the statistics: {numbers}. Write the reply again "
    "using only numbers copied from the statistics, as the same JSON object."
)
BAD_JSON = "Your reply was not the JSON object asked for. Answer with that JSON object only."

_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)  # reasoning models' scratchpad
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_TIME = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
_TIMEFRAME = re.compile(
    r"\b(?:30\s?-?\s?s(?:ec(?:ond)?s?)?|5\s?-?\s?min(?:ute)?s?|15\s?-?\s?min(?:ute)?s?"
    r"|1\s?-?\s?h(?:our)?)\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"(?<![\w.§])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")


def statistics_only(reason: str, model: str | None = None) -> AnalystNarrative:
    return AnalystNarrative(
        check="no_llm",
        model=model,
        reason=reason,
        worked=[],
        failed=[],
        proposals=[],
        unmatched=[],
        rejected=None,
    )


def write_narrative(
    statistics: AnalystStatistics, model: Runnable[Any, BaseMessage], name: str | None
) -> AnalystNarrative:
    """Ask the model, check its numbers, retry once; a reply failing twice is rejected. A model
    that errors (not running, no quota) gives the statistics-only report."""
    payload = statistics.model_dump_json()
    messages: list[BaseMessage] = [
        SystemMessage(SYSTEM),
        HumanMessage(f"Statistics (JSON):\n{payload}"),
    ]
    text = ""
    unmatched: list[str] = []
    for attempt in range(2):
        try:
            text = _THINK.sub("", str(model.invoke(messages).content)).strip()
        except Exception as error:  # a provider down or out of quota: no narrative, still a report
            log.warning("analyst: the model did not answer: %s", error)
            return statistics_only(f"the model did not answer ({type(error).__name__})", name)
        parsed = parse_reply(text)
        if parsed is None:
            unmatched = []
            log.info("analyst: attempt %d was not JSON: %.200s", attempt + 1, text)
            messages = [*messages, AIMessage(text), HumanMessage(BAD_JSON)]
            continue
        worked, failed, proposals = parsed
        unmatched = check_numbers(_texts(worked, failed, proposals), statistics)
        if not unmatched:
            return AnalystNarrative(
                check="passed",
                model=name,
                reason=None,
                worked=worked,
                failed=failed,
                proposals=proposals,
                unmatched=[],
                rejected=None,
            )
        log.info("analyst: attempt %d cited numbers not in the statistics: %s", attempt + 1,
                 unmatched)  # fmt: skip
        retry = RETRY.format(numbers=", ".join(unmatched))
        messages = [*messages, AIMessage(text), HumanMessage(retry)]
    reason = (
        "numbers not in the statistics: " + ", ".join(unmatched)
        if unmatched
        else "the reply was not the JSON asked for"
    )
    return AnalystNarrative(
        check="failed",
        model=name,
        reason=reason,
        worked=[],
        failed=[],
        proposals=[],
        unmatched=unmatched,
        rejected=text,
    )


def parse_reply(text: str) -> tuple[list[str], list[str], list[AnalystProposal]] | None:
    """The reply's three lists, or None when it is not the JSON asked for."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        raw = json.loads(text[start : end + 1])
        worked = [str(s) for s in raw.get("worked") or []]
        failed = [str(s) for s in raw.get("failed") or []]
        proposals = [
            AnalystProposal(
                parameter=str(p["parameter"]), change=str(p["change"]), evidence=str(p["evidence"])
            )
            for p in raw.get("proposals") or []
        ]
    except (ValueError, TypeError, KeyError, AttributeError, ValidationError):
        return None
    return worked, failed, proposals


def _texts(worked: list[str], failed: list[str], proposals: list[AnalystProposal]) -> list[str]:
    return [*worked, *failed, *(f"{p.parameter} {p.change} {p.evidence}" for p in proposals)]


# --- the number check -----------------------------------------------------------------------------


def check_numbers(texts: list[str], statistics: AnalystStatistics) -> list[str]:
    """The numbers, dates and times in `texts` that the statistics do not hold (none: passed)."""
    values, stamps = allowed(statistics)
    bad: list[str] = []
    for text in texts:
        for token in _DATE.findall(text) + _TIME.findall(text):
            if token not in stamps and token not in bad:
                bad.append(token)
        rest = _TIMEFRAME.sub(" ", _TIME.sub(" ", _DATE.sub(" ", text)))
        for token in _NUMBER.findall(rest):
            number = Decimal(token.replace(",", ""))
            if not any(matches(number, v) for v in values) and token not in bad:
                bad.append(token)
    return bad


def matches(written: Decimal, value: Decimal) -> bool:
    """Equal within rounding, signs ignored: the statistics' value rounded to the decimals the
    narrative wrote (0.4901 written 0.49), or the narrative more precise than a value that has
    decimals (66.67 for 66.7, less than half its last digit away). A whole value is exact: 0.3
    is not 0."""
    written, value = abs(written), abs(value)
    if written == value:
        return True
    try:
        if value.quantize(_unit(written)) == written:
            return True
    except InvalidOperation:
        return False
    unit = _unit(value)
    return unit < 1 and abs(written - value) < unit / 2


def _unit(number: Decimal) -> Decimal:
    exponent = number.as_tuple().exponent
    places = -exponent if isinstance(exponent, int) and exponent < 0 else 0
    return Decimal(1).scaleb(-places)


def allowed(statistics: AnalystStatistics) -> tuple[list[Decimal], set[str]]:
    """Every number the statistics hold (numbers inside their texts too, a study's rate also in
    percent), and every date and time they name (a time also as HH:MM)."""
    data = statistics.model_dump(mode="json")
    numbers: set[Decimal] = set()
    stamps: set[str] = set()
    for value in _leaves(data):
        if isinstance(value, bool):
            continue
        if isinstance(value, int | float):
            numbers.add(_decimal(value))
            continue
        text = str(value)
        for found in _DATE.findall(text):
            stamps.add(found)
        for found in re.findall(r"\d{2}:\d{2}(?::\d{2})?", text):
            stamps.add(found)
            stamps.add(found[:5])
            stamps.add(found[:5].lstrip("0") or "0")
        clean = _TIME.sub(" ", _DATE.sub(" ", text.replace("T", " ")))
        for token in _NUMBER.findall(clean):
            numbers.add(Decimal(token.replace(",", "")))
    for study in statistics.studies:
        for finding in study.findings:
            for each in (finding.value, finding.low, finding.high):
                if each is not None and finding.unit in ("rate", "fraction"):
                    numbers.add(_decimal(each * 100))
    return sorted(numbers), stamps


def _decimal(value: float) -> Decimal:
    return Decimal(repr(float(value))).normalize()


def _leaves(value: Any) -> Iterator[Any]:
    if isinstance(value, dict):
        for each in value.values():
            yield from _leaves(each)
    elif isinstance(value, list):
        for each in value:
            yield from _leaves(each)
    elif value is not None:
        yield value
