"""The diagrams stay true: rendered from their current sources, generated ones match the code."""

import hashlib
import json
from pathlib import Path

from agentic_daytrade_lab.orchestrator.graph import draw_mermaid

DIAGRAMS = Path(__file__).resolve().parent.parent / "docs" / "diagrams"
SOURCES = sorted(DIAGRAMS.glob("*.mmd"))
FIX = "run `python scripts/diagrams.py` and commit the result"


def test_every_source_is_rendered_from_its_current_version():
    manifest = json.loads((DIAGRAMS / "manifest.json").read_text())
    assert sorted(manifest) == [s.name for s in SOURCES], FIX
    for source in SOURCES:
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        assert manifest[source.name] == digest, f"{source.name} changed: {FIX}"
        for ext in (".png", ".svg"):
            assert source.with_suffix(ext).exists(), f"{source.name}: no {ext}: {FIX}"


def test_the_orchestrator_graph_matches_the_code():
    committed = (DIAGRAMS / "orchestrator-graph.mmd").read_text()
    assert committed == draw_mermaid(), f"the graph changed: {FIX}"


def test_the_index_lists_every_diagram():
    index = (DIAGRAMS / "README.md").read_text()
    for source in SOURCES:
        assert source.name in index, f"{source.name} missing from docs/diagrams/README.md"
