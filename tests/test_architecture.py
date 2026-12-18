"""REQ-P8: the core imports nothing from outer layers."""
import ast
from pathlib import Path

CORE = Path(__file__).parents[1] / "src" / "nyaya_verify" / "core"
OUTER = ("platform", "adapters", "synth", "domains", "features", "evaluation", "cli")


def test_core_has_no_outward_imports():
    bad = []
    for f in CORE.rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                mod = node.module
                if node.level >= 2 and mod.split(".")[0] in OUTER and "detectors" not in str(f):
                    bad.append((f.name, mod))
                if node.level >= 3 and mod.split(".")[0] in OUTER:
                    bad.append((f.name, mod))
                if mod.startswith("nyaya_verify.") and mod.split(".")[1] in OUTER:
                    bad.append((f.name, mod))
    assert not bad, bad
