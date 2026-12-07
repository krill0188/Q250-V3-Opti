#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Apply GitHub Branch Protection Rules for Track A PR-Blocking Gates
# Applies the mandatory PR-blocking gate criteria defined in
# docs/PR_BLOCKING_GATE_CRITERIA_TRACK_A.md
# =============================================================================
# Usage: gh api --method PUT /repos/{owner}/{repo}/branches/main/protection --input branch-protection.json
# Requires: gh CLI with admin:repo_hook, repo permissions
# =============================================================================

set -euo pipefail

OWNER="${GITHUB_OWNER:-$(gh repo view --json owner --jq .owner.login)}"
REPO="${GITHUB_REPO:-$(gh repo view --json name --jq .name)}"

echo "Applying branch protection to ${OWNER}/${REPO}:main"

cat <<'EOF' > /tmp/branch-protection.json
{
  "required_status_checks": {
    "strict": true,
    "contexts": [
      "Gate 1: Lint & Format Check",
      "Gate 2: Unit Tests (CPU) (3.10)",
      "Gate 2: Unit Tests (CPU) (3.11)",
      "Gate 3: MAVLink Generation Test",
      "Gate 5: Docker Compose Validate"
    ]
  },
  "enforce_admins": false,
  "required_pull_request_reviews": {
    "dismiss_stale_reviews": true,
    "require_code_owner_reviews": false,
    "required_approving_review_count": 1,
    "require_last_push_approval": false
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "block_creations": false,
  "required_conversation_resolution": true,
  "lock_branch": false,
  "allow_fork_syncing": true
}
EOF

echo "Branch protection configuration:"
cat /tmp/branch-protection.json

echo ""
echo "To apply, run:"
echo "  gh api --method PUT /repos/${OWNER}/${REPO}/branches/main/protection --input /tmp/branch-protection.json"
echo ""
echo "Or manually configure in GitHub UI:"
echo "  Settings → Branches → Branch protection rules → Add rule for 'main'"
echo "  Required status checks:"
echo "    - Gate 1: Lint & Format Check"
echo "    - Gate 2: Unit Tests (CPU) (3.10)"
echo "    - Gate 2: Unit Tests (CPU) (3.11)"
echo "    - Gate 3: MAVLink Generation Test"
echo "    - Gate 5: Docker Compose Validate"