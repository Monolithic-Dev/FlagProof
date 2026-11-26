"""Idempotent script to seed the 'demo' environment in a live Flagsmith project."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import httpx

DEMO_FEATURES: list[dict[str, Any]] = [
    {
        "name": "new_pricing",
        "type": "MULTIVARIATE",
        "initial_value": "control",
        "default_enabled": True,
        "multivariate_options": [
            {"type": "unicode", "string_value": "B", "default_percentage_allocation": 0.0}
        ],
    },
    {"name": "legacy_tax_rules", "type": "STANDARD", "default_enabled": True},
    {"name": "bulk_discount", "type": "STANDARD", "default_enabled": False},
    {"name": "recs_v2", "type": "STANDARD", "default_enabled": False},
    {
        "name": "checkout_cta",
        "type": "MULTIVARIATE",
        "initial_value": "default",
        "default_enabled": True,
        "multivariate_options": [
            {"type": "unicode", "string_value": "upgrade", "default_percentage_allocation": 0.0},
            {"type": "unicode", "string_value": "urgency", "default_percentage_allocation": 0.0},
        ],
    },
]

DEMO_SEGMENTS: list[dict[str, Any]] = [
    {
        "name": "beta_pro",
        "rules": [
            {
                "type": "ALL",
                "conditions": [
                    {"operator": "EQUAL", "property": "plan", "value": "pro"},
                    {"operator": "PERCENTAGE_SPLIT", "property": None, "value": "30"},
                ],
                "rules": [],
            }
        ],
    },
    {
        "name": "eu_legacy_retired",
        "rules": [
            {
                "type": "ALL",
                "conditions": [
                    {"operator": "EQUAL", "property": "region", "value": "EU"},
                    {"operator": "LESS_THAN", "property": "signup_year", "value": "2022"},
                    {
                        "operator": "GREATER_THAN_INCLUSIVE",
                        "property": "app_build",
                        "value": "420",
                    },
                ],
                "rules": [],
            }
        ],
    },
    {
        "name": "eu_users",
        "rules": [
            {
                "type": "ALL",
                "conditions": [{"operator": "EQUAL", "property": "region", "value": "EU"}],
                "rules": [],
            }
        ],
    },
    {
        "name": "mobile_modern",
        "rules": [
            {
                "type": "ALL",
                "conditions": [
                    {
                        "operator": "GREATER_THAN_INCLUSIVE",
                        "property": "app_build",
                        "value": "400",
                    }
                ],
                "rules": [],
            }
        ],
    },
    {
        "name": "free_tier",
        "rules": [
            {
                "type": "ALL",
                "conditions": [{"operator": "IN", "property": "plan", "value": "free,trial"}],
                "rules": [],
            }
        ],
    },
    {
        "name": "employee",
        "rules": [
            {
                "type": "ALL",
                "conditions": [
                    {"operator": "EQUAL", "property": "is_internal", "value": "true"}
                ],
                "rules": [],
            }
        ],
    },
    {
        "name": "high_value",
        "rules": [
            {
                "type": "ALL",
                "conditions": [
                    {"operator": "EQUAL", "property": "plan", "value": "enterprise"},
                    {
                        "operator": "GREATER_THAN_INCLUSIVE",
                        "property": "seats",
                        "value": "50",
                    },
                ],
                "rules": [],
            }
        ],
    },
    {
        "name": "new_signups",
        "rules": [
            {
                "type": "ALL",
                "conditions": [
                    {
                        "operator": "GREATER_THAN_INCLUSIVE",
                        "property": "signup_year",
                        "value": "2025",
                    }
                ],
                "rules": [],
            }
        ],
    },
    {
        "name": "kr_beta",
        "rules": [
            {
                "type": "ANY",
                "conditions": [
                    {"operator": "EQUAL", "property": "region", "value": "KR"},
                    {"operator": "EQUAL", "property": "region", "value": "JP"},
                ],
                "rules": [],
            }
        ],
    },
]

DEMO_OVERRIDES: list[dict[str, Any]] = [
    {
        "feature": "new_pricing",
        "segment": "beta_pro",
        "priority": 1,
        "enabled": True,
        "variant": "B",
    },
    {
        "feature": "legacy_tax_rules",
        "segment": "eu_legacy_retired",
        "priority": 1,
        "enabled": False,
        "variant": None,
    },
    {
        "feature": "bulk_discount",
        "segment": "high_value",
        "priority": 1,
        "enabled": True,
        "variant": None,
    },
    {
        "feature": "bulk_discount",
        "segment": "eu_users",
        "priority": 2,
        "enabled": False,
        "variant": None,
    },
    {
        "feature": "bulk_discount",
        "segment": "new_signups",
        "priority": 3,
        "enabled": True,
        "variant": None,
    },
    {
        "feature": "recs_v2",
        "segment": "mobile_modern",
        "priority": 1,
        "enabled": True,
        "variant": None,
    },
    {
        "feature": "recs_v2",
        "segment": "eu_legacy_retired",
        "priority": 2,
        "enabled": False,
        "variant": None,
    },
    {
        "feature": "recs_v2",
        "segment": "kr_beta",
        "priority": 3,
        "enabled": True,
        "variant": None,
    },
    {
        "feature": "recs_v2",
        "segment": "employee",
        "priority": 4,
        "enabled": True,
        "variant": None,
    },
    {
        "feature": "checkout_cta",
        "segment": "free_tier",
        "priority": 1,
        "enabled": True,
        "variant": "upgrade",
    },
]


def _load_dotenv_if_present() -> None:
    env_path = Path(".env")
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def seed_demo(environment_name: str = "demo") -> None:
    if environment_name != "demo":
        raise SystemExit(f"Refusing to seed non-demo environment {environment_name!r}.")

    _load_dotenv_if_present()
    api_url = os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com").rstrip("/")
    admin_key = os.getenv("FLAGSMITH_ADMIN_KEY")
    if not admin_key:
        raise SystemExit("FLAGSMITH_ADMIN_KEY must be set to seed the demo environment.")

    client = httpx.Client(
        base_url=api_url,
        headers={"Authorization": f"Api-Key {admin_key}"},
        timeout=15.0,
    )

    projects_raw = client.get("/api/v1/projects/").json()
    projects = projects_raw["results"] if isinstance(projects_raw, dict) else projects_raw
    if not projects:
        raise SystemExit("No Flagsmith project found for this API key.")
    project_id = projects[0]["id"]

    envs_raw = client.get("/api/v1/environments/", params={"project": project_id}).json()
    envs = envs_raw["results"] if isinstance(envs_raw, dict) else envs_raw
    demo_env = next((e for e in envs if e["name"] == "demo"), None)
    if demo_env is None:
        raise SystemExit("Environment 'demo' not found in project.")
    if demo_env.get("use_v2_feature_versioning"):
        raise SystemExit("Environment 'demo' uses v2 feature versioning; turn it off first.")
    env_id = demo_env["id"]

    existing_features_raw = client.get(f"/api/v1/projects/{project_id}/features/").json()
    existing_features = {
        f["name"]: f
        for f in (
            existing_features_raw["results"]
            if isinstance(existing_features_raw, dict)
            else existing_features_raw
        )
    }

    created_features = 0
    for fdef in DEMO_FEATURES:
        if fdef["name"] not in existing_features:
            resp = client.post(f"/api/v1/projects/{project_id}/features/", json=fdef)
            resp.raise_for_status()
            existing_features[fdef["name"]] = resp.json()
            created_features += 1

    existing_segments_raw = client.get(f"/api/v1/projects/{project_id}/segments/").json()
    existing_segments = {
        s["name"]: s
        for s in (
            existing_segments_raw["results"]
            if isinstance(existing_segments_raw, dict)
            else existing_segments_raw
        )
    }

    created_segments = 0
    for sdef in DEMO_SEGMENTS:
        if sdef["name"] not in existing_segments:
            payload = {"name": sdef["name"], "project": project_id, "rules": sdef["rules"]}
            resp = client.post(f"/api/v1/projects/{project_id}/segments/", json=payload)
            resp.raise_for_status()
            existing_segments[sdef["name"]] = resp.json()
            created_segments += 1

    created_overrides = 0
    for odef in DEMO_OVERRIDES:
        feat = existing_features[odef["feature"]]
        seg = existing_segments[odef["segment"]]
        fsegs_raw = client.get(
            "/api/v1/features/feature-segments/",
            params={"environment": env_id, "feature": feat["id"]},
        ).json()
        fsegs = fsegs_raw["results"] if isinstance(fsegs_raw, dict) else fsegs_raw
        existing_fseg = next((fs for fs in fsegs if fs["segment"] == seg["id"]), None)
        if existing_fseg is not None:
            continue

        fseg_resp = client.post(
            "/api/v1/features/feature-segments/",
            json={
                "feature": feat["id"],
                "environment": env_id,
                "segment": seg["id"],
                "priority": odef["priority"],
            },
        )
        fseg_resp.raise_for_status()
        fseg_id = fseg_resp.json()["id"]

        fs_payload: dict[str, Any] = {
            "feature": feat["id"],
            "environment": env_id,
            "feature_segment": fseg_id,
            "enabled": odef["enabled"],
        }
        if odef["variant"] is not None:
            default_val = feat.get("initial_value") or "control"
            fs_payload["feature_state_value"] = {
                "type": "unicode",
                "string_value": default_val,
                "integer_value": None,
                "boolean_value": None,
            }
            mv_allocs = []
            for opt in feat.get("multivariate_options") or []:
                pct = 100.0 if opt.get("string_value") == odef["variant"] else 0.0
                mv_allocs.append(
                    {"multivariate_feature_option": opt["id"], "percentage_allocation": pct}
                )
            fs_payload["multivariate_feature_state_values"] = mv_allocs

        fs_resp = client.post("/api/v1/features/featurestates/", json=fs_payload)
        fs_resp.raise_for_status()
        created_overrides += 1

    print(
        f"Seeded demo environment '{environment_name}': "
        f"+{created_features} features, +{created_segments} segments, "
        f"+{created_overrides} overrides "
        f"(totals: {len(DEMO_FEATURES)} features, {len(DEMO_SEGMENTS)} segments, "
        f"{len(DEMO_OVERRIDES)} overrides)."
    )


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "demo"
    seed_demo(target)
