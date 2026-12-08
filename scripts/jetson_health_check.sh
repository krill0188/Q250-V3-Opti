#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Jetson Orin Health Check Script
# =============================================================================
# Quick validation of DLA, GPU, and CPU visibility on Jetson Orin.
# Run this script directly on the Jetson Orin device.
# Exit codes: 0 = all checks passed, 1 = critical failure, 2 = warnings only
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

CRITICAL_FAILED=0
WARNINGS=0

# =============================================================================
# Check 1: CPU / Architecture
# =============================================================================
check_cpu() {
    log_info "Check 1/6: CPU Architecture & Core Count"
    
    ARCH=$(uname -m)
    log_info "  Architecture: ${ARCH}"
    
    if [[ "${ARCH}" == "aarch64" ]]; then
        log_ok "  ARM64 architecture confirmed"
    else
        log_err "  Expected aarch64, got ${ARCH}"
        CRITICAL_FAILED=1
    fi
    
    CPU_CORES=$(nproc)
    log_info "  CPU cores: ${CPU_CORES}"
    
    # Check for Cortex-A78AE (Orin)
    CPU_MODEL=$(cat /proc/cpuinfo | grep -m1 "model name" | cut -d: -f2 | xargs || echo "unknown")
    log_info "  CPU model: ${CPU_MODEL}"
    
    if echo "${CPU_MODEL}" | grep -qi "cortex-a78ae\|orin"; then
        log_ok "  Cortex-A78AE (Orin) CPU detected"
    else
        log_warn "  CPU model not explicitly Orin - may be different ARM64 device"
        WARNINGS=$((WARNINGS + 1))
    fi
    
    echo ""
}

# =============================================================================
# Check 2: GPU Visibility
# =============================================================================
check_gpu() {
    log_info "Check 2/6: GPU Visibility & Compute Capability"
    
    if ! command -v nvidia-smi &>/dev/null; then
        log_err "  nvidia-smi not found - NVIDIA drivers not installed"
        CRITICAL_FAILED=1
        echo ""
        return
    fi
    
    GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1 || echo "unknown")
    log_info "  GPU: ${GPU_NAME}"
    
    if echo "${GPU_NAME}" | grep -qi "orin\|t234"; then
        log_ok "  Jetson Orin GPU detected"
    else
        log_warn "  GPU name doesn't explicitly mention Orin"
        WARNINGS=$((WARNINGS + 1))
    fi
    
    COMPUTE_CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 || echo "unknown")
    log_info "  Compute Capability: ${COMPUTE_CAP}"
    
    if [[ "${COMPUTE_CAP}" == "8.7" ]]; then
        log_ok "  sm_87 (Orin) confirmed"
    else
        log_warn "  Expected sm_87 (8.7), got ${COMPUTE_CAP}"
        WARNINGS=$((WARNINGS + 1))
    fi
    
    GPU_MEM=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 || echo "unknown")
    log_info "  GPU Memory: ${GPU_MEM} MiB"
    
    DRIVER_VER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1 || echo "unknown")
    log_info "  Driver Version: ${DRIVER_VER}"
    
    echo ""
}

# =============================================================================
# Check 3: CUDA Toolkit
# =============================================================================
check_cuda() {
    log_info "Check 3/6: CUDA Toolkit"
    
    if command -v nvcc &>/dev/null; then
        CUDA_VER=$(nvcc --version | grep release | awk '{print $5}' | head -1 || echo "unknown")
        log_ok "  nvcc found: ${CUDA_VER}"
    else
        log_err "  nvcc not found - CUDA toolkit not installed"
        CRITICAL_FAILED=1
    fi
    
    if [[ -d /usr/local/cuda ]]; then
        log_ok "  /usr/local/cuda exists"
    else
        log_warn "  /usr/local/cuda not found"
        WARNINGS=$((WARNINGS + 1))
    fi
    
    echo ""
}

# =============================================================================
# Check 4: TensorRT & DLA
# =============================================================================
check_tensorrt_dla() {
    log_info "Check 4/6: TensorRT & DLA (Deep Learning Accelerator)"
    
    if ! python3 -c "import tensorrt" 2>/dev/null; then
        log_err "  TensorRT not importable in Python"
        CRITICAL_FAILED=1
        echo ""
        return
    fi
    
    TRT_VER=$(python3 -c "import tensorrt; print(tensorrt.__version__)" 2>/dev/null)
    log_ok "  TensorRT version: ${TRT_VER}"
    
    # Check DLA cores
    DLA_INFO=$(python3 -c "
import tensorrt as trt
logger = trt.Logger(trt.Logger.WARNING)
builder = trt.Builder(logger)
print(f'DLA_CORES={builder.num_DLA_cores}')
print(f'FP16_FAST={builder.platform_has_fast_fp16}')
print(f'INT8_FAST={builder.platform_has_fast_int8}')
" 2>/dev/null || echo "DLA_CORES=0")
    
    DLA_CORES=$(echo "${DLA_INFO}" | grep "DLA_CORES" | cut -d= -f2)
    FP16_FAST=$(echo "${DLA_INFO}" | grep "FP16_FAST" | cut -d= -f2)
    INT8_FAST=$(echo "${DLA_INFO}" | grep "INT8_FAST" | cut -d= -f2)
    
    log_info "  DLA cores: ${DLA_CORES}"
    log_info "  FP16 fast path: ${FP16_FAST}"
    log_info "  INT8 fast path: ${INT8_FAST}"
    
    if [[ "${DLA_CORES}" -gt 0 ]]; then
        log_ok "  DLA hardware available (${DLA_CORES} core(s))"
    else
        log_warn "  No DLA cores on this Orin variant (Orin NX 8GB has 0)"
        WARNINGS=$((WARNINGS + 1))
    fi
    
    echo ""
}

# =============================================================================
# Check 5: JetPack & OS
# =============================================================================
check_jetpack() {
    log_info "Check 5/6: JetPack & OS Version"
    
    JETSON_MODEL=$(cat /proc/device-tree/model 2>/dev/null | tr -d '\0' || echo "unknown")
    log_info "  Device Model: ${JETSON_MODEL}"
    
    if echo "${JETSON_MODEL}" | grep -qi "orin"; then
        log_ok "  Jetson Orin confirmed"
    else
        log_warn "  Device model doesn't mention Orin"
        WARNINGS=$((WARNINGS + 1))
    fi
    
    # Check JetPack version
    JP_VERSION=$(dpkg -l | grep nvidia-jetpack | awk '{print $3}' | head -1 || echo "unknown")
    log_info "  JetPack version: ${JP_VERSION}"
    
    if echo "${JP_VERSION}" | grep -q "^6\."; then
        log_ok "  JetPack 6.x detected"
    else
        log_warn "  Expected JetPack 6.x, got ${JP_VERSION}"
        WARNINGS=$((WARNINGS + 1))
    fi
    
    # Check L4T version
    L4T_VERSION=$(cat /etc/nv_tegra_release 2>/dev/null | head -1 || echo "unknown")
    log_info "  L4T: ${L4T_VERSION}"
    
    echo ""
}

# =============================================================================
# Check 6: Python Dependencies (pycuda, numpy, onnx)
# =============================================================================
check_python_deps() {
    log_info "Check 6/6: Python Dependencies"
    
    for pkg in pycuda numpy onnx torch; do
        if python3 -c "import ${pkg}" 2>/dev/null; then
            VER=$(python3 -c "import ${pkg}; print(getattr(${pkg}, '__version__', 'unknown'))" 2>/dev/null)
            log_ok "  ${pkg}: ${VER}"
        else
            log_warn "  ${pkg} not available"
            WARNINGS=$((WARNINGS + 1))
        fi
    done
    
    echo ""
}

# =============================================================================
# Summary
# =============================================================================
print_summary() {
    echo "============================================================"
    echo "  Jetson Orin Health Check Summary"
    echo "============================================================"
    
    if [[ ${CRITICAL_FAILED} -eq 0 && ${WARNINGS} -eq 0 ]]; then
        log_ok "ALL CHECKS PASSED - Jetson Orin ready for DLA workloads"
        echo ""
        exit 0
    elif [[ ${CRITICAL_FAILED} -eq 0 ]]; then
        log_warn "PASSED WITH WARNINGS (${WARNINGS} warning(s)) - Functional but review warnings"
        echo ""
        exit 2
    else
        log_err "CRITICAL FAILURES (${CRITICAL_FAILED} critical, ${WARNINGS} warnings) - Not ready for DLA workloads"
        echo ""
        exit 1
    fi
}

# =============================================================================
# Main
# =============================================================================
main() {
    echo "============================================================"
    echo "  Q250-V3-Opti Jetson Orin Health Check"
    echo "  $(date -u '+%Y-%m-%d %H:%M:%S UTC')"
    echo "============================================================"
    echo ""
    
    check_cpu
    check_gpu
    check_cuda
    check_tensorrt_dla
    check_jetpack
    check_python_deps
    
    print_summary
}

main "$@"