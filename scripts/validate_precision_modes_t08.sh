#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: TensorRT Precision Modes Validation (Test Vector T-08)
# ARM64 sm_87 (Jetson Orin) - FP16, TF32, INT8 validation
# Run this ON the Jetson Orin device after deploying build artifacts.
# =============================================================================

set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

PROJECT_DIR="${PROJECT_DIR:-$HOME/Q250-V3-Opti}"
MODEL_PATH="${MODEL_PATH:-$PROJECT_DIR/checkpoints/multiclass/best_model.pth}"
CALIB_DATA="${CALIB_DATA:-$PROJECT_DIR/data/calibration}"
OUTPUT_DIR="${OUTPUT_DIR:-$PROJECT_DIR/tensorrt_models}"
MODEL_NAME="${MODEL_NAME:-audio_classifier}"
TASK="${TASK:-multiclass}"
CALIB_BATCHES="${CALIB_BATCHES:-32}"
CALIB_BATCH_SIZE="${CALIB_BATCH_SIZE:-32}"
CALIB_PERCENTILE="${CALIB_PERCENTILE:-99.9}"

echo ""
echo "============================================================"
echo "  Q250-V3-Opti TensorRT Precision Modes Validation (T-08)"
echo "  Target: ARM64 sm_87 (Jetson Orin)"
echo "============================================================"
echo ""

# Verify we're on ARM64 Jetson Orin
ARCH=$(uname -m)
log_info "Architecture: ${ARCH}"
if [[ "${ARCH}" != "aarch64" ]]; then
    log_err "FAIL: Not ARM64 (got ${ARCH}) - This test requires Jetson Orin"
    exit 1
fi
log_ok "ARM64 confirmed"

# Verify Jetson Orin
JETSON_MODEL=$(cat /proc/device-tree/model 2>/dev/null | tr -d '\0' || echo "unknown")
log_info "Device model: ${JETSON_MODEL}"
if ! echo "${JETSON_MODEL}" | grep -qi "orin"; then
    log_err "FAIL: Not a Jetson Orin device"
    exit 1
fi
log_ok "Jetson Orin detected"

# Verify GPU compute capability
COMPUTE_CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 || echo "unknown")
log_info "Compute Capability: ${COMPUTE_CAP}"
if ! echo "${COMPUTE_CAP}" | grep -q "8.7"; then
    log_warn "WARN: Expected sm_87, got ${COMPUTE_CAP}"
fi

# Verify TensorRT
if ! python3 -c "import tensorrt" 2>/dev/null; then
    log_err "FAIL: TensorRT not available"
    exit 1
fi
TRT_VERSION=$(python3 -c "import tensorrt; print(tensorrt.__version__)")
log_ok "TensorRT ${TRT_VERSION} available"

# Verify model checkpoint
if [[ ! -f "${MODEL_PATH}" ]]; then
    log_err "FAIL: Model checkpoint not found: ${MODEL_PATH}"
    exit 1
fi
log_ok "Model checkpoint found: ${MODEL_PATH}"

# Verify calibration data for INT8
if [[ ! -d "${CALIB_DATA}" ]]; then
    log_warn "WARN: Calibration data not found at ${CALIB_DATA} - INT8 validation will be skipped"
    CALIB_DATA=""
else
    log_ok "Calibration data found: ${CALIB_DATA}"
fi

# Run Python validation script
log_info "Running precision modes validation..."

cd "${PROJECT_DIR}"

python3 scripts/validate_tensorrt_precision_modes.py \
    --model_path "${MODEL_PATH}" \
    --output_dir "${OUTPUT_DIR}" \
    --model_name "${MODEL_NAME}" \
    --task "${TASK}" \
    --calib_data "${CALIB_DATA}" \
    --calib_batches "${CALIB_BATCHES}" \
    --calib_batch_size "${CALIB_BATCH_SIZE}" \
    --calib_percentile "${CALIB_PERCENTILE}" \
    --benchmark_iterations 100

VALIDATION_EXIT_CODE=$?

if [[ ${VALIDATION_EXIT_CODE} -eq 0 ]]; then
    log_ok "Test Vector T-08: ALL PRECISION MODES VALIDATED SUCCESSFULLY"
    
    # Print summary of generated artifacts
    echo ""
    log_info "Generated artifacts in ${OUTPUT_DIR}:"
    for engine in "${OUTPUT_DIR}"/*.engine; do
        [[ -f "${engine}" ]] && echo "  $(basename ${engine}): $(du -h ${engine} | cut -f1), SHA256: $(sha256sum ${engine} | cut -d' ' -f1)"
    done
    for calib in "${OUTPUT_DIR}"/*.calib; do
        [[ -f "${calib}" ]] && echo "  $(basename ${calib}): $(du -h ${calib} | cut -f1), SHA256: $(sha256sum ${calib} | cut -d' ' -f1)"
    done
    
    exit 0
else
    log_err "Test Vector T-08: VALIDATION FAILED"
    exit 1
fi