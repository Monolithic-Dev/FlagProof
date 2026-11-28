"""Unit tests verifying clean package imports and architectural AST import matrix (S-02)."""

from __future__ import annotations

import ast
import importlib
import pkgutil
from pathlib import Path

import flagproof

SRC_ROOT = Path(__file__).resolve().parents[2] / "src" / "flagproof"

FORBIDDEN_MATRIX: dict[str, tuple[str, ...]] = {
    "config": ("solver", "agents", "flagsmith.writer"),
    "solver": ("agents", "flagsmith", "report"),
    "engine": ("solver",),
    "checks": ("agents", "flagsmith.writer"),
    "agents": ("flagsmith.writer",),
    "mcp": ("flagsmith.writer", "apply"),
    "watch": ("flagsmith.writer", "apply"),
    "interlock": ("flagsmith.writer", "apply"),
}


def _imported_flagproof_modules(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "flagproof" or alias.name.startswith("flagproof."):
                    imports.add(alias.name.removeprefix("flagproof."))
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module == "flagproof" or node.module.startswith("flagproof."):
                base = node.module.removeprefix("flagproof.")
                imports.add(base)
                for alias in node.names:
                    imports.add(f"{base}.{alias.name}".strip("."))
    return imports


def _matches_rule(imported: str, forbidden: str) -> bool:
    return imported == forbidden or imported.startswith(f"{forbidden}.")


def test_package_imports_cleanly() -> None:
    imported = []
    for mod in pkgutil.walk_packages(flagproof.__path__, prefix=f"{flagproof.__name__}."):
        importlib.import_module(mod.name)
        imported.append(mod.name)
    assert "flagproof.constants" in imported
    assert "flagproof.errors" in imported
    assert "flagproof.audit" in imported
    assert "flagproof.config.model" in imported


def test_import_matrix() -> None:
    violations: list[str] = []
    for py_file in sorted(SRC_ROOT.rglob("*.py")):
        rel = py_file.relative_to(SRC_ROOT)
        if len(rel.parts) < 2:
            continue
        pkg = rel.parts[0]
        imported = _imported_flagproof_modules(py_file)

        for rule in FORBIDDEN_MATRIX.get(pkg, ()):
            if pkg == "engine" and rel.name == "parity.py" and rule == "solver":
                continue
            for imp in imported:
                if _matches_rule(imp, rule):
                    violations.append(f"{rel.as_posix()} imports forbidden module flagproof.{imp}")

        if pkg != "apply":
            for imp in imported:
                if _matches_rule(imp, "flagsmith.writer"):
                    violations.append(f"{rel.as_posix()} imports flagproof.{imp} outside apply/")

    assert violations == [], f"Architectural import rule violations: {violations}"
