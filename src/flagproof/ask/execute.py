"""Execute typed Query IR strictly using Z3 solver and Flagsmith engine (never LLM)."""

from __future__ import annotations

from typing import cast

import z3

from flagproof.actions.model import Change
from flagproof.ask.ir import (
    Answer,
    CanEverQuery,
    DeadQuery,
    ListQuery,
    OverlapQuery,
    Query,
    WhatIfQuery,
    WhoGetsQuery,
    WhyNotQuery,
    WhyQuery,
)
from flagproof.checks.diff import diff_change
from flagproof.checks.lint import run_lint
from flagproof.checks.overlap import all_segment_relations, analyze_segment_pair
from flagproof.checks.whynot import _matches_wanted, _trait_equals_z3, _wanted_formula, why_not
from flagproof.config.model import ConfigModel, Witness
from flagproof.constants import ASK_MAX_RESULTS, SOLVER_TIMEOUT_MS, Verdict
from flagproof.engine.replay import explain_decided_by, replay_user
from flagproof.errors import UsageError
from flagproof.invariants.schema import InvariantFile
from flagproof.solver.domains import Domains
from flagproof.solver.encode import encode_config
from flagproof.solver.queries import run_query
from flagproof.solver.witness import build_witness


def execute_query(
    query: Query,
    config: ConfigModel,
    inv_file: InvariantFile,
    *,
    timeout_ms: int = SOLVER_TIMEOUT_MS,
) -> Answer:
    """Execute one validated Query against config & inv_file."""
    domains = Domains.from_config(config, declared=inv_file.traits)
    enc = encode_config(config, domains=domains, all_segments=True)
    cov = enc.coverage()
    buckets = domains.bucket_constraints()

    if isinstance(query, CanEverQuery):
        if query.feature not in config.features:
            raise UsageError(f"Unknown feature {query.feature!r}", path="feature")
        constraints: list[z3.BoolRef] = [*buckets, _wanted_formula(enc, query.feature, query.state)]
        for tname, tval in query.where.items():
            if tname not in enc.domains.val:
                raise UsageError(f"Unknown trait {tname!r}", path=f"where.{tname}")
            eq = _trait_equals_z3(enc, tname, tval)
            if eq is not None:
                constraints.append(eq)

        qr = run_query(constraints, timeout_ms=timeout_ms)
        if qr.status == "unknown":
            return Answer(
                query=query.model_dump(mode="json"),
                verdict=Verdict.UNKNOWN,
                answer=f"UNKNOWN ({qr.reason or 'timeout'})",
                coverage=cov,
            )
        if qr.status == "unsat":
            if enc.cone_unsupported([query.feature]):
                return Answer(
                    query=query.model_dump(mode="json"),
                    verdict=Verdict.UNKNOWN,
                    answer=f"Possible, unproven: unsupported rule in {query.feature}.",
                    coverage=cov,
                )
            where_txt = ", ".join(f"{k}={v}" for k, v in query.where.items()) or "all users"
            return Answer(
                query=query.model_dump(mode="json"),
                verdict=Verdict.PROVED,
                answer=(
                    f"No. PROVED for every possible user ({where_txt}) "
                    f"({cov.rules_supported} of {cov.rules_total} rules covered): "
                    f"never gets {query.feature}={query.state}."
                ),
                because=[f"{len(config.features[query.feature].overrides)} override(s) checked"],
                coverage=cov,
            )
        # SAT -> witness confirmed via Flagsmith engine
        w = build_witness(enc, qr.model, [query.feature])  # type: ignore[arg-type]
        ident = w.identifier or "fp-ask-000001"
        served = replay_user(config, w.traits, ident)
        st = served.get(query.feature)
        if st and _matches_wanted(st, query.state):
            w.served = {query.feature: st}
            return Answer(
                query=query.model_dump(mode="json"),
                verdict=Verdict.VIOLATED,
                answer=(
                    f"Yes, {query.feature}={query.state} is reachable "
                    "(confirmed by Flagsmith engine)."
                ),
                witness=w,
                coverage=cov,
            )
        return Answer(
            query=query.model_dump(mode="json"),
            verdict=Verdict.UNKNOWN,
            answer="Witness could not be confirmed by Flagsmith engine.",
            witness=w,
            coverage=cov,
        )

    if isinstance(query, WhoGetsQuery):
        if query.feature not in config.features:
            raise UsageError(f"Unknown feature {query.feature!r}", path="feature")
        feat = config.features[query.feature]
        clauses: list[str] = []
        prior_neg: list[z3.BoolRef] = []
        wanted_f = _wanted_formula(enc, query.feature, query.state)
        for ov in feat.overrides:
            seg = config.segments[ov.segment_id]
            seg_m = enc.segment_match(ov.segment_id)
            qr = run_query([*buckets, seg_m, *prior_neg, wanted_f], timeout_ms=timeout_ms)
            prior_neg.append(cast(z3.BoolRef, z3.Not(seg_m)))
            if qr.status == "sat":
                clauses.append(f"segment {seg.name} (priority {ov.priority})")
        # Default fallback check
        qr_def = run_query([*buckets, *prior_neg, wanted_f], timeout_ms=timeout_ms)
        if qr_def.status == "sat":
            clauses.append("environment default (no higher-priority override matched)")
        truncated = len(clauses) > ASK_MAX_RESULTS
        shown = clauses[:ASK_MAX_RESULTS]
        approx = (
            " (possible, unproven due to unsupported rules)"
            if enc.cone_unsupported([query.feature])
            else ""
        )
        return Answer(
            query=query.model_dump(mode="json"),
            verdict=Verdict.UNKNOWN if approx else Verdict.PROVED,
            answer=(
                f"{query.feature}={query.state}{approx} is served via: " + "; ".join(shown)
                if shown
                else f"Nobody receives {query.feature}={query.state}{approx}."
            ),
            because=shown,
            coverage=cov,
            truncated=truncated,
        )

    if isinstance(query, WhyQuery):
        if query.feature not in config.features:
            raise UsageError(f"Unknown feature {query.feature!r}", path="feature")
        ident = query.identifier or "fp-explain-000001"
        served = replay_user(config, query.traits, ident)
        dec = explain_decided_by(config, query.traits, ident).get(query.feature)
        st = served[query.feature]
        because = [
            f"source={dec.decided_by} segment={dec.segment} priority={dec.priority}"
            if dec
            else "default"
        ]
        answer_txt = (
            f"For those traits, {query.feature} serves enabled={st.enabled}, value={st.value}."
        )
        return Answer(
            query=query.model_dump(mode="json"),
            verdict=Verdict.PROVED,
            answer=answer_txt,
            because=because,
            coverage=cov,
        )

    if isinstance(query, WhyNotQuery):
        ident = query.identifier or "fp-whynot-000001"
        res = why_not(
            config,
            query.traits,
            ident,
            query.feature,
            query.state,
            declared_traits=inv_file.traits,
            timeout_ms=timeout_ms,
        )
        if res.already_satisfied:
            return Answer(
                query=query.model_dump(mode="json"),
                verdict=Verdict.PROVED,
                answer=f"User already receives {query.feature}={query.state}.",
                coverage=cov,
                details=res.model_dump(mode="json", by_alias=True),
            )
        dec_desc = (
            f"{res.blocking_rule.decided_by} {res.blocking_rule.segment or ''}".strip()
            if res.blocking_rule
            else "default"
        )
        if res.one_trait_fixes:
            opts = [
                f"{f.changes[0].trait} -> {f.changes[0].to_value}"
                for f in res.one_trait_fixes[:ASK_MAX_RESULTS]
                if f.changes
            ]
            msg = (
                f"Blocked by {dec_desc}. "
                f"One-trait changes that yield {query.feature}={query.state}: " + "; ".join(opts)
            )
        elif res.best_multi_fix:
            opts = [f"{c.trait} -> {c.to_value}" for c in res.best_multi_fix.changes]
            msg = f"Blocked by {dec_desc}. Multi-trait change: " + ", ".join(opts)
        else:
            msg = f"Blocked by {dec_desc}. No trait change achieves {query.feature}={query.state}."
        return Answer(
            query=query.model_dump(mode="json"),
            verdict=Verdict.PROVED,
            answer=msg,
            because=[dec_desc],
            coverage=cov,
            details=res.model_dump(mode="json", by_alias=True),
        )

    if isinstance(query, OverlapQuery):
        if query.mode == "pair" and query.segment_a and query.segment_b:
            rel = analyze_segment_pair(
                config,
                query.segment_a,
                query.segment_b,
                declared_traits=inv_file.traits,
                timeout_ms=timeout_ms,
            )
            return Answer(
                query=query.model_dump(mode="json"),
                verdict=Verdict.UNKNOWN if rel.relation == "unknown" else Verdict.PROVED,
                answer=f"Segments {rel.segment_a} and {rel.segment_b}: {rel.relation}.",
                witness=rel.example,
                coverage=cov,
                details=rel.model_dump(mode="json"),
            )
        rels = all_segment_relations(config, declared_traits=inv_file.traits, timeout_ms=timeout_ms)
        if query.mode == "subsets":
            subs: list[str] = []
            for r in rels:
                if r.relation == "a_subset_b":
                    subs.append(f"{r.segment_a} subset of {r.segment_b}")
                elif r.relation == "b_subset_a":
                    subs.append(f"{r.segment_b} subset of {r.segment_a}")
                elif r.relation == "equal":
                    subs.append(f"{r.segment_a} == {r.segment_b}")
            shown = subs[:ASK_MAX_RESULTS]
            return Answer(
                query=query.model_dump(mode="json"),
                verdict=Verdict.PROVED,
                answer="; ".join(shown) if shown else "No strict segment containments found.",
                because=shown,
                coverage=cov,
                truncated=len(subs) > ASK_MAX_RESULTS,
                details={"relations": [r.model_dump(mode="json") for r in rels]},
            )
        disj = [f"{r.segment_a} / {r.segment_b}" for r in rels if r.relation == "disjoint"]
        overlap_cnt = sum(1 for r in rels if r.relation != "disjoint")
        shown_d = disj[:ASK_MAX_RESULTS]
        return Answer(
            query=query.model_dump(mode="json"),
            verdict=Verdict.PROVED,
            answer=(
                f"{len(disj)} disjoint segment pair(s): {', '.join(shown_d)}. "
                f"{overlap_cnt} of {len(rels)} pairs overlap."
            ),
            because=shown_d,
            coverage=cov,
            truncated=len(disj) > ASK_MAX_RESULTS,
            details={"relations": [r.model_dump(mode="json") for r in rels]},
        )

    if isinstance(query, WhatIfQuery):
        parsed_chg = Change.model_validate(query.change)
        dres = diff_change(config, inv_file, parsed_chg, timeout_ms=timeout_ms)
        w0: Witness | None = dres.new_violations[0].witness if dres.new_violations else None
        return Answer(
            query=query.model_dump(mode="json"),
            verdict=dres.verdict,
            answer=f"What-if diff verdict: {dres.verdict.value} (tier {dres.tier.value}).",
            witness=w0,
            coverage=dres.coverage,
            details=dres.model_dump(mode="json", by_alias=True),
        )

    if isinstance(query, DeadQuery):
        findings, lcov, _ = run_lint(config, timeout_ms=timeout_ms)
        items = [f"{f.lint}: {f.detail}" for f in findings[:ASK_MAX_RESULTS]]
        return Answer(
            query=query.model_dump(mode="json"),
            verdict=Verdict.PROVED,
            answer=f"{len(findings)} dead-rule finding(s): " + ("; ".join(items) or "none"),
            because=items,
            coverage=lcov,
            truncated=len(findings) > ASK_MAX_RESULTS,
        )

    assert isinstance(query, ListQuery)
    rows: list[str] = []
    if query.target == "features":
        rows = sorted(config.features)
    elif query.target == "segments":
        rows = sorted(s.name for s in config.segments.values())
    else:
        fnames = [query.feature] if query.feature else sorted(config.features)
        for fn in fnames:
            if fn not in config.features:
                raise UsageError(f"Unknown feature {fn!r}", path="feature")
            for ov in config.features[fn].overrides:
                seg_name = config.segments[ov.segment_id].name
                sv = ov.state.value or ov.state.enabled
                rows.append(f"{fn}: {seg_name} (priority {ov.priority}) -> {sv}")
    shown_r = rows[:ASK_MAX_RESULTS]
    return Answer(
        query=query.model_dump(mode="json"),
        verdict=Verdict.PROVED,
        answer="\n".join(shown_r) if shown_r else "None.",
        because=shown_r,
        coverage=cov,
        truncated=len(rows) > ASK_MAX_RESULTS,
    )
