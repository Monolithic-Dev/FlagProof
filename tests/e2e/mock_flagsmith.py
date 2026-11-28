"""In-process Flagsmith mock transport for apply, gating, and rollback tests."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import httpx


class MockFlagsmithTransport(httpx.BaseTransport):
    """Stateful httpx MockTransport simulating Flagsmith read + Management API write routes."""

    def __init__(
        self,
        initial_doc: dict[str, Any],
        *,
        fail_on_call: int | None = None,
        fail_on_path: str | None = None,
        fail_on_restore: bool = False,
        corrupt_after_apply: bool = False,
        v2_versioning: bool = False,
    ) -> None:
        self.doc: dict[str, Any] = copy.deepcopy(initial_doc)
        self.fail_on_call = fail_on_call
        self.fail_on_path = fail_on_path
        self.fail_on_restore = fail_on_restore
        self.corrupt_after_apply = corrupt_after_apply
        self.v2_versioning = v2_versioning

        self.write_calls: list[tuple[str, str]] = []
        self.all_requests: list[tuple[str, str, dict[str, str]]] = []
        self._next_fseg_id = 500
        self._next_fstate_id = 800
        self._in_restore = False

        # Index features & segments from initial_doc
        self.project_id = int((self.doc.get("project") or {}).get("id") or 1)
        self.env_id = int(self.doc.get("id") or 10)
        self.env_key = str(self.doc.get("api_key") or "fp-demo-env")

    @classmethod
    def from_file(cls, path: Path, **kwargs: Any) -> MockFlagsmithTransport:
        return cls(json.loads(path.read_text(encoding="utf-8")), **kwargs)

    def _features_list(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for fs in self.doc.get("feature_states") or []:
            f = fs["feature"]
            mv_opts = [
                {
                    "id": (e.get("multivariate_feature_option") or {}).get("id", idx + 1),
                    "value": (e.get("multivariate_feature_option") or {}).get("value"),
                }
                for idx, e in enumerate(fs.get("multivariate_feature_state_values") or [])
            ]
            out.append(
                {
                    "id": int(f["id"]),
                    "name": f["name"],
                    "type": f.get("type", "STANDARD"),
                    "multivariate_options": mv_opts,
                }
            )
        return out

    def _apply_fsv_to_raw(self, raw_fs: dict[str, Any], payload: dict[str, Any]) -> None:
        raw_fs["enabled"] = bool(payload.get("enabled", raw_fs.get("enabled")))
        fsv = payload.get("feature_state_value")
        if isinstance(fsv, dict):
            if "boolean_value" in fsv:
                raw_fs["feature_state_value"] = fsv["boolean_value"]
            elif "integer_value" in fsv:
                raw_fs["feature_state_value"] = fsv["integer_value"]
            else:
                raw_fs["feature_state_value"] = fsv.get("string_value")
        elif fsv is not None:
            raw_fs["feature_state_value"] = fsv

        mv_in = payload.get("multivariate_feature_state_values")
        if isinstance(mv_in, list):
            by_opt = {
                int(x["multivariate_feature_option"]): float(x["percentage_allocation"])
                for x in mv_in
            }
            for entry in raw_fs.get("multivariate_feature_state_values") or []:
                opt_id = (entry.get("multivariate_feature_option") or {}).get("id")
                if opt_id in by_opt:
                    entry["percentage_allocation"] = by_opt[int(opt_id)]

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method.upper()
        self.all_requests.append((method, path, dict(request.headers)))

        if method in ("POST", "PUT", "PATCH", "DELETE"):
            self.write_calls.append((method, path))
            if self.fail_on_call is not None and len(self.write_calls) == self.fail_on_call:
                return httpx.Response(500, json={"detail": "injected write failure"})
            if self.fail_on_path and self.fail_on_path in path:
                return httpx.Response(500, json={"detail": "injected path failure"})
            if self.fail_on_restore and self._in_restore:
                return httpx.Response(500, json={"detail": "injected restore failure"})

        body: Any = None
        if request.content:
            try:
                body = json.loads(request.content.decode("utf-8"))
            except ValueError:
                body = None

        if method == "GET" and path == "/api/v1/environment-document/":
            if self.corrupt_after_apply and self.write_calls:
                # Simulate ineffective/corrupted state where write did not clear violation
                bad_doc = copy.deepcopy(self.doc)
                for fs in bad_doc.get("feature_states") or []:
                    if fs["feature"]["name"] == "legacy_tax_rules":
                        fs["enabled"] = False
                return httpx.Response(200, json=bad_doc)
            return httpx.Response(200, json=self.doc)

        if method == "GET" and path == "/api/v1/projects/":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": self.project_id,
                        "name": (self.doc.get("project") or {}).get("name", "demo"),
                    }
                ],
            )

        if method == "GET" and path == "/api/v1/environments/":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": self.env_id,
                        "name": self.doc.get("name", "demo"),
                        "api_key": self.env_key,
                        "use_v2_feature_versioning": self.v2_versioning,
                    }
                ],
            )

        if method == "GET" and path == f"/api/v1/projects/{self.project_id}/features/":
            return httpx.Response(200, json=self._features_list())

        if method == "GET" and path == f"/api/v1/projects/{self.project_id}/segments/":
            segs = [
                {"id": int(s["id"]), "name": s["name"], "rules": s.get("rules", [])}
                for s in (self.doc.get("project") or {}).get("segments") or []
            ]
            return httpx.Response(200, json=segs)

        if method == "GET" and path.startswith(f"/api/v1/projects/{self.project_id}/segments/"):
            sid = int(path.rstrip("/").split("/")[-1])
            seg = next(s for s in self.doc["project"]["segments"] if int(s["id"]) == sid)
            return httpx.Response(200, json=seg)

        if method == "PUT" and path.startswith(f"/api/v1/projects/{self.project_id}/segments/"):
            sid = int(path.rstrip("/").split("/")[-1])
            for seg in self.doc["project"]["segments"]:
                if int(seg["id"]) == sid and isinstance(body, dict):
                    seg["rules"] = body.get("rules", seg["rules"])
                    return httpx.Response(200, json=seg)
            return httpx.Response(404)

        if method == "GET" and path == "/api/v1/features/featurestates/":
            fid = int(request.url.params.get("feature", 0))
            out: list[dict[str, Any]] = []
            for fs in self.doc.get("feature_states") or []:
                if int(fs["feature"]["id"]) == fid:
                    out.append(
                        {
                            "id": int(fs.get("django_id") or fid),
                            "feature": fid,
                            "feature_segment": None,
                            "enabled": fs["enabled"],
                            "feature_state_value": fs.get("feature_state_value"),
                        }
                    )
            for seg in (self.doc.get("project") or {}).get("segments") or []:
                for fs in seg.get("feature_states") or []:
                    if int(fs["feature"]["id"]) == fid:
                        out.append(
                            {
                                "id": int(fs["django_id"]),
                                "feature": fid,
                                "feature_segment": int(
                                    fs.get("feature_segment_id") or fs["django_id"]
                                ),
                                "enabled": fs["enabled"],
                                "feature_state_value": fs.get("feature_state_value"),
                            }
                        )
            return httpx.Response(200, json=out)

        if method == "GET" and path == "/api/v1/features/feature-segments/":
            fid = int(request.url.params.get("feature", 0))
            out_fseg: list[dict[str, Any]] = []
            for seg in (self.doc.get("project") or {}).get("segments") or []:
                for fs in seg.get("feature_states") or []:
                    if int(fs["feature"]["id"]) == fid:
                        fseg_id = int(fs.get("feature_segment_id") or fs["django_id"])
                        out_fseg.append(
                            {
                                "id": fseg_id,
                                "segment": int(seg["id"]),
                                "feature": fid,
                                "priority": int(
                                    (fs.get("feature_segment") or {}).get("priority", 0)
                                ),
                            }
                        )
            return httpx.Response(200, json=out_fseg)

        if method == "POST" and path == "/api/v1/features/feature-segments/":
            self._next_fseg_id += 1
            self._next_fstate_id += 1
            fseg_id = self._next_fseg_id
            fid = int(body["feature"])
            sid = int(body["segment"])
            prio = int(body.get("priority", 0))
            tmpl = copy.deepcopy(
                next(fs for fs in self.doc["feature_states"] if int(fs["feature"]["id"]) == fid)
            )
            tmpl["django_id"] = self._next_fstate_id
            tmpl["feature_segment_id"] = fseg_id
            tmpl["feature_segment"] = {"priority": prio}
            seg = next(s for s in self.doc["project"]["segments"] if int(s["id"]) == sid)
            seg.setdefault("feature_states", []).append(tmpl)
            return httpx.Response(
                201,
                json={"id": fseg_id, "segment": sid, "feature": fid, "priority": prio},
            )

        if method == "POST" and path == "/api/v1/features/featurestates/":
            fseg_id = body.get("feature_segment")
            for seg in (self.doc.get("project") or {}).get("segments") or []:
                for fs in seg.get("feature_states") or []:
                    if int(fs.get("feature_segment_id") or fs["django_id"]) == int(fseg_id):
                        self._apply_fsv_to_raw(fs, body)
                        return httpx.Response(201, json={"id": fs["django_id"], **body})
            return httpx.Response(404)

        if method == "PUT" and path.startswith("/api/v1/features/featurestates/"):
            target_id = int(path.rstrip("/").split("/")[-1])
            for fs in self.doc.get("feature_states") or []:
                if int(fs.get("django_id") or fs["feature"]["id"]) == target_id:
                    self._apply_fsv_to_raw(fs, body)
                    return httpx.Response(200, json={"id": target_id})
            for seg in (self.doc.get("project") or {}).get("segments") or []:
                for fs in seg.get("feature_states") or []:
                    if int(fs["django_id"]) == target_id:
                        self._apply_fsv_to_raw(fs, body)
                        return httpx.Response(200, json={"id": target_id})
            return httpx.Response(404)

        if method == "DELETE" and path.startswith("/api/v1/features/feature-segments/"):
            self._in_restore = True
            fseg_id = int(path.rstrip("/").split("/")[-1])
            for seg in (self.doc.get("project") or {}).get("segments") or []:
                seg["feature_states"] = [
                    fs
                    for fs in (seg.get("feature_states") or [])
                    if int(fs.get("feature_segment_id") or fs["django_id"]) != fseg_id
                ]
            return httpx.Response(204)

        if method == "POST" and path == "/api/v1/features/feature-segments/update-priorities/":
            prio_map = {int(item["id"]): int(item["priority"]) for item in body}
            for seg in (self.doc.get("project") or {}).get("segments") or []:
                for fs in seg.get("feature_states") or []:
                    fid_or = int(fs.get("feature_segment_id") or fs["django_id"])
                    if fid_or in prio_map:
                        fs.setdefault("feature_segment", {})["priority"] = prio_map[fid_or]
            return httpx.Response(200, json=body)

        return httpx.Response(404, json={"detail": f"Unhandled mock route: {method} {path}"})
