#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Track B Quality Gates Pre-Push Hook
# =============================================================================
# Blocks push if Track B mandatory quality gates have not been validated
# on physical Jetson Orin hardware.
#
# Install: ln -sf ../../scripts/ci/pre_push_track_b.sh .git/hooks/pre-push
# =============================================================================

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC} $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}  $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

# Check if any Track B related files were modified in this push
CHANGED_FILES=$(git diff --name-only HEAD~1..HEAD 2>/dev/null || echo "")

TRACK_B_PATTERNS=(
    "scripts/jetson_"
    "scripts/ssh_jetson"
    "deploy_package/"
    "tensorrt_models/"
    "scripts/ci/validate_track_b_gates.py"
    "scripts/ci/pre_push_track_b.sh"
    ".github/workflows/track-b"
    ".github/workflows/cloudjetson"
    ".github/workflows/jetson"
)

TRACK_B_CHANGED=false
for pattern in "${TRACK_B_PATTERNS[@]}"; do
    if echo "$CHANGED_FILES" | grep -q "$pattern"; then
        TRACK_B_CHANGED=true
        break
    fi
done

if [[ "$TRACK_B_CHANGED" == "false" ]]; then
    # No Track B files changed, allow push
    exit 0
fi

log_info "Track B related files detected in this push"
log_info "Verifying mandatory quality gate status..."

# Check for validation results
VALIDATION_FILES=(
    "phase2_validation_results.json"
    "profiling/dla_benchmark.csv"
    "tensorrt_models/calibration_cache_manifest.json"
    "profiling/tegrastats_gate4_60s.csv"
    "deploy_package/engine_manifest.json"
)

MISSING_FILES=()
for f in "${VALIDATION_FILES[@]}"; do
    if [[ ! -f "$f" ]]; then
        MISSING_FILES+=("$f")
    fi
done

if [[ ${#MISSING_FILES[@]} -gt 0 ]]; then
    log_err "Track B mandatory evidence files MISSING:"
    for f in "${MISSING_FILES[@]}"; do
        echo "  - $f"
    done
    echo ""
    log_err "Cannot push: Track B quality gates not validated on Jetson Orin hardware"
    echo ""
    echo "To validate Track B gates:"
    echo "  1. Ensure CloudJetson API key is configured"
    echo "  2. Run: gh workflow run track-b-quality-gates.yml -f cloudjetson_api_key=\$CLOUDJETSON_API_KEY"
    echo "  3. Wait for all 5 gates to PASS"
    echo "  4. Download artifacts and verify phase2_validation_results.json"
    echo ""
    exit 1
fi

# Validate the results file
log_info "Validating phase2_validation_results.json..."
python3 -c "
import json, sys
with open('phase2_validation_results.json') as f:
    data = json.load(f)

summary = data.get('summary', {})
failed = summary.get('failed', -1)
all_pass = summary.get('all_gates_pass', False)
stop_condition = summary.get('stop_condition', '')

if failed != 0:
    print(f'FAIL: {failed} gate(s) failed')
    sys.exit(1)
if not all_pass:
    print('FAIL: all_gates_pass is false')
    sys.exit(1)
if 'Track B PASS' not in stop_condition:
    print(f'FAIL: stop_condition not met: {stop_condition}')
    sys.exit(1)
print('PASS: All Track B gates verified')
" || {
    log_err "phase2_validation_results.json validation FAILED"
    echo ""
    echo "Track B mandatory quality gates have not passed."
    echo "Run the Track B validation pipeline on Jetson Orin before pushing."
    exit 1
}

log_ok "Track B mandatory quality gates verified — push allowed"
exit 0