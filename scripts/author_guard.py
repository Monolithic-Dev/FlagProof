"""GitHub PR author guard (S-05, E-50): block agent-authored edits to flagproof.yaml."""

from __future__ import annotations

import subprocess
import sys


def is_agent_author(name: str, email: str, trailers: str = "") -> bool:
    """Return True if commit metadata identifies an automated bot or Flagproof agent."""
    low_name = name.strip().lower()
    low_email = email.strip().lower()
    if "[bot]" in low_name or "[bot]" in low_email:
        return True
    if low_name == "flagproof-agent" or low_email.startswith("flagproof-agent"):
        return True
    for line in trailers.splitlines():
        if line.strip().lower() == "flagproof-agent":
            return True
    return False


def check_flagproof_yaml_commits(base_ref: str, head_ref: str = "HEAD") -> list[str]:
    """Return offending author names for commits touching flagproof.yaml."""
    cmd = [
        "git",
        "log",
        "--format=%H%x09%an%x09%ae%x09%(trailers:key=Generated-by,valueonly)",
        f"{base_ref}..{head_ref}",
        "--",
        "flagproof.yaml",
    ]
    out = subprocess.check_output(cmd, text=True, stderr=subprocess.PIPE)
    bad_authors: list[str] = []
    for row in out.splitlines():
        if not row.strip():
            continue
        parts = row.split("\t", 3)
        name = parts[1] if len(parts) > 1 else ""
        email = parts[2] if len(parts) > 2 else ""
        trailers = parts[3] if len(parts) > 3 else ""
        if is_agent_author(name, email, trailers):
            bad_authors.append(name or email or "flagproof-agent")
    return bad_authors


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    base_ref = args[0] if args else "origin/main"
    head_ref = args[1] if len(args) > 1 else "HEAD"
    bad = check_flagproof_yaml_commits(base_ref, head_ref)
    if bad:
        print(
            f"flagproof.yaml was edited by an agent identity ({bad[0]}). "
            "Invariants must be authored by a human.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
