"""Render every diagram in docs/diagrams/ (Mermaid → high-resolution PNG and SVG).

    python scripts/diagrams.py           # regenerate the code-generated diagrams and render all
    python scripts/diagrams.py --check   # fail if a source changed without its renders

Needs the Mermaid CLI (`npm i -g @mermaid-js/mermaid-cli`, or `npx -p @mermaid-js/mermaid-cli`).
manifest.json records each source's SHA-256 at render time; tests/test_diagrams.py checks it in CI.
"""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from agentic_daytrade_lab.orchestrator.graph import draw_mermaid

DIAGRAMS = Path(__file__).resolve().parent.parent / "docs" / "diagrams"
MANIFEST = DIAGRAMS / "manifest.json"
SCALE = "4"  # PNG at 4x: zoom into big diagrams without blur
WIDTH = "1600"  # layout width in px before scaling: wide diagrams stay readable
GENERATED = {"orchestrator-graph.mmd": draw_mermaid}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stale() -> list[str]:
    recorded = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    problems = []
    for source in sorted(DIAGRAMS.glob("*.mmd")):
        if recorded.get(source.name) != sha256(source):
            problems.append(f"{source.name}: changed since its last render")
        for ext in (".png", ".svg"):
            if not source.with_suffix(ext).exists():
                problems.append(f"{source.name}: no {ext}")
    for name, draw in GENERATED.items():
        if (DIAGRAMS / name).read_text() != draw():
            problems.append(f"{name}: differs from the code")
    return problems


def render() -> None:
    mmdc = shutil.which("mmdc")
    cli = [mmdc] if mmdc else ["npx", "-y", "-p", "@mermaid-js/mermaid-cli", "mmdc"]
    for name, draw in GENERATED.items():
        (DIAGRAMS / name).write_text(draw())
    manifest = {}
    for source in sorted(DIAGRAMS.glob("*.mmd")):
        for ext, extra in ((".png", ["-s", SCALE, "-w", WIDTH]), (".svg", [])):
            out = source.with_suffix(ext)
            subprocess.run(
                [*cli, "-i", str(source), "-o", str(out), "-b", "white", *extra],
                check=True,
                capture_output=True,
            )
        manifest[source.name] = sha256(source)
        print(f"rendered {source.name}")
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    if "--check" in sys.argv:
        problems = stale()
        print("\n".join(problems) or "diagrams up to date")
        sys.exit(1 if problems else 0)
    render()
