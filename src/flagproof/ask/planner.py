"""Natural-language question planner into closed Query IR (offline rules + optional LLM)."""

from __future__ import annotations

import os
import re
from typing import Any

from pydantic import BaseModel

from flagproof.ask.ir import (
    CanEverQuery,
    DeadQuery,
    ListQuery,
    OverlapQuery,
    Query,
    WhoGetsQuery,
    WhyNotQuery,
    WhyQuery,
)
from flagproof.config.model import ConfigModel
from flagproof.errors import UsageError
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains

SUPPORTED_QUESTION_SHAPES = (
    "Can an <region> <plan> user ever get <feature>?",
    "Which segments contain other segments?",
    "Which segments can never overlap?",
    "Do <seg_a> and <seg_b> overlap?",
    "Why doesn't a <traits...> user get <feature> [variant]?",
    "Why does a <traits...> user see <feature>?",
    "Who gets <feature> [variant]?",
    "What is dead config?",
    "List overrides of <feature>",
)


def _find_feature_in_text(text: str, config: ConfigModel) -> str | None:
    low = text.lower()
    for fname in sorted(config.features, key=lambda s: -len(s)):
        if re.search(rf"\b{re.escape(fname.lower())}\b", low):
            return fname
    return None


def _extract_traits_from_text(
    text: str,
    config: ConfigModel,
    inv_file: InvariantFile,
) -> tuple[dict[str, Any], float | None]:
    traits: dict[str, Any] = {}
    domains = Domains.from_config(config, declared=inv_file.traits)
    low = text.lower()

    # Exact string enum literals present in config/invariants
    for tname, sort_info in domains.string_sorts.items():
        for lit in sort_info.by_literal:
            if lit == "__other__":
                continue
            if tname == "region":
                if re.search(rf"\b{re.escape(lit)}\b", text):
                    traits[tname] = lit
                elif re.search(rf"\bnon-{re.escape(lit.lower())}\b", low):
                    # non-EU -> US if US in enum else non-matching
                    pass
            elif re.search(rf"\b{re.escape(lit.lower())}\b", low):
                traits[tname] = lit

    # Common integer/bool phrases
    m_build = re.search(r"(?:app_)?build\s*(\d+)", low)
    if m_build:
        traits["app_build"] = int(m_build.group(1))
    m_year = re.search(r"(?:signed\s+up|signup_year)\s*(?:in\s+)?(\d{4})", low)
    if m_year:
        traits["signup_year"] = int(m_year.group(1))
    if "internal" in low and "is_internal" in domains.val:
        traits["is_internal"] = "not internal" not in low

    bucket_hint: float | None = None
    m_bkt = re.search(r"bucket\s*(\d+(?:\.\d+)?)", low)
    if m_bkt:
        bucket_hint = float(m_bkt.group(1))

    return traits, bucket_hint


def _extract_wanted_state(
    text: str,
    feature: str,
    config: ConfigModel,
) -> str:
    feat = config.features[feature]
    if feat.kind == "multivariate":
        for v in feat.values:
            if v is None:
                continue
            s = str(v)
            if re.search(
                rf"(?:variant\s+|Pricing\s+|\b{re.escape(feature)}\s+){re.escape(s)}\b", text, re.I
            ) or re.search(rf"\b{re.escape(s)}\b", text):
                return s
        return str(feat.default.value or "B")
    return "disabled" if re.search(r"\b(off|disabled|false)\b", text.lower()) else "enabled"


def plan_question_offline(
    question: str,
    config: ConfigModel,
    inv_file: InvariantFile,
) -> Query:
    """Deterministically translate supported demo/standard questions into typed Query IR."""
    q = question.strip()
    low = q.lower()
    fname = _find_feature_in_text(q, config)

    # 1. Dead config lint
    if "dead" in low or "shadowed" in low or "unreachable" in low:
        return DeadQuery()

    # 2. List overrides/segments/features
    if low.startswith("list "):
        if "segment" in low:
            return ListQuery(target="segments")
        if "feature" in low:
            return ListQuery(target="features")
        return ListQuery(feature=fname, target="overrides")

    # 3. Segment subsets / overlaps / disjoint
    if "contain" in low or "subset" in low:
        return OverlapQuery(mode="subsets")
    if "never overlap" in low or "disjoint" in low or ("segment" in low and "overlap" in low):
        segs = [
            s.name
            for s in sorted(config.segments.values(), key=lambda seg: -len(seg.name))
            if re.search(rf"\b{re.escape(s.name.lower())}\b", low)
        ]
        if len(segs) >= 2:
            return OverlapQuery(segment_a=segs[0], segment_b=segs[1], mode="pair")
        return OverlapQuery(mode="disjoint")

    # 4. Why doesn't / why not -> WhyNotQuery
    if ("why doesn't" in low or "why does not" in low or "why not" in low) and fname:
        traits, bucket_hint = _extract_traits_from_text(q, config, inv_file)
        wanted = _extract_wanted_state(q, fname, config)
        ident = (
            _pick_identifier_for_bucket(config, bucket_hint) if bucket_hint is not None else None
        )
        return WhyNotQuery(feature=fname, state=wanted, traits=traits, identifier=ident)

    # 5. Why does <user> see <feature> -> WhyQuery
    if low.startswith("why ") and fname:
        traits, bucket_hint = _extract_traits_from_text(q, config, inv_file)
        ident = (
            _pick_identifier_for_bucket(config, bucket_hint) if bucket_hint is not None else None
        )
        return WhyQuery(feature=fname, traits=traits, identifier=ident)

    # 6. Can <traits> ever get <feature>? -> CanEverQuery
    if ("can " in low or "ever " in low) and fname:
        traits, _ = _extract_traits_from_text(q, config, inv_file)
        wanted = _extract_wanted_state(q, fname, config)
        return CanEverQuery(feature=fname, state=wanted, where=traits)

    # 7. Who gets <feature> -> WhoGetsQuery
    if "who gets" in low and fname:
        wanted = _extract_wanted_state(q, fname, config)
        return WhoGetsQuery(feature=fname, state=wanted)

    raise UsageError(
        "I can only answer these kinds of questions:\n  - "
        + "\n  - ".join(SUPPORTED_QUESTION_SHAPES),
        path="question",
    )


def _pick_identifier_for_bucket(config: ConfigModel, target_bucket: float) -> str:
    """Find a deterministic identifier landing near target_bucket for beta_pro / shared segments."""
    from flagproof.config.hashing import DEMO_ENVIRONMENT_KEY, identity_key, percentage_bucket

    raw_api_key: Any = config.raw.get("api_key") if config.raw else None
    env_key = str(raw_api_key) if raw_api_key else DEMO_ENVIRONMENT_KEY
    # Prefer segments referenced in overrides
    ref_sids = sorted({ov.segment_id for f in config.features.values() for ov in f.overrides})
    target_key: int | str = ref_sids[0] if ref_sids else 5
    for idx in range(1, 5000):
        cand = f"fp-ask-{idx:05d}"
        b = percentage_bucket(target_key, identity_key(env_key, cand))
        if abs(b - target_bucket) <= 5.0:
            return cand
    return "fp-ask-00001"


def plan_question(
    question: str,
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    no_llm: bool = False,
) -> Query:
    """Translate natural-language question using offline deterministic rules (and LLM fallback)."""
    try:
        return plan_question_offline(question, config, inv_file)
    except UsageError:
        if no_llm or not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("FLAGPROOF_LLM_REPLAY")):
            raise
        # Validate structural summary prompt isolation (S-06: feature/segment/trait names only)
        from pydantic import TypeAdapter

        from flagproof.agents.llm import call_structured

        sys_prompt_path = os.path.join(
            os.path.dirname(__file__), "..", "agents", "prompts", "ask.system.md"
        )
        with open(sys_prompt_path, encoding="utf-8") as fh:
            sys_prompt = fh.read()

        structural_summary = {
            "features": sorted(config.features),
            "segments": sorted(s.name for s in config.segments.values()),
            "traits": sorted(inv_file.traits),
        }
        payload = {"question": question[:400], "schema_summary": structural_summary}
        class _QueryEnvelope(BaseModel):
            query: Query

        return call_structured(
            system=sys_prompt,
            data=payload,
            schema=_QueryEnvelope,
        ).query
