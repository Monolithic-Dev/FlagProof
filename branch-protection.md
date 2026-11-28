# GitHub Branch Protection & Environment Sign-off Checklist

To enforce Flagproof's human sign-off boundary (`security-privacy.md` S-03, S-05):

1. **`main` branch protection rules:**
   - Require a pull request before merging.
   - Require approvals (>= 1) and **Require review from Code Owners** (enforced by `.github/CODEOWNERS` protecting `flagproof.yaml` and `fixes/`).
   - Require status checks to pass before merging:
     - `ci` (ruff, mypy, test suite)
     - `Flagproof Demo Verification` (and `Flagproof Live Environment Check` when secrets configured).
   - Block force pushes and direct pushes to `main`.
2. **`flagsmith-prod` GitHub Environment (`flagproof-apply.yml`):**
   - Store `FLAGSMITH_ADMIN_KEY` only as an **Environment secret** on `flagsmith-prod` (never at repository level).
   - Enable **Required reviewers** on `flagsmith-prod` when repository visibility is `public`.
   - `flagproof-apply.yml` uses `concurrency: { group: flagsmith-prod, cancel-in-progress: false }` to serialize production writes.
