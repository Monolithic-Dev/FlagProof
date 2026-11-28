"""MCP server tools for Flagproof (read-only analysis over Flagsmith configs)."""

from __future__ import annotations

import logging
import os
import re
import time
import traceback
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from flagproof.actions.model import Change
from flagproof.agents.fixer import fix as agent_fix
from flagproof.agents.llm import LLMInvalidOutput, LLMUnavailable
from flagproof.agents.policy_writer import propose as agent_propose
from flagproof.audit import append_audit
from flagproof.checks.diff import diff_change
from flagproof.checks.verify import verify
from flagproof.config.loader import load_config
from flagproof.config.model import ConfigModel
from flagproof.constants import SOLVER_TIMEOUT_MS, Verdict
from flagproof.engine.replay import confirm_violation, explain_decided_by, replay_user
from flagproof.errors import FlagproofError, UsageError
from flagproof.invariants.compile import eval_invariant_violation_concrete
from flagproof.invariants.parser import load_invariants
from flagproof.invariants.schema import InvariantFile

logger = logging.getLogger(__name__)

CONFIG_CACHE_TTL_SECONDS = 5.0
MAX_MCP_FINDINGS = 5
MAX_MCP_STR_LEN = 500


class _ConfigCache:
    """5-second process cache for environment document only (verdicts never cached)."""

    def __init__(self) -> None:
        self.ts: float = 0.0
        self.config: ConfigModel | None = None
        self.sha: str = ""
        self.doc_key: str = ""

    def get(self) -> tuple[ConfigModel, str]:
        doc_env = os.getenv("FLAGPROOF_DOCUMENT")
        doc_path = Path(doc_env) if doc_env else None
        cache_key = str(doc_path or os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"))  # type: ignore[arg-type]
        now = time.monotonic()

        # Re-fetch live API at most once per 5s; local document reloads if hash/path changes
        if (
            self.config is not None
            and self.doc_key == cache_key
            and (now - self.ts) < CONFIG_CACHE_TTL_SECONDS
        ):
            return self.config, self.sha

        cfg, sha = load_config(
            document=doc_path,
            environment=os.getenv("FLAGPROOF_ENVIRONMENT"),
            api_url=os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com"),
            server_key=os.getenv("FLAGSMITH_SERVER_KEY"),
        )
        self.config = cfg
        self.sha = sha
        self.doc_key = cache_key
        self.ts = now
        return cfg, sha


_CACHE = _ConfigCache()


def _invariants_path() -> Path:
    return Path(os.getenv("FLAGPROOF_INVARIANTS", "flagproof.yaml"))


def _snake_case_error(exc: Exception) -> str:
    if isinstance(exc, LLMUnavailable):
        return "llm_unavailable"
    if isinstance(exc, LLMInvalidOutput):
        return "llm_invalid_output"
    name = type(exc).__name__.removesuffix("Error") or "flagproof"
    snake = re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()
    return f"{snake}_error" if not snake.endswith("_error") else snake


def _error_payload(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, FlagproofError):
        err: dict[str, Any] = {"code": _snake_case_error(exc), "message": str(exc)}
        if exc.path:
            err["path"] = exc.path
        return {"error": err}
    import sys

    traceback.print_exc(file=sys.stderr)
    return {"error": {"code": "internal", "message": "see server log"}}


def _truncate_value(val: Any) -> tuple[Any, bool]:
    if isinstance(val, str):
        if len(val) > MAX_MCP_STR_LEN:
            return val[: MAX_MCP_STR_LEN - 3] + "...", True
        return val, False
    if isinstance(val, list):
        truncated = False
        items = val
        if len(items) > MAX_MCP_FINDINGS:
            items = items[:MAX_MCP_FINDINGS]
            truncated = True
        out: list[Any] = []
        for item in items:
            t_item, t_sub = _truncate_value(item)
            truncated = truncated or t_sub
            out.append(t_item)
        return out, truncated
    if isinstance(val, dict):
        truncated = False
        out_d: dict[str, Any] = {}
        for k, v in val.items():
            t_v, t_sub = _truncate_value(v)
            truncated = truncated or t_sub
            out_d[k] = t_v
        return out_d, truncated
    return val, False


def _load_ctx() -> tuple[ConfigModel, str, InvariantFile]:
    cfg, sha = _CACHE.get()
    inv_file = load_invariants(_invariants_path(), cfg)
    return cfg, sha, inv_file


def flagproof_list_invariants(include_status: bool = False) -> dict[str, Any]:
    """List invariants and keeps in flagproof.yaml, optionally with live verification verdicts."""
    try:
        cfg, sha, inv_file = _load_ctx()
        verdicts: dict[str, str] = {}
        if include_status:
            doc = verify(cfg, inv_file, timeout_ms=SOLVER_TIMEOUT_MS)
            verdicts = {f.invariant_id: f.verdict.value for f in doc.findings if f.invariant_id}

        invs = []
        for inv in inv_file.invariants:
            entry: dict[str, Any] = {
                "id": inv.id,
                "description": inv.description,
                "severity": inv.severity.value,
            }
            if include_status:
                entry["verdict"] = verdicts.get(inv.id, Verdict.UNKNOWN.value)
            invs.append(entry)

        keeps = [{"id": k.id, "description": k.description} for k in inv_file.keeps]
        payload: dict[str, Any] = {
            "environment": cfg.environment,
            "invariants": invs,
            "keeps": keeps,
        }
        append_audit(
            actor="mcp",
            command="flagproof_list_invariants",
            environment=cfg.environment,
            config_sha256=sha,
            result="ok",
            finding_ids=[],
            exit_code=0,
            write=False,
        )
        out, truncated = _truncate_value(payload)
        if truncated:
            out["truncated"] = True
        return out  # type: ignore[no-any-return]
    except Exception as exc:  # noqa: BLE001
        return _error_payload(exc)


def flagproof_verify_change(
    change: dict[str, Any],
    alternatives: bool = False,
) -> dict[str, Any]:
    """Verify a proposed Change (action DSL) against all invariants and keeps."""
    try:
        cfg, sha, inv_file = _load_ctx()
        try:
            parsed_change = Change.model_validate(change)
        except ValidationError as exc:
            err0 = exc.errors()[0]
            loc = ".".join(str(x) for x in err0.get("loc") or ())
            return {
                "error": {
                    "code": "invalid_change",
                    "message": str(err0["msg"]),
                    "path": loc,
                }
            }

        try:
            res = diff_change(
                cfg,
                inv_file,
                parsed_change,
                timeout_ms=SOLVER_TIMEOUT_MS,
                alternatives=alternatives,
            )
        except UsageError as exc:
            return {
                "error": {
                    "code": "invalid_change",
                    "message": str(exc),
                    "path": exc.path or "",
                }
            }

        raw_payload = res.model_dump(mode="json", by_alias=True)
        out, truncated = _truncate_value(raw_payload)
        if truncated:
            out["truncated"] = True
        append_audit(
            actor="mcp",
            command="flagproof_verify_change",
            environment=cfg.environment,
            config_sha256=sha,
            result=res.verdict.value,
            finding_ids=[f.id for f in res.new_violations],
            exit_code=0 if res.verdict == Verdict.PROVED else 1,
            write=False,
            receipt_id=res.receipt_id,
        )
        return out  # type: ignore[no-any-return]
    except Exception as exc:  # noqa: BLE001
        return _error_payload(exc)


def flagproof_explain_user(
    traits: dict[str, Any],
    identifier: str | None = None,
) -> dict[str, Any]:
    """Explain what Flagsmith serves for a user and which rule decided each feature."""
    try:
        cfg, sha, inv_file = _load_ctx()
        if not isinstance(traits, dict):
            raise UsageError("traits must be an object", path="traits")
        ident = identifier or "fp-explain-000001"
        served = replay_user(cfg, traits, ident)
        decided = explain_decided_by(cfg, traits, ident)

        engine_agrees = True
        served_out: dict[str, Any] = {}
        for fname in sorted(served):
            st = served[fname]
            dec = decided.get(fname)
            if dec is not None and (dec.enabled != st.enabled or dec.value != st.value):
                engine_agrees = False
            served_out[fname] = {
                "enabled": st.enabled,
                "value": st.value,
                "decided_by": dec.decided_by if dec else "environment_default",
            }

        inv_checks = [
            {
                "id": inv.id,
                "satisfied": not eval_invariant_violation_concrete(inv, traits, served),
            }
            for inv in inv_file.invariants
        ]

        append_audit(
            actor="mcp",
            command="flagproof_explain_user",
            environment=cfg.environment,
            config_sha256=sha,
            result="ok" if engine_agrees else "mismatch",
            finding_ids=[],
            exit_code=0,
            write=False,
        )
        # Unused helper import check: keep confirm_violation accessible via engine.replay if needed
        _ = confirm_violation
        return {
            "identifier": ident,
            "served": served_out,
            "invariants": inv_checks,
            "engine_agrees": engine_agrees,
        }
    except Exception as exc:  # noqa: BLE001
        return _error_payload(exc)


def flagproof_suggest_fix(
    finding_id: str | None = None,
    change: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate and re-prove fix candidates without writing files."""
    try:
        if (finding_id is None) == (change is None):
            return {
                "error": {
                    "code": "invalid_arguments",
                    "message": "Provide exactly one of finding_id or change.",
                }
            }

        cfg, sha, inv_file = _load_ctx()
        if finding_id is not None:
            base_doc = verify(cfg, inv_file, timeout_ms=SOLVER_TIMEOUT_MS)
            target = next((f for f in base_doc.findings if f.id == finding_id), None)
            if target is None:
                raise UsageError(f"Unknown finding ID {finding_id!r}", path="finding_id")
            target_cfg = cfg
        else:
            parsed_change = Change.model_validate(change)
            dres = diff_change(cfg, inv_file, parsed_change, timeout_ms=SOLVER_TIMEOUT_MS)
            viols = dres.new_violations or dres.pre_existing_violations
            if not viols:
                return {"candidates": []}
            target = viols[0]
            from flagproof.actions.apply_memory import apply_actions

            target_cfg = apply_actions(cfg, parsed_change.actions)

        fix_res = agent_fix(
            target_cfg, inv_file, target, use_llm=True, timeout_ms=SOLVER_TIMEOUT_MS
        )
        cands: list[dict[str, Any]] = []
        for c in [*fix_res.accepted, *fix_res.rejected]:
            entry: dict[str, Any] = {
                "plan_id": None,
                "status": c.status.value,
                "actions": [a.model_dump(mode="json") for a in c.actions],
                "proof": c.proof.model_dump(mode="json") if c.proof else None,
                "keeps": c.keeps,
                "explanation": c.rationale,
                "rejected_by": c.rejected_by.model_dump(mode="json") if c.rejected_by else None,
            }
            cands.append(entry)

        append_audit(
            actor="mcp",
            command="flagproof_suggest_fix",
            environment=cfg.environment,
            config_sha256=sha,
            result=f"{len(fix_res.accepted)} accepted",
            finding_ids=[target.id],
            exit_code=0,
            write=False,
        )
        out, truncated = _truncate_value({"candidates": cands})
        if truncated:
            out["truncated"] = True
        return out  # type: ignore[no-any-return]
    except Exception as exc:  # noqa: BLE001
        return _error_payload(exc)


def flagproof_propose_invariant(text: str) -> dict[str, Any]:
    """Translate plain-language rule into a validated draft proposal in proposals/."""
    try:
        cfg, sha, inv_file = _load_ctx()
        prop = agent_propose(text, cfg, inv_file, timeout_ms=SOLVER_TIMEOUT_MS)
        append_audit(
            actor="mcp",
            command="flagproof_propose_invariant",
            environment=cfg.environment,
            config_sha256=sha,
            result=prop.status,
            finding_ids=[],
            exit_code=0,
            write=False,
        )
        if prop.status == "cannot_express":
            return {"status": "cannot_express", "reason": prop.reason}
        return {
            "draft_path": str(prop.draft_path) if prop.draft_path else None,
            "draft": prop.invariant.model_dump(mode="json", by_alias=True)
            if prop.invariant
            else None,
            "validation": "ok",
            "dry_check_verdict": prop.dry_check_verdict.value if prop.dry_check_verdict else None,
            "note": "Draft only. A human must add this to flagproof.yaml in a pull request.",
        }
    except Exception as exc:  # noqa: BLE001
        return _error_payload(exc)


def flagproof_preflight_experiment(experiment: dict[str, Any]) -> dict[str, Any]:
    """Run E1..E4 experiment pre-flight checks before creating an experiment."""
    try:
        from flagproof.checks.preflight import ExperimentSpec, preflight_experiment

        cfg, sha, inv_file = _load_ctx()
        try:
            spec = ExperimentSpec.model_validate(experiment)
        except ValidationError as exc:
            err0 = exc.errors()[0]
            loc = ".".join(str(x) for x in err0.get("loc") or ())
            return {
                "error": {"code": "invalid_experiment", "message": str(err0["msg"]), "path": loc}
            }

        res = preflight_experiment(cfg, inv_file, spec, timeout_ms=SOLVER_TIMEOUT_MS)
        out, truncated = _truncate_value(res.model_dump(mode="json", by_alias=True))
        if truncated:
            out["truncated"] = True
        append_audit(
            actor="mcp",
            command="flagproof_preflight_experiment",
            environment=cfg.environment,
            config_sha256=sha,
            result=res.verdict.value,
            finding_ids=[],
            exit_code=0 if res.verdict.value == "CLEAN" else 1,
            write=False,
        )
        return out  # type: ignore[no-any-return]
    except Exception as exc:  # noqa: BLE001
        return _error_payload(exc)


def flagproof_ramp_check(
    segment: str,
    from_pct: float = 0.0,
    to_pct: float = 100.0,
) -> dict[str, Any]:
    """Prove all PERCENTAGE_SPLIT values for segment across [from_pct, to_pct] in one query."""
    try:
        from flagproof.checks.ramp import RampPlan, check_ramp

        cfg, sha, inv_file = _load_ctx()
        plan = RampPlan(segment=segment, from_pct=from_pct, to_pct=to_pct)  # type: ignore[call-arg]
        res = check_ramp(cfg, inv_file, plan, timeout_ms=SOLVER_TIMEOUT_MS)
        out, truncated = _truncate_value(res.model_dump(mode="json", by_alias=True))
        if truncated:
            out["truncated"] = True
        append_audit(
            actor="mcp",
            command="flagproof_ramp_check",
            environment=cfg.environment,
            config_sha256=sha,
            result=res.verdict.value,
            finding_ids=[res.violated_invariant] if res.violated_invariant else [],
            exit_code=0 if res.verdict == Verdict.PROVED else 1,
            write=False,
        )
        return out  # type: ignore[no-any-return]
    except Exception as exc:  # noqa: BLE001
        return _error_payload(exc)


def flagproof_ask(
    question: str | None = None,
    query: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Answer a question or typed Query IR using solver + Flagsmith engine (read-only)."""
    try:
        from pydantic import TypeAdapter

        from flagproof.ask.execute import execute_query
        from flagproof.ask.ir import Query
        from flagproof.ask.planner import plan_question

        cfg, sha, inv_file = _load_ctx()
        if query is not None:
            q_ir = TypeAdapter(Query).validate_python(query)
        elif question is not None:
            q_ir = plan_question(question, cfg, inv_file)
        else:
            raise UsageError("Provide either 'question' or 'query'.", path="question")

        ans = execute_query(q_ir, cfg, inv_file, timeout_ms=SOLVER_TIMEOUT_MS)
        out, truncated = _truncate_value(ans.model_dump(mode="json", by_alias=True))
        if truncated:
            out["truncated"] = True
        append_audit(
            actor="mcp",
            command="flagproof_ask",
            environment=cfg.environment,
            config_sha256=sha,
            result=ans.verdict.value,
            finding_ids=[],
            exit_code=0,
            write=False,
        )
        return out  # type: ignore[no-any-return]
    except Exception as exc:  # noqa: BLE001
        return _error_payload(exc)


def flagproof_collide(
    changes: list[dict[str, Any]],
    max_orders: int = 24,
) -> dict[str, Any]:
    """Compose multiple change objects across orders and check joint violations/order dependence."""
    try:
        from flagproof.checks.collide import collide_changes

        cfg, sha, inv_file = _load_ctx()
        parsed: list[Change] = []
        for idx, chg in enumerate(changes):
            try:
                parsed.append(Change.model_validate(chg))
            except ValidationError as exc:
                err0 = exc.errors()[0]
                loc = ".".join(str(x) for x in err0.get("loc") or ())
                return {
                    "error": {
                        "code": "invalid_change",
                        "message": str(err0["msg"]),
                        "path": f"changes[{idx}].{loc}",
                    }
                }
        res = collide_changes(
            cfg, inv_file, parsed, max_orders=max_orders, timeout_ms=SOLVER_TIMEOUT_MS
        )
        out, truncated = _truncate_value(res.model_dump(mode="json", by_alias=True))
        if truncated:
            out["truncated"] = True
        append_audit(
            actor="mcp",
            command="flagproof_collide",
            environment=cfg.environment,
            config_sha256=sha,
            result=res.verdict.value,
            finding_ids=[],
            exit_code=0 if res.verdict.value == "SAFE_TOGETHER" else 1,
            write=False,
        )
        return out  # type: ignore[no-any-return]
    except Exception as exc:  # noqa: BLE001
        return _error_payload(exc)  
