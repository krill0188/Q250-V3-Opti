#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: INT8 Calibration Gate Validation Runner
# =============================================================================
# Runs the native INT8 calibration validation on Jetson Orin (sm_87, ARM64)
# This script should be executed ON the target Jetson Orin device.
# =============================================================================

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

PROJECT_DIR="${PROJECT_DIR:-$HOME/Q250-V3-Opti}"
SCRIPT_PATH="${PROJECT_DIR}/scripts/validate_int8_calibration_gate.py"
OUTPUT_DIR="${OUTPUT_DIR:-${PROJECT_DIR}/validation_results/int8_calibration_gate}"

echo ""
echo "============================================================"
echo "  Q250-V3-Opti: INT8 Calibration Gate Validation"
echo "  Target: Jetson Orin (sm_87, ARM64)"
echo "============================================================"
echo ""

# Check prerequisites
log_info "Checking prerequisites..."

# Check architecture
ARCH=$(uname -m)
log_info "Architecture: ${ARCH}"
if [[ "${ARCH}" != "aarch64" ]]; then
    log_err "This script must run on ARM64 (Jetson Orin)"
    exit 1
fi

# Check Jetson Orin
JETSON_MODEL=$(cat /proc/device-tree/model 2>/dev/null | tr -d '\0' || echo "unknown")
log_info "Device: ${JETSON_MODEL}"
if ! echo "${JETSON_MODEL}" | grep -qi "orin"; then
    log_warn "Not a Jetson Orin device. Validation may not be representative."
fi

# Check CUDA
if ! command -v nvcc &>/dev/null; then
    log_err "CUDA toolkit not found (nvcc missing)"
    exit 1
fi
CUDA_VER=$(nvcc --version | grep release | awk '{print $5}' | head -1)
log_ok "CUDA: ${CUDA_VER}"

# Check TensorRT
if ! python3 -c "import tensorrt" 2>/dev/null; then
    log_err "TensorRT Python package not available"
    exit 1
fi
TRT_VER=$(python3 -c "import tensorrt as trt; print(trt.__version__)" 2>/dev/null || echo "unknown")
log_ok "TensorRT: ${TRT_VER}"

# Check GPU compute capability
COMPUTE_CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null || echo "unknown")
log_info "GPU Compute Capability: ${COMPUTE_CAP}"
if [[ "${COMPUTE_CAP}" != "8.7" ]]; then
    log_warn "Expected sm_87 (Jetson Orin), got ${COMPUTE_CAP}"
fi

# Check validation script
if [[ ! -f "${SCRIPT_PATH}" ]]; then
    log_err "Validation script not found: ${SCRIPT_PATH}"
    exit 1
fi

# Check model checkpoints
BINARY_MODEL="${PROJECT_DIR}/checkpoints/binary/best_model.pth"
MULTICLASS_MODEL="${PROJECT_DIR}/checkpoints/multiclass/best_model.pth"

if [[ ! -f "${BINARY_MODEL}" ]]; then
    log_err "Binary model not found: ${BINARY_MODEL}"
    exit 1
fi
if [[ ! -f "${MULTICLASS_MODEL}" ]]; then
    log_err "Multiclass model not found: ${MULTICLASS_MODEL}"
    exit 1
fi
log_ok "Model checkpoints found"

# Check calibration data
CALIB_DATA="${PROJECT_DIR}/calibration_data/calibration_data.npy"
if [[ ! -f "${CALIB_DATA}" ]]; then
    log_warn "Calibration data not found at ${CALIB_DATA}, will use synthetic data"
else
    log_ok "Calibration data found"
fi

# Run validation
log_info "Starting INT8 Calibration Gate Validation..."
echo ""

cd "${PROJECT_DIR}"

python3 "${SCRIPT_PATH}" \
    --output_dir "${OUTPUT_DIR}" \
    --models all \
    2>&1 | tee "${OUTPUT_DIR}/validation.log"

EXIT_CODE=${PIPESTATUS[0]}

echo ""
echo "============================================================"
if [[ ${EXIT_CODE} -eq 0 ]]; then
    log_ok "INT8 CALIBRATION GATE: PASSED"
    echo "============================================================"
else
    log_err "INT8 CALIBRATION GATE: FAILED (exit code: ${EXIT_CODE})"
    echo "============================================================"
fi

# Print results summary
RESULTS_FILE="${OUTPUT_DIR}/int8_calibration_gate_results.json"
if [[ -f "${RESULTS_FILE}" ]]; then
    echo ""
    log_info "Results summary:"
    python3 -c "
import json
with open('${RESULTS_FILE}') as f:
    r = json.load(f)
print(f\"  Timestamp: {r['timestamp']}\")
print(f\"  Host: {r['host']}\")
print(f\"  GPU: {r['gpu']}\")
print(f\"  Overall: {'PASS' if r['overall_pass'] else 'FAIL'}\")
for model, mres in r['models'].items():
    status = 'PASS' if mres['overall_pass'] else 'FAIL'
    print(f\"  {model}: {status}\")
    if 'accuracy' in mres:
        for calib, acc in mres['accuracy'].items():
            print(f\"    {calib}: abs={acc.get('max_abs_diff', 'N/A'):.6f}, rel={acc.get('max_rel_diff', 'N/A'):.6f}\")
    if 'determinism' in mres:
        for calib, det in mres['determinism'].items():
            print(f\"    {calib} determinism: {'PASS' if det.get('pass') else 'FAIL'}\")
"
fi

exit ${EXIT_CODE}