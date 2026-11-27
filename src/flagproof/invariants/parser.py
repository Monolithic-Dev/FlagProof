"""YAML parser and cross-validator for flagproof.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from flagproof.config.model import ConfigModel
from flagproof.errors import UsageError
from flagproof.invariants.schema import (
    AllExpr,
    AnyExpr,
    Expr,
    FeatureAtom,
    Invariant,
    InvariantFile,
    Keep,
    NotExpr,
    UserAtom,
    has_atoms,
)

MAX_COLLECTED_ERRORS = 20


def _build_line_map(text: str) -> dict[tuple[Any, ...], int]:
    """Map YAML AST paths to 1-based line numbers using yaml.compose."""
    lines: dict[tuple[Any, ...], int] = {}
    try:
        root = yaml.compose(text)
    except yaml.YAMLError:
        return lines
    if root is None:
        return lines

    def walk(node: yaml.Node, path: tuple[Any, ...]) -> None:
        lines[path] = node.start_mark.line + 1
        if isinstance(node, yaml.MappingNode):
            for k_node, v_node in node.value:
                key = k_node.value if isinstance(k_node, yaml.ScalarNode) else str(k_node)
                child_path = (*path, key)
                lines[child_path] = k_node.start_mark.line + 1
                walk(v_node, child_path)
        elif isinstance(node, yaml.SequenceNode):
            for idx, item in enumerate(node.value):
                walk(item, (*path, idx))

    walk(root, ())
    return lines


def _line_for(line_map: dict[tuple[Any, ...], int], loc: tuple[Any, ...]) -> int:
    for cut in range(len(loc), -1, -1):
        sub = loc[:cut]
        if sub in line_map:
            return line_map[sub]
    return 1


def _inject_trait_names(raw_traits: Any) -> dict[str, Any]:
    """Allow flagproof.yaml traits map entries without repeating 'name' key."""
    if not isinstance(raw_traits, dict):
        return {}
    out: dict[str, Any] = {}
    for tname, spec in raw_traits.items():
        if isinstance(spec, dict) and "name" not in spec:
            out[tname] = {"name": tname, **spec}
        else:
            out[tname] = spec
    return out


def _validate_expr_refs(
    expr: Expr,
    path: tuple[Any, ...],
    inv_file: InvariantFile,
    config: ConfigModel,
    line_map: dict[tuple[Any, ...], int],
    filename: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    if isinstance(expr, FeatureAtom):
        line = _line_for(line_map, path)
        feat = config.features.get(expr.feature)
        if feat is None:
            errors.append(f"{filename}:{line}: unknown feature {expr.feature!r}")
            return
        check_val = expr.serves if expr.serves is not None else expr.serves_not
        if check_val is not None:
            if feat.kind == "boolean":
                errors.append(
                    f"{filename}:{line}: boolean feature {expr.feature!r} "
                    "must use 'enabled', not 'serves'/'serves_not'"
                )
            elif feat.values:
                if str(check_val) not in feat.values:
                    errors.append(
                        f"{filename}:{line}: value {check_val!r} is not in "
                        f"feature {expr.feature!r} values {feat.values}"
                    )
            else:
                warnings.append(
                    f"{filename}:{line}: feature {expr.feature!r} has free-form values; "
                    f"{check_val!r} could not be checked"
                )
        return

    if isinstance(expr, UserAtom):
        for tname in expr.user:
            if tname not in inv_file.traits:
                line = _line_for(line_map, (*path, "user", tname))
                errors.append(f"{filename}:{line}: undeclared trait {tname!r}")
        return

    if isinstance(expr, AllExpr):
        if not expr.all:
            line = _line_for(line_map, (*path, "all"))
            warnings.append(f"{filename}:{line}: constant empty 'all' expression")
        for idx, sub in enumerate(expr.all):
            _validate_expr_refs(
                sub, (*path, "all", idx), inv_file, config, line_map, filename, errors, warnings
            )
        return

    if isinstance(expr, AnyExpr):
        if not expr.any:
            line = _line_for(line_map, (*path, "any"))
            warnings.append(f"{filename}:{line}: constant empty 'any' expression")
        for idx, sub in enumerate(expr.any):
            _validate_expr_refs(
                sub, (*path, "any", idx), inv_file, config, line_map, filename, errors, warnings
            )
        return

    if isinstance(expr, NotExpr):
        _validate_expr_refs(
            expr.not_, (*path, "not"), inv_file, config, line_map, filename, errors, warnings
        )


def validate_invariant(
    inv: Invariant,
    config: ConfigModel,
    traits: dict[str, Any],
    *,
    filename: str = "proposal.yaml",
) -> tuple[list[str], list[str]]:
    """Validate a single Invariant against ConfigModel and declared traits."""
    stub = InvariantFile(
        version=1,
        environment=config.environment,
        traits=traits,
        invariants=[inv],
    )
    errors: list[str] = []
    warnings: list[str] = []
    if inv.never is not None:
        if not has_atoms(inv.never):
            warnings.append(f"{filename}:1: invariant {inv.id} has constant 'never' expression")
        _validate_expr_refs(inv.never, (), stub, config, {}, filename, errors, warnings)
    elif inv.implies is not None:
        _validate_expr_refs(inv.implies.if_, (), stub, config, {}, filename, errors, warnings)
        _validate_expr_refs(inv.implies.then, (), stub, config, {}, filename, errors, warnings)
    return errors, warnings


def load_invariants(
    path: Path,
    config: ConfigModel,
    *,
    environment_override: str | None = None,
) -> InvariantFile:
    """Parse, validate, and cross-check flagproof.yaml against ConfigModel."""
    filename = path.name
    if not path.is_file():
        raise UsageError(f"{path} not found")

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise UsageError(f"Could not read {path}: {exc}") from exc

    line_map = _build_line_map(text)
    try:
        raw_data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        line = (mark.line + 1) if mark is not None else 1
        raise UsageError(f"{filename}:{line}: invalid YAML: {exc}") from exc

    if not isinstance(raw_data, dict):
        raise UsageError(f"{filename}:1: top-level YAML must be a mapping")

    if "traits" in raw_data:
        raw_data = {**raw_data, "traits": _inject_trait_names(raw_data["traits"])}

    try:
        inv_file = InvariantFile.model_validate(raw_data)
    except ValidationError as exc:
        errs: list[str] = []
        for err in exc.errors()[:MAX_COLLECTED_ERRORS]:
            loc = tuple(err.get("loc") or ())
            line = _line_for(line_map, loc)
            errs.append(f"{filename}:{line}: {err['msg']}")
        raise UsageError("\n".join(errs)) from exc

    errors: list[str] = []
    warnings: list[str] = []

    expected_env = environment_override or config.environment
    if inv_file.environment != expected_env:
        env_line = _line_for(line_map, ("environment",))
        errors.append(
            f"{filename}:{env_line}: environment {inv_file.environment!r} "
            f"does not match loaded environment {expected_env!r}"
        )

    for idx, inv in enumerate(inv_file.invariants):
        base_path = ("invariants", idx)
        if inv.never is not None:
            if not has_atoms(inv.never):
                warnings.append(
                    f"{filename}:{_line_for(line_map, (*base_path, 'never'))}: "
                    f"invariant {inv.id} has a constant expression"
                )
            _validate_expr_refs(
                inv.never,
                (*base_path, "never"),
                inv_file,
                config,
                line_map,
                filename,
                errors,
                warnings,
            )
        elif inv.implies is not None:
            if not has_atoms(inv.implies.if_) or not has_atoms(inv.implies.then):
                warnings.append(
                    f"{filename}:{_line_for(line_map, (*base_path, 'implies'))}: "
                    f"invariant {inv.id} has a constant expression"
                )
            _validate_expr_refs(
                inv.implies.if_,
                (*base_path, "implies", "if"),
                inv_file,
                config,
                line_map,
                filename,
                errors,
                warnings,
            )
            _validate_expr_refs(
                inv.implies.then,
                (*base_path, "implies", "then"),
                inv_file,
                config,
                line_map,
                filename,
                errors,
                warnings,
            )

    for idx, keep in enumerate(inv_file.keeps):
        assert isinstance(keep, Keep)
        kpath = ("keeps", idx)
        _validate_expr_refs(
            keep.population,
            (*kpath, "population"),
            inv_file,
            config,
            line_map,
            filename,
            errors,
            warnings,
        )
        _validate_expr_refs(
            keep.expect,
            (*kpath, "expect"),
            inv_file,
            config,
            line_map,
            filename,
            errors,
            warnings,
        )

    if errors:
        raise UsageError("\n".join(errors[:MAX_COLLECTED_ERRORS]))

    inv_file.warnings = warnings
    return inv_file
