"""Unit tests verifying clean package imports across all Flagproof modules."""

import importlib
import pkgutil

import flagproof


def test_package_imports_cleanly() -> None:
    imported = []
    for mod in pkgutil.walk_packages(flagproof.__path__, prefix=f"{flagproof.__name__}."):
        importlib.import_module(mod.name)
        imported.append(mod.name)
    assert "flagproof.constants" in imported
    assert "flagproof.errors" in imported
    assert "flagproof.audit" in imported
    assert "flagproof.config.model" in imported
