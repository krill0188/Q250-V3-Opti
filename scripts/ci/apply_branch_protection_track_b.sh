#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Apply GitHub Branch Protection Rules for Track B PR-Blocking Gates
# Applies the mandatory PR-blocking gate criteria for Track B (Jetson Orin sm_87)
# 5 Critical Gates: DLA Execution, Native INT8 Cache, ARM64 Engine, Power/Thermal, System Integration
# =============================================================================
# Usage: gh api --method PUT /repos/{owner}/{repo}/branches/main/protection --input branch-protection-track-b.json
# Requires: gh CLI with admin:repo_hook, repo permissions
# =============================================================================

set -euo pipefail

OWNER="${GITHUB_OWNER:-$(gh repo view --json owner --jq .owner.login)}"
REPO="${GITHUB_REPO:-$(gh repo view --json name --jq .name)}"

echo "Applying Track B branch protection to ${OWNER}/${REPO}:main"

cat <<'EOF' > /tmp/branch-protection-track-b.json
{
  "required_status_checks": {
    "strict": true,
    "contexts": [
      "Gate B1: DLA Execution & Layer Assignment",
      "Gate B2: Native INT8 .calib Cache",
      "Gate B3: Power/Thermal MAXN tegrastats 60s",
      "Gate B4: ARM64 sm_87 Engine Build & Deploy",
      "Gate B5: System Integration (--full)",
      "Enforce All 5 Mandatory Gates PASS"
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

echo "Track B Branch protection configuration:"
cat /tmp/branch-protection-track-b.json

echo ""
echo "To apply, run:"
echo "  gh api --method PUT /repos/${OWNER}/${REPO}/branches/main/protection --input /tmp/branch-protection-track-b.json"
echo ""
echo "Or manually configure in GitHub UI:"
echo "  Settings → Branches → Branch protection rules → Add rule for 'main'"
echo "  Required status checks (Track B - Jetson Orin sm_87):"
echo "    - Gate B1: DLA Execution & Layer Assignment"
echo "    - Gate B2: Native INT8 .calib Cache"
echo "    - Gate B3: Power/Thermal MAXN tegrastats 60s"
echo "    - Gate B4: ARM64 sm_87 Engine Build & Deploy"
echo "    - Gate B5: System Integration (--full)"
echo "    - Enforce All 5 Mandatory Gates PASS"
echo ""
echo "Note: Track B gates require CloudJetson Jetson Orin hardware (sm_87)."
echo "      These gates run via workflow_dispatch or scheduled triggers, not on every PR."
echo "      For PR blocking, use the 'Enforce All 5 Mandatory Gates PASS' status check"
echo "      which runs after all 5 gates complete."
echo ""
echo "Workflow triggers for Track B gates:"
echo "  - Manual: gh workflow run track-b-quality-gates.yml -f cloudjetson_api_key=\$CLOUDJETSON_API_KEY"
echo "  - Tags: Push tags matching 'v*-track-b*'"
echo "  - Schedule: Weekly Monday 3 AM UTC"
echo ""
echo "Pre-push hook for Track B (install locally):"
echo "  ln -sf ../../scripts/ci/pre_push_track_b.sh .git/hooks/pre-push"
