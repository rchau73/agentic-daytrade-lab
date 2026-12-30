"""Generate `frontend/src/schema.ts` from the Pydantic messages in `schema.py` (ADR 0008).

    python -m agentic_daytrade_lab.monitor.schema_ts           # write the file
    python -m agentic_daytrade_lab.monitor.schema_ts --check   # exit 1 when it is out of date

It reads each model's JSON schema (serialization mode: what the server sends) and writes one
TypeScript interface per model. Only the JSON-schema shapes the messages use are handled; a new
shape fails loudly here rather than producing a wrong type.
"""

import argparse
import sys
from pathlib import Path
from typing import Any, get_args

from pydantic import BaseModel

from agentic_daytrade_lab.monitor import schema

MODULE = "agentic_daytrade_lab.monitor.schema_ts"
TARGET = Path(__file__).resolve().parents[3] / "frontend" / "src" / "schema.ts"

# Literal aliases written once and referred to by name.
ALIASES: dict[str, Any] = {
    "Timeframe": schema.Timeframe,
    "StreamState": schema.StreamState,
    "SwingKind": schema.SwingKind,
    "TradeSide": schema.TradeSide,
    "Regime": schema.Regime,
    "SizeReason": schema.SizeReason,
    "TradingMode": schema.TradingMode,
    "ModeSource": schema.ModeSource,
    "FlowFeed": schema.FlowFeed,
    "DiskState": schema.DiskState,
    "TradeEventKind": schema.TradeEventKind,
    "OpenTradeStatus": schema.OpenTradeStatus,
    "JournalRowKind": schema.JournalRowKind,
    "TradeStatus": schema.TradeStatus,
    "FeeSource": schema.FeeSource,
    "PerformancePeriod": schema.PerformancePeriod,
    "PerformanceUnit": schema.PerformanceUnit,
    "PointSource": schema.PointSource,
    "RangeSide": schema.RangeSide,
    "DayType": schema.DayType,
    "WidthSource": schema.WidthSource,
    "WidthField": schema.WidthField,
    "AnalystPeriod": schema.AnalystPeriod,
    "TradeSource": schema.TradeSource,
    "NarrativeCheck": schema.NarrativeCheck,
    "CaseSide": schema.CaseSide,
    "CaseField": schema.CaseField,
    "MarketRegime": schema.MarketRegime,
    "MarketFlagKind": schema.MarketFlagKind,
    "MarketReturns": schema.MarketReturns,
    "ShadowSignalStatus": schema.ShadowSignalStatus,
    "LevelKind": schema.LevelKind,
    "ShadowSignName": schema.ShadowSignName,
    "ShadowExitLabel": schema.ShadowExitLabel,
    "ShadowLiveKind": schema.ShadowLiveKind,
    "ShadowDirection": schema.ShadowDirection,
    "ShadowVerdict": schema.ShadowVerdict,
    "VpAnchorKind": schema.VpAnchorKind,
    "VpPosition": schema.VpPosition,
    "ManualRole": schema.ManualRole,
    "ManualOrderType": schema.ManualOrderType,
    "ManualOrderStatus": schema.ManualOrderStatus,
    "ManualResultStatus": schema.ManualResultStatus,
    "BotSwitch": schema.BotSwitch,
    "TakeoverReason": schema.TakeoverReason,
    "TakeoverChange": schema.TakeoverChange,
    "TradeTargetAction": schema.TradeTargetAction,
    "FlowLabelKind": schema.FlowLabelKind,
    "FlowLabelSource": schema.FlowLabelSource,
    "FlowLabelJudged": schema.FlowLabelJudged,
    "FlowLabelSession": schema.FlowLabelSession,
    "XmarketInterval": schema.XmarketInterval,
    "FlowStateName": schema.FlowStateName,
    "LevelMemoryKind": schema.LevelMemoryKind,
    "LevelMemorySource": schema.LevelMemorySource,
    "LevelOutcome": schema.LevelOutcome,
    "MacroPane": schema.MacroPane,
    "MacroSource": schema.MacroSource,
    "MacroKind": schema.MacroKind,
}
# Discriminated unions of messages, one per stream.
UNIONS: dict[str, Any] = {
    "MarketMessage": schema.MarketMessage,
    "FlowMessage": schema.FlowMessage,
    "AccountStreamMessage": schema.AccountStreamMessage,
}

HEADER = """\
// Generated from src/agentic_daytrade_lab/monitor/schema.py: do not edit.
// Regenerate: python -m agentic_daytrade_lab.monitor.schema_ts (CI fails when this file drifts).
"""


def render() -> str:
    lines = [HEADER, f"export const SCHEMA_VERSION = {schema.VERSION};", ""]
    alias_of: dict[frozenset[str], str] = {}
    for name, literal in ALIASES.items():
        values = tuple(str(v) for v in get_args(literal))
        # by the set of values: Python caches `Literal`s regardless of order, so a field's
        # `Literal["put", "call"]` may come back as an earlier `Literal["call", "put"]`, and the
        # file would depend on what was imported first
        alias_of[frozenset(values)] = name
        lines.append(f"export type {name} = {' | '.join(_quote(v) for v in values)};")
    lines.append("")
    for model in (
        *schema.EXPORTED,
        *schema.FLOW_EXPORTED,
        *schema.ACCOUNT_EXPORTED,
        *schema.JOURNAL_EXPORTED,
        *schema.PERFORMANCE_EXPORTED,
        *schema.SETTINGS_EXPORTED,
        *schema.ANALYST_EXPORTED,
        *schema.SHADOW_EXPORTED,
        *schema.VOLUME_PROFILE_EXPORTED,
        *schema.MANUAL_EXPORTED,
        *schema.REVIEW_EXPORTED,
        *schema.FLOW_LABEL_EXPORTED,
        *schema.XMARKETS_EXPORTED,
        *schema.FLOW_STATE_EXPORTED,
        *schema.REPLAY_EXPORTED,
        *schema.LEVEL_MEMORY_EXPORTED,
        *schema.ENTRY_GATE_EXPORTED,
        *schema.MACRO_EXPORTED,
    ):
        lines.extend(_interface(model, alias_of))
        lines.append("")
    for name, annotated in UNIONS.items():
        union = " | ".join(m.__name__ for m in get_args(get_args(annotated)[0]))
        lines.append(f"export type {name} = {union};")
    return "\n".join(lines) + "\n"


def _interface(model: type[BaseModel], alias_of: dict[frozenset[str], str]) -> list[str]:
    js = model.model_json_schema(mode="serialization")
    required = set(js.get("required", []))
    out = []
    if model.__doc__:
        first = model.__doc__.strip().splitlines()[0]
        out.append(f"/** {first} */")
    out.append(f"export interface {model.__name__} {{")
    for field, prop in js["properties"].items():
        optional = "" if field in required else "?"
        out.append(f"  {field}{optional}: {_type(prop, alias_of)};")
    out.append("}")
    return out


def _type(prop: dict[str, Any], alias_of: dict[frozenset[str], str]) -> str:
    if "$ref" in prop:
        return str(prop["$ref"].rsplit("/", 1)[-1])
    if "anyOf" in prop:
        return " | ".join(_type(p, alias_of) for p in prop["anyOf"])
    if "const" in prop:
        return _literal(prop["const"])
    if "enum" in prop:
        values = tuple(str(v) for v in prop["enum"])
        return alias_of.get(frozenset(values)) or " | ".join(_literal(v) for v in prop["enum"])
    kind = prop.get("type")
    if kind == "array" and "prefixItems" in prop:  # a fixed-length tuple, e.g. a book level
        return "[" + ", ".join(_type(p, alias_of) for p in prop["prefixItems"]) + "]"
    if kind == "object" and isinstance(prop.get("additionalProperties"), dict):
        return f"Record<string, {_type(prop['additionalProperties'], alias_of)}>"
    if kind == "array":
        item = _type(prop["items"], alias_of)
        return f"({item})[]" if "|" in item else f"{item}[]"
    simple = {"string": "string", "number": "number", "integer": "number", "boolean": "boolean"}
    if kind == "null":
        return "null"
    if kind in simple:
        return simple[kind]
    raise ValueError(f"no TypeScript type for {prop}")


def _literal(value: Any) -> str:
    if isinstance(value, str):
        return _quote(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate frontend/src/schema.ts.")
    parser.add_argument("--check", action="store_true", help="fail when the file is out of date")
    parser.add_argument("--out", type=Path, default=TARGET)
    args = parser.parse_args(argv)
    text = render()
    if args.check:
        if not args.out.exists() or args.out.read_text() != text:
            print(f"{args.out} is out of date: run python -m {MODULE}", file=sys.stderr)
            return 1
        print(f"{args.out} is up to date")
        return 0
    args.out.write_text(text)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
