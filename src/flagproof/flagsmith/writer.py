"""Flagsmith Management API write client (S-02: import ONLY from flagproof.apply)."""

from __future__ import annotations

import copy
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from flagproof.actions.model import (
    Action,
    AddSegmentCondition,
    RemoveSegmentOverride,
    SetConditionValue,
    SetEnvironmentDefault,
    SetOverridePriority,
    SetSegmentOverride,
)
from flagproof.constants import HTTP_MAX_RETRIES, HTTP_TIMEOUT_SECONDS
from flagproof.errors import FlagproofError, UsageError
from flagproof.report.strings import MSG_V2_NOT_SUPPORTED


@dataclass
class IdMap:
    """Resolved numeric Flagsmith IDs for names referenced by a plan."""

    project_id: int
    environment_id: int
    environment_key: str
    feature_ids: dict[str, int] = field(default_factory=dict)
    feature_kinds: dict[str, str] = field(default_factory=dict)
    segment_ids: dict[str, int] = field(default_factory=dict)
    mv_option_ids: dict[str, dict[str, int]] = field(default_factory=dict)


@dataclass
class AppliedChange:
    """Metadata describing a single completed Management API mutation."""

    kind: str
    target: str
    detail: str = ""


@dataclass
class FeatureSnapshot:
    """Pre-write state of a feature (and any modified segment rules) for rollback."""

    feature: str
    environment_id: int
    feature_id: int
    default_state: dict[str, Any] | None = None
    overrides: list[dict[str, Any]] = field(default_factory=list)
    segments: dict[int, dict[str, Any]] = field(default_factory=dict)


class FlagsmithWriter(Protocol):
    """Protocol implemented by Flagsmith write adapters (api-spec.md section 6)."""

    def resolve(
        self,
        environment_name: str,
        feature_names: list[str],
        segment_names: list[str],
    ) -> IdMap: ...

    def apply(self, action: Action, ids: IdMap) -> AppliedChange: ...

    def snapshot(
        self, feature: str, ids: IdMap, *, segment_names: list[str] = ...
    ) -> FeatureSnapshot: ...

    def restore(self, snapshot: FeatureSnapshot, ids: IdMap) -> None: ...


class HttpWriter:
    """Confirmed Flagsmith Management API write adapter (never retries writes)."""

    def __init__(
        self,
        api_url: str,
        admin_key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._base = api_url.rstrip("/")
        self._sleep = sleep_fn
        self._client = httpx.Client(
            timeout=HTTP_TIMEOUT_SECONDS,
            headers={"Authorization": f"Api-Key {admin_key}"},
            transport=transport,
        )

    def _get_json(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        url = f"{self._base}{path}"
        last_exc: Exception | None = None
        for attempt in range(HTTP_MAX_RETRIES + 1):
            try:
                resp = self._client.get(url, params=params)
                if resp.status_code >= 500 and attempt < HTTP_MAX_RETRIES:
                    self._sleep(float(2**attempt))
                    continue
                if resp.status_code >= 400:
                    raise FlagproofError(f"GET {path} failed with HTTP {resp.status_code}")
                return resp.json()
            except (httpx.ConnectError, httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                if attempt < HTTP_MAX_RETRIES:
                    self._sleep(float(2**attempt))
                    continue
                raise FlagproofError(f"GET {path} transport error") from last_exc
        raise FlagproofError(f"GET {path} failed") from last_exc

    def _write_json(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | list[Any] | None = None,
    ) -> Any:
        """Execute one write call without automatic retry (S-04)."""
        url = f"{self._base}{path}"
        try:
            resp = self._client.request(method, url, json=payload)
        except (httpx.ConnectError, httpx.TimeoutException, httpx.TransportError) as exc:
            raise FlagproofError(f"{method} {path} transport error") from exc
        if resp.status_code >= 400:
            raise FlagproofError(f"{method} {path} failed with HTTP {resp.status_code}")
        if resp.status_code == 204 or not resp.content:
            return None
        return resp.json()

    @staticmethod
    def _unwrap_results(data: Any) -> list[dict[str, Any]]:
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict) and isinstance(data.get("results"), list):
            return [x for x in data["results"] if isinstance(x, dict)]
        return []

    def resolve(
        self,
        environment_name: str,
        feature_names: list[str],
        segment_names: list[str],
    ) -> IdMap:
        projects = self._unwrap_results(self._get_json("/api/v1/projects/"))
        if not projects:
            raise UsageError("No Flagsmith projects accessible with the provided key.")

        matched_env: dict[str, Any] | None = None
        matched_proj_id: int | None = None
        for proj in projects:
            pid = int(proj["id"])
            envs = self._unwrap_results(
                self._get_json("/api/v1/environments/", params={"project": pid})
            )
            matches = [e for e in envs if e.get("name") == environment_name]
            if len(matches) > 1:
                raise UsageError(f"Duplicate environment name {environment_name!r}")
            if len(matches) == 1:
                if matched_env is not None:
                    raise UsageError(
                        f"Environment {environment_name!r} exists in multiple projects"
                    )
                matched_env = matches[0]
                matched_proj_id = pid

        if matched_env is None or matched_proj_id is None:
            raise UsageError(f"Unknown Flagsmith environment {environment_name!r}")

        if bool(matched_env.get("use_v2_feature_versioning")):
            raise UsageError(MSG_V2_NOT_SUPPORTED)

        env_id = int(matched_env["id"])
        env_key = str(matched_env["api_key"])

        all_feats = self._unwrap_results(
            self._get_json(f"/api/v1/projects/{matched_proj_id}/features/")
        )
        feat_ids: dict[str, int] = {}
        feat_kinds: dict[str, str] = {}
        mv_opts: dict[str, dict[str, int]] = {}
        for fname in sorted(set(feature_names)):
            matches = [f for f in all_feats if f.get("name") == fname]
            if not matches:
                raise UsageError(f"Unknown feature {fname!r} in project {matched_proj_id}")
            if len(matches) > 1:
                raise UsageError(f"Duplicate feature name {fname!r}")
            fobj = matches[0]
            feat_ids[fname] = int(fobj["id"])
            feat_kinds[fname] = str(fobj.get("type", "STANDARD"))
            mv_opts[fname] = {
                str(opt.get("value")): int(opt["id"])
                for opt in (fobj.get("multivariate_options") or [])
                if opt.get("id") is not None
            }

        all_segs = self._unwrap_results(
            self._get_json(f"/api/v1/projects/{matched_proj_id}/segments/")
        )
        seg_ids: dict[str, int] = {}
        for sname in sorted(set(segment_names)):
            matches = [s for s in all_segs if s.get("name") == sname]
            if not matches:
                raise UsageError(f"Unknown segment {sname!r} in project {matched_proj_id}")
            if len(matches) > 1:
                raise UsageError(f"Duplicate segment name {sname!r}")
            seg_ids[sname] = int(matches[0]["id"])

        return IdMap(
            project_id=matched_proj_id,
            environment_id=env_id,
            environment_key=env_key,
            feature_ids=feat_ids,
            feature_kinds=feat_kinds,
            segment_ids=seg_ids,
            mv_option_ids=mv_opts,
        )

    def _get_feature_states(self, env_id: int, feature_id: int) -> list[dict[str, Any]]:
        return self._unwrap_results(
            self._get_json(
                "/api/v1/features/featurestates/",
                params={"environment": env_id, "feature": feature_id},
            )
        )

    def _get_feature_segments(self, env_id: int, feature_id: int) -> list[dict[str, Any]]:
        return self._unwrap_results(
            self._get_json(
                "/api/v1/features/feature-segments/",
                params={"environment": env_id, "feature": feature_id},
            )
        )

    def snapshot(
        self,
        feature: str,
        ids: IdMap,
        *,
        segment_names: list[str] | None = None,
    ) -> FeatureSnapshot:
        fid = ids.feature_ids[feature]
        fstates = self._get_feature_states(ids.environment_id, fid)
        fsegs = self._get_feature_segments(ids.environment_id, fid)
        seg_by_fseg_id = {int(fs["id"]): fs for fs in fsegs if fs.get("id") is not None}

        default_state: dict[str, Any] | None = None
        overrides: list[dict[str, Any]] = []
        for fs in fstates:
            fseg_id = fs.get("feature_segment")
            if fseg_id is None:
                default_state = copy.deepcopy(fs)
            else:
                fseg_obj = seg_by_fseg_id.get(int(fseg_id), {})
                overrides.append(
                    {
                        "feature_segment": copy.deepcopy(fseg_obj),
                        "feature_state": copy.deepcopy(fs),
                    }
                )

        segs_snap: dict[int, dict[str, Any]] = {}
        for sname in segment_names or []:
            if sname in ids.segment_ids:
                sid = ids.segment_ids[sname]
                seg_obj = self._get_json(f"/api/v1/projects/{ids.project_id}/segments/{sid}/")
                segs_snap[sid] = copy.deepcopy(seg_obj)

        return FeatureSnapshot(
            feature=feature,
            environment_id=ids.environment_id,
            feature_id=fid,
            default_state=default_state,
            overrides=overrides,
            segments=segs_snap,
        )

    @staticmethod
    def _build_fsv_payload(
        serve_value: str | int | bool | None,
    ) -> dict[str, Any]:
        if isinstance(serve_value, bool):
            return {"type": "bool", "boolean_value": serve_value}
        if isinstance(serve_value, int):
            return {"type": "int", "integer_value": serve_value}
        return {
            "type": "unicode",
            "string_value": "" if serve_value is None else str(serve_value),
        }

    def _mv_allocations_payload(
        self,
        feature: str,
        serve_value: str | int | bool | None,
        ids: IdMap,
    ) -> list[dict[str, Any]]:
        opts = ids.mv_option_ids.get(feature, {})
        target = str(serve_value) if serve_value is not None else ""
        return [
            {
                "multivariate_feature_option": opt_id,
                "percentage_allocation": 100.0 if val == target else 0.0,
            }
            for val, opt_id in opts.items()
        ]

    def apply(self, action: Action, ids: IdMap) -> AppliedChange:
        if isinstance(action, SetSegmentOverride):
            fid = ids.feature_ids[action.feature]
            sid = ids.segment_ids[action.segment]
            fsegs = self._get_feature_segments(ids.environment_id, fid)
            fstates = self._get_feature_states(ids.environment_id, fid)

            existing_fseg = next((x for x in fsegs if int(x["segment"]) == sid), None)
            if existing_fseg is None:
                min_prio = min((int(x["priority"]) for x in fsegs), default=1)
                max_prio = max((int(x["priority"]) for x in fsegs), default=0)
                new_prio = (
                    min_prio - 1
                    if action.priority == "top"
                    else (max_prio + 1 if action.priority == "bottom" else int(action.priority))
                )
                existing_fseg = self._write_json(
                    "POST",
                    "/api/v1/features/feature-segments/",
                    payload={
                        "environment": ids.environment_id,
                        "feature": fid,
                        "segment": sid,
                        "priority": max(0, new_prio),
                    },
                )
            fseg_id = int(existing_fseg["id"])
            existing_fs = next(
                (x for x in fstates if x.get("feature_segment") == fseg_id),
                None,
            )
            fs_payload: dict[str, Any] = {
                "feature": fid,
                "environment": ids.environment_id,
                "feature_segment": fseg_id,
                "enabled": action.serve.enabled,
                "feature_state_value": self._build_fsv_payload(action.serve.value),
            }
            if ids.feature_kinds.get(action.feature) == "MULTIVARIATE":
                fs_payload["multivariate_feature_state_values"] = self._mv_allocations_payload(
                    action.feature, action.serve.value, ids
                )

            if existing_fs is None:
                self._write_json("POST", "/api/v1/features/featurestates/", payload=fs_payload)
            else:
                self._write_json(
                    "PUT",
                    f"/api/v1/features/featurestates/{int(existing_fs['id'])}/",
                    payload=fs_payload,
                )

            # Update priorities if "top" or explicit int requested
            refreshed = self._get_feature_segments(ids.environment_id, fid)
            ordered = sorted(refreshed, key=lambda x: (int(x["priority"]), int(x["id"])))
            target_item = next(x for x in ordered if int(x["id"]) == fseg_id)
            others = [x for x in ordered if int(x["id"]) != fseg_id]
            if action.priority == "top":
                reordered = [target_item, *others]
            elif action.priority == "bottom":
                reordered = [*others, target_item]
            else:
                idx = max(0, min(len(others), int(action.priority)))
                reordered = [*others[:idx], target_item, *others[idx:]]
            prio_payload = [{"id": int(x["id"]), "priority": i} for i, x in enumerate(reordered)]
            self._write_json(
                "POST",
                "/api/v1/features/feature-segments/update-priorities/",
                payload=prio_payload,
            )
            return AppliedChange(kind=action.kind, target=f"{action.feature}/{action.segment}")

        if isinstance(action, RemoveSegmentOverride):
            fid = ids.feature_ids[action.feature]
            sid = ids.segment_ids[action.segment]
            fsegs = self._get_feature_segments(ids.environment_id, fid)
            target_fseg = next((x for x in fsegs if int(x["segment"]) == sid), None)
            if target_fseg is None:
                raise UsageError(f"Override {action.feature}/{action.segment} not found")
            self._write_json(
                "DELETE", f"/api/v1/features/feature-segments/{int(target_fseg['id'])}/"
            )
            return AppliedChange(kind=action.kind, target=f"{action.feature}/{action.segment}")

        if isinstance(action, SetOverridePriority):
            fid = ids.feature_ids[action.feature]
            sid = ids.segment_ids[action.segment]
            fsegs = self._get_feature_segments(ids.environment_id, fid)
            ordered = sorted(fsegs, key=lambda x: (int(x["priority"]), int(x["id"])))
            target_fseg = next((x for x in ordered if int(x["segment"]) == sid), None)
            if target_fseg is None:
                raise UsageError(f"Override {action.feature}/{action.segment} not found")
            others = [x for x in ordered if int(x["id"]) != int(target_fseg["id"])]
            if action.priority == "top":
                reordered = [target_fseg, *others]
            elif action.priority == "bottom":
                reordered = [*others, target_fseg]
            else:
                idx = max(0, min(len(others), int(action.priority)))
                reordered = [*others[:idx], target_fseg, *others[idx:]]
            prio_payload = [{"id": int(x["id"]), "priority": i} for i, x in enumerate(reordered)]
            self._write_json(
                "POST",
                "/api/v1/features/feature-segments/update-priorities/",
                payload=prio_payload,
            )
            return AppliedChange(kind=action.kind, target=f"{action.feature}/{action.segment}")

        if isinstance(action, SetEnvironmentDefault):
            fid = ids.feature_ids[action.feature]
            fstates = self._get_feature_states(ids.environment_id, fid)
            env_fs = next((x for x in fstates if x.get("feature_segment") is None), None)
            if env_fs is None:
                raise UsageError(f"Environment default state missing for {action.feature}")
            payload: dict[str, Any] = {
                "feature": fid,
                "environment": ids.environment_id,
                "enabled": action.serve.enabled,
                "feature_state_value": self._build_fsv_payload(action.serve.value),
            }
            if ids.feature_kinds.get(action.feature) == "MULTIVARIATE":
                payload["multivariate_feature_state_values"] = self._mv_allocations_payload(
                    action.feature, action.serve.value, ids
                )
            self._write_json(
                "PUT",
                f"/api/v1/features/featurestates/{int(env_fs['id'])}/",
                payload=payload,
            )
            return AppliedChange(kind=action.kind, target=action.feature)

        if isinstance(action, (AddSegmentCondition, SetConditionValue)):
            sid = ids.segment_ids[action.segment]
            seg_obj = copy.deepcopy(
                self._get_json(f"/api/v1/projects/{ids.project_id}/segments/{sid}/")
            )
            rules = seg_obj.get("rules") or []
            if isinstance(action, AddSegmentCondition):
                cond_obj = {
                    "operator": action.operator.upper(),
                    "property": action.property,
                    "value": action.value,
                }
                if rules and rules[0].get("type") == "ALL":
                    rules[0].setdefault("conditions", []).append(cond_obj)
                else:
                    seg_obj["rules"] = [{"type": "ALL", "conditions": [cond_obj], "rules": rules}]
            else:
                matched = []

                def walk(r: dict[str, Any]) -> None:
                    for c in r.get("conditions") or []:
                        if c.get("operator") == action.operator.upper() and (
                            action.property is None or c.get("property") == action.property
                        ):
                            matched.append(c)
                    for child in r.get("rules") or []:
                        walk(child)

                for r in rules:
                    walk(r)
                if len(matched) != 1:
                    raise UsageError(
                        f"Expected 1 matching condition on {action.segment}, got {len(matched)}"
                    )
                matched[0]["value"] = action.value
            self._write_json(
                "PUT",
                f"/api/v1/projects/{ids.project_id}/segments/{sid}/",
                payload=seg_obj,
            )
            return AppliedChange(kind=action.kind, target=action.segment)

        raise UsageError(f"Action kind {action.kind!r} is not supported by HttpWriter")

    def restore(self, snapshot: FeatureSnapshot, ids: IdMap) -> None:
        fid = snapshot.feature_id
        # Restore environment default
        if snapshot.default_state is not None:
            ds = snapshot.default_state
            self._write_json(
                "PUT",
                f"/api/v1/features/featurestates/{int(ds['id'])}/",
                payload={
                    "feature": fid,
                    "environment": snapshot.environment_id,
                    "enabled": ds["enabled"],
                    "feature_state_value": self._build_fsv_payload(ds.get("feature_state_value")),
                },
            )

        # Remove current overrides and recreate snapshot overrides
        cur_fsegs = self._get_feature_segments(snapshot.environment_id, fid)
        for cur in cur_fsegs:
            self._write_json("DELETE", f"/api/v1/features/feature-segments/{int(cur['id'])}/")

        recreated_prios: list[dict[str, Any]] = []
        for entry in snapshot.overrides:
            old_fseg = entry["feature_segment"]
            old_fs = entry["feature_state"]
            new_fseg = self._write_json(
                "POST",
                "/api/v1/features/feature-segments/",
                payload={
                    "environment": snapshot.environment_id,
                    "feature": fid,
                    "segment": int(old_fseg["segment"]),
                    "priority": int(old_fseg["priority"]),
                },
            )
            recreated_prios.append(
                {"id": int(new_fseg["id"]), "priority": int(old_fseg["priority"])}
            )
            self._write_json(
                "POST",
                "/api/v1/features/featurestates/",
                payload={
                    "feature": fid,
                    "environment": snapshot.environment_id,
                    "feature_segment": int(new_fseg["id"]),
                    "enabled": old_fs["enabled"],
                    "feature_state_value": self._build_fsv_payload(
                        old_fs.get("feature_state_value")
                    ),
                },
            )
        if recreated_prios:
            self._write_json(
                "POST",
                "/api/v1/features/feature-segments/update-priorities/",
                payload=recreated_prios,
            )

        # Restore any snapshotted segment rules
        for sid, seg_obj in snapshot.segments.items():
            self._write_json(
                "PUT",
                f"/api/v1/projects/{ids.project_id}/segments/{sid}/",
                payload=seg_obj,
            )
