"""The core never imports a pack, so another pack can be added without touching it."""

from __future__ import annotations

import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[1] / "src" / "commitmentos"
PACK_MODULES = ("commitmentos_accounts", "commitmentos_product", "packs")


def test_architecture():
    offenders = []
    files = sorted(CORE.rglob("*.py"))
    assert files, "core package not found"
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                if name.split(".")[0] in PACK_MODULES:
                    offenders.append(f"{path.relative_to(CORE.parent)}: imports {name}")
    assert not offenders, "core imports a pack:\n" + "\n".join(offenders)
