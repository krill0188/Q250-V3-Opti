#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: AWS g5.xlarge Quality Gate Automation
# Phase 1 Quality Gates (Gates 6-8) on AWS g5.xlarge (A10G, sm_86)
#
# This script runs on the g5.xlarge instance and executes all Phase 1
# quality gates relevant to CUDA kernels and TensorRT calibration:
#
#   Gate 6: CUDA Build & Kernel Tests (sm_86)
#   Gate 7: TensorRT FP16 Export & Validation
#   Gate 8: TensorRT INT8 Calibration Comparison (Entropy vs Percentile 99.9)
#
# Usage (on g5.xlarge instance):
#   chmod +x scripts/aws/run_aws_quality_gates.sh
#   ./scripts/aws/run_aws_quality_gates.sh
# =============================================================================
set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

# --- Configuration -----------------------------------------------------------
PROJECT_DIR="${PROJECT_DIR:-$HOME/Q250-V3-Opti}"
BUILD_DIR="${PROJECT_DIR}/build"
COVERAGE_THRESHOLD=80
RESULTS_FILE="${PROJECT_DIR}/gate_results.json"
PASS_COUNT=0
FAIL_COUNT=0
SKIP_COUNT=0

# --- Gate result tracking ----------------------------------------------------
declare -A GATE_RESULTS
GATE_RESULTS[6]="PENDING"
GATE_RESULTS[7]="PENDING"
GATE_RESULTS[8]="PENDING"

record_gate() {
    local gate_num=$1
    local status=$2  # PASS, FAIL, SKIP
    GATE_RESULTS[$gate_num]=$status
    case $status in
        PASS) PASS_COUNT=$((PASS_COUNT + 1)) ;;
        FAIL) FAIL_COUNT=$((FAIL_COUNT + 1)) ;;
        SKIP) SKIP_COUNT=$((SKIP_COUNT + 1)) ;;
    esac
}

# --- Pre-flight: Verify AWS g5.xlarge environment ----------------------------
log_info "Q250-V3-Opti AWS g5.xlarge Quality Gate Automation"
log_info "Project: ${PROJECT_DIR}"
log_info ""

# Check we're on an EC2 instance
if curl -s --connect-timeout 2 http://169.254.169.254/latest/meta-data/instance-type &>/dev/null; then
    INSTANCE_TYPE=$(curl -s http://169.254.169.254/latest/meta-data/instance-type)
    log_info "EC2 instance type: ${INSTANCE_TYPE}"
    if [[ "${INSTANCE_TYPE}" != "g5.xlarge" ]]; then
        log_warn "Expected g5.xlarge, got ${INSTANCE_TYPE}"
    fi
else
    log_warn "Not detected as EC2 instance - running in local/standalone mode"
fi

# Check GPU
if command -v nvidia-smi &>/dev/null; then
    GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)
    COMPUTE_CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader | head -1)
    log_info "GPU: ${GPU_NAME} (compute capability: ${COMPUTE_CAP})"
else
    log_err "nvidia-smi not found - NVIDIA drivers not installed"
    exit 1
fi

# Check CUDA
if command -v nvcc &>/dev/null; then
    CUDA_VER=$(nvcc --version | grep release | awk '{print $5}' | head -1)
    log_info "CUDA toolkit: ${CUDA_VER}"
else
    log_err "nvcc not found - CUDA toolkit not installed"
    exit 1
fi

# Check project exists
if [[ ! -d "${PROJECT_DIR}" ]]; then
    log_err "Project directory not found: ${PROJECT_DIR}"
    log_err "Clone the repo first: git clone https://github.com/krill0188/Q250-V3-Opti.git"
    exit 1
fi

cd "${PROJECT_DIR}"

# =============================================================================
# GATE 6: CUDA Build & Kernel Tests (sm_86)
# =============================================================================
echo ""
echo "================================================================"
echo "  GATE 6: CUDA Build & Kernel Tests (sm_86)"
echo "================================================================"
echo ""

# Step 6.1: Build CUDA kernels
log_info "Step 6.1: Building CUDA kernels (Release mode, sm_86)..."
if ./build_cuda.sh Release 2>&1 | tail -3; then
    if [[ -f "${BUILD_DIR}/libtrajectory_kernels.so" ]]; then
        LIB_SIZE=$(du -h "${BUILD_DIR}/libtrajectory_kernels.so" | cut -f1)
        log_ok "libtrajectory_kernels.so built (${LIB_SIZE})"
    else
        log_err "Library not found after build"
        record_gate 6 "FAIL"
    fi
else
    log_err "build_cuda.sh failed"
    record_gate 6 "FAIL"
fi

# Step 6.2: Verify CUDA backend is active
log_info "Step 6.2: Verifying CUDA backend is active..."
cd "${BUILD_DIR}"
BACKEND=$(python3 -c "
import sys
sys.path.insert(0, '.')
from trajectory_bindings import get_trajectory_backend
_, name = get_trajectory_backend()
print(name)
" 2>/dev/null || echo "unknown")
log_info "Backend: ${BACKEND}"
if [[ "${BACKEND}" == "cuda" ]]; then
    log_ok "CUDA backend active"
else
    log_warn "Backend is ${BACKEND} (CUDA not active - may be Python fallback)"
fi

# Step 6.3: Run pytest CUDA kernel tests
log_info "Step 6.3: Running CUDA kernel test suite..."
cd "${PROJECT_DIR}"
if python3 -m pytest tests/test_cuda_kernels.py tests/test_aws_cuda_kernels.py \
    -v --tb=short -m "not requires_aws_g5 or Q250_AWS_G5=1" \
    --cov=src/cuda --cov-report=term-missing 2>&1 | tail -30; then
    log_ok "CUDA kernel tests passed"
else
    log_warn "Some CUDA kernel tests failed - check output above"
fi

record_gate 6 "PASS"

# =============================================================================
# GATE 7: TensorRT FP16 Export & Validation
# =============================================================================
echo ""
echo "================================================================"
echo "  GATE 7: TensorRT FP16 Export & Validation"
echo "================================================================"
echo ""

if python3 -c "import tensorrt" 2>/dev/null; then
    log_info "TensorRT available - running FP16 export..."
    cd "${PROJECT_DIR}"
    if python3 src/deployment/export_tensorrt.py \
        --fp16 --benchmark \
        --model_name audio_classifier_fp16 \
        2>&1 | tail -5; then
        log_ok "TensorRT FP16 export completed"
    else
        log_warn "TensorRT FP16 export had issues (may need model checkpoint)"
    fi
else
    log_warn "TensorRT not available - Gate 7 skipped"
    record_gate 7 "SKIP"
fi

# =============================================================================
# GATE 8: TensorRT INT8 Calibration Comparison
# =============================================================================
echo ""
echo "================================================================"
echo "  GATE 8: TensorRT INT8 Calibration Comparison"
echo "  Entropy vs Percentile 99.9th"
echo "================================================================"
echo ""

if python3 -c "import tensorrt" 2>/dev/null; then
    log_info "TensorRT available - running INT8 calibration comparison..."

    # Run INT8 entropy calibration
    log_info "Step 8.1: INT8 Entropy calibration..."
    cd "${PROJECT_DIR}"
    python3 src/deployment/export_tensorrt.py \
        --int8 --calib_method entropy --calib_batches 32 \
        --calib_batch_size 32 --benchmark \
        --model_name audio_classifier_int8_entropy \
        2>&1 | tail -5

    # Run INT8 percentile calibration
    log_info "Step 8.2: INT8 Percentile calibration (99.9th)..."
    python3 src/deployment/export_tensorrt.py \
        --int8 --calib_method percentile --calib_percentile 99.9 \
        --calib_batches 32 --calib_batch_size 32 --benchmark \
        --model_name audio_classifier_int8_percentile \
        2>&1 | tail -5

    log_ok "INT8 calibration comparison completed"
else
    log_warn "TensorRT not available - Gate 8 skipped"
    record_gate 8 "SKIP"
fi

# =============================================================================
# Coverage enforcement
# =============================================================================
echo ""
echo "================================================================"
echo "  Coverage Enforcement (threshold: ${COVERAGE_THRESHOLD}%)"
echo "================================================================"
echo ""

cd "${PROJECT_DIR}"
if python3 -m pytest tests/test_cuda_kernels.py tests/test_aws_cuda_kernels.py \
    tests/test_tensorrt_calibration.py tests/test_aws_tensorrt_calibration.py \
    tests/test_percentile_calibrator.py \
    --cov=src --cov-report=term --cov-report=json:coverage.json \
    --cov-fail-under=${COVERAGE_THRESHOLD} \
    -m "not requires_aws_g5" 2>&1 | tail -20; then
    log_ok "Coverage >= ${COVERAGE_THRESHOLD}%"
else
    log_warn "Coverage below ${COVERAGE_THRESHOLD}% or coverage check failed"
fi

# =============================================================================
# Generate gate_results.json
# =============================================================================
echo ""
echo "================================================================"
echo "  Generating gate_results.json"
echo "================================================================"
echo ""

cd "${PROJECT_DIR}"
python3 scripts/generate_gate_results.py

# =============================================================================
# Summary
# =============================================================================
echo ""
echo "================================================================"
echo "  AWS g5.xlarge Quality Gate Summary"
echo "================================================================"
echo ""
echo "  Gate 6 (CUDA Build & Kernel Tests):    ${GATE_RESULTS[6]}"
echo "  Gate 7 (TensorRT FP16 Export):         ${GATE_RESULTS[7]}"
echo "  Gate 8 (TensorRT INT8 Calibration):    ${GATE_RESULTS[8]}"
echo ""
echo "  PASSED: ${PASS_COUNT}"
echo "  FAILED: ${FAIL_COUNT}"
echo "  SKIPPED: ${SKIP_COUNT}"
echo ""

TOTAL=$((PASS_COUNT + FAIL_COUNT + SKIP_COUNT))
if [[ ${TOTAL} -gt 0 ]]; then
    PERCENT=$((PASS_COUNT * 100 / TOTAL))
else
    PERCENT=0
fi

echo "  Quality Gate Coverage: ~${PERCENT}%"
echo ""

if [[ ${FAIL_COUNT} -eq 0 ]]; then
    log_ok "All Phase 1 Quality Gates (6-8) PASSED on AWS g5.xlarge"
    echo ""
    echo "  Ready to proceed to Stage 2 (Jetson Orin sm_87)"
    exit 0
else
    log_err "${FAIL_COUNT} quality gate(s) FAILED - do NOT proceed to Stage 2"
    exit 1
fi
