#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: End-to-End Integration Test Runner for Jetson Orin
# =============================================================================
# This script runs the complete E2E integration test suite on Jetson Orin.
# It validates:
#   - 10,000 frames processed through full pipeline
#   - Frame-drop rate < 0.1%
#   - Output JSON schema conformance
#   - Zero memory leaks (valgrind --leak-check=full)
#
# Usage (on Jetson Orin):
#   ./scripts/run_e2e_integration.sh [--quick] [--dla] [--valgrind] [--output-dir DIR]
#
#   --quick         Run quick validation (1000 frames instead of 10000)
#   --dla           Enable DLA (Deep Learning Accelerator) testing
#   --valgrind      Run memory leak detection with valgrind
#   --output-dir    Output directory for results (default: ./e2e_results)
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
BUILD_DIR="${PROJECT_DIR}/build"
TESTS_DIR="${PROJECT_DIR}/tests"

QUICK=false
USE_DLA=false
RUN_VALGRIND=false
OUTPUT_DIR="${PROJECT_DIR}/e2e_results"
NUM_FRAMES=10000

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() { echo -e "${BLUE}[INFO]${NC} $*"; }
log_ok() { echo -e "${GREEN}[OK]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err() { echo -e "${RED}[ERR]${NC} $*"; }
log_stage() { echo -e "\n${BLUE}========== $* ==========${NC}\n"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Q250-V3-Opti End-to-End Integration Test Runner for Jetson Orin

OPTIONS:
    --quick             Run quick validation (1000 frames instead of 10000)
    --dla               Enable DLA (Deep Learning Accelerator) testing
    --valgrind          Run memory leak detection with valgrind
    --output-dir DIR    Output directory for results (default: ./e2e_results)
    -h, --help          Show this help

EXAMPLES:
    $0                              # Full 10k frame test
    $0 --quick                      # Quick 1k frame test
    $0 --dla                        # Test with DLA acceleration
    $0 --valgrind                   # Run with memory leak detection
    $0 --quick --dla --valgrind     # Quick test with DLA and valgrind

REQUIREMENTS:
    - Jetson Orin (sm_87) hardware
    - TensorRT engine built (run jetson_pipeline.sh --stage calibrate first)
    - CUDA kernels built (run build_cuda.sh Release first)
    - Valgrind installed (for --valgrind option): sudo apt install valgrind

EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --quick) QUICK=true; NUM_FRAMES=1000; shift ;;
            --dla) USE_DLA=true; shift ;;
            --valgrind) RUN_VALGRIND=true; shift ;;
            --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
            -h|--help) usage; exit 0 ;;
            *) log_err "Unknown option: $1"; usage; exit 1 ;;
        esac
    done
}

# -----------------------------------------------------------------------------
# Pre-flight checks
# -----------------------------------------------------------------------------
preflight_checks() {
    log_stage "Pre-flight Checks"

    # Check Jetson Orin
    GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null || echo "unknown")
    log_info "GPU: ${GPU_NAME}"
    if echo "${GPU_NAME}" | grep -qi "orin\|t234"; then
        log_ok "Jetson Orin detected"
        export Q250_JETSON_ORIN=1
    else
        log_err "Not running on Jetson Orin - tests require Jetson Orin hardware"
        exit 1
    fi

    # Check CUDA
    NVCC_VERSION=$(nvcc --version 2>/dev/null | grep "release" | awk '{print $5}' | head -1 || echo "unknown")
    log_info "CUDA: ${NVCC_VERSION}"

    # Check TensorRT
    if python3 -c "import tensorrt; print('TensorRT', tensorrt.__version__)" 2>/dev/null; then
        log_ok "TensorRT available"
    else
        log_err "TensorRT not installed"
        exit 1
    fi

    # Check pycuda
    if python3 -c "import pycuda.driver" 2>/dev/null; then
        log_ok "pycuda available"
    else
        log_err "pycuda not installed"
        exit 1
    fi

    # Check TensorRT engine
    ENGINE_DIR="${PROJECT_DIR}/tensorrt_models"
    ENGINE_COUNT=$(find "${ENGINE_DIR}" -name "*.engine" 2>/dev/null | wc -l)
    if [[ ${ENGINE_COUNT} -gt 0 ]]; then
        log_ok "Found ${ENGINE_COUNT} TensorRT engine(s)"
        for engine in "${ENGINE_DIR}"/*.engine; do
            [[ -f "${engine}" ]] && log_info "  Engine: $(basename "${engine}") ($(du -h "${engine}" | cut -f1))"
        done
    else
        log_err "No TensorRT engines found - run calibration first:"
        log_err "  ./scripts/jetson_pipeline.sh --stage calibrate"
        exit 1
    fi

    # Check CUDA library
    if [[ -f "${BUILD_DIR}/libtrajectory_kernels.so" ]]; then
        log_ok "CUDA library found"
    else
        log_warn "CUDA library not found - will use Python fallback"
    fi

    # Check valgrind if requested
    if [[ "${RUN_VALGRIND}" == true ]]; then
        if command -v valgrind &> /dev/null; then
            log_ok "Valgrind available: $(valgrind --version | head -1)"
        else
            log_err "Valgrind not installed - install with: sudo apt install valgrind"
            exit 1
        fi
    fi

    # Create output directory
    mkdir -p "${OUTPUT_DIR}"
    log_info "Output directory: ${OUTPUT_DIR}"
}

# -----------------------------------------------------------------------------
# Run Python E2E tests
# -----------------------------------------------------------------------------
run_python_tests() {
    log_stage "Running Python E2E Integration Tests"

    cd "${PROJECT_DIR}"

    # Install test dependencies
    pip install pytest pytest-asyncio numpy onnx 2>/dev/null || true

    # Build pytest command
    PYTEST_ARGS=(
        "-v"
        "--tb=short"
        "-m" "requires_jetson_orin"
        "--junitxml=${OUTPUT_DIR}/e2e_results.xml"
        "--html=${OUTPUT_DIR}/e2e_report.html"
        "--self-contained-html"
    )

    if [[ "${QUICK}" == true ]]; then
        PYTEST_ARGS+=("-k" "not (latency or throughput)")  # Skip benchmarks in quick mode
    fi

    if [[ "${USE_DLA}" == true ]]; then
        PYTEST_ARGS+=("-k" "dla")
    fi

    PYTEST_ARGS+=("tests/test_e2e_integration.py")

    log_info "Running: python3 -m pytest ${PYTEST_ARGS[*]}"

    # Set environment variables
    export Q250_JETSON_ORIN=1
    if [[ "${USE_DLA}" == true ]]; then
        export Q250_USE_DLA=1
    fi
    export Q250_NUM_FRAMES="${NUM_FRAMES}"

    # Run tests
    if python3 -m pytest "${PYTEST_ARGS[@]}" 2>&1 | tee "${OUTPUT_DIR}/e2e_test.log"; then
        log_ok "Python E2E tests PASSED"
        return 0
    else
        log_err "Python E2E tests FAILED"
        return 1
    fi
}

# -----------------------------------------------------------------------------
# Run Valgrind memory leak tests
# -----------------------------------------------------------------------------
run_valgrind_tests() {
    log_stage "Running Valgrind Memory Leak Tests"

    if [[ "${RUN_VALGRIND}" != true ]]; then
        log_info "Valgrind tests skipped (use --valgrind to enable)"
        return 0
    fi

    cd "${PROJECT_DIR}"

    # Check if CUDA library was built with ASAN/LSAN
    if [[ -f "${BUILD_DIR}/libtrajectory_kernels.so" ]]; then
        if nm -D "${BUILD_DIR}/libtrajectory_kernels.so" 2>/dev/null | grep -q "__asan_init\|__lsan_init"; then
            log_ok "CUDA library built with ASAN/LSAN"
        else
            log_warn "CUDA library NOT built with ASAN/LSAN"
            log_warn "For best results, rebuild with: cmake -DCMAKE_BUILD_TYPE=Debug -DCMAKE_CUDA_FLAGS='-fsanitize=address,leak'"
        fi
    fi

    # Run valgrind tests
    PYTEST_ARGS=(
        "-v"
        "--tb=short"
        "-m" "requires_valgrind"
        "--junitxml=${OUTPUT_DIR}/valgrind_results.xml"
        "tests/test_e2e_integration.py::TestMemoryLeaksValgrind"
    )

    log_info "Running: python3 -m pytest ${PYTEST_ARGS[*]}"

    if python3 -m pytest "${PYTEST_ARGS[@]}" 2>&1 | tee "${OUTPUT_DIR}/valgrind_test.log"; then
        log_ok "Valgrind memory leak tests PASSED"
        return 0
    else
        log_err "Valgrind memory leak tests FAILED"
        return 1
    fi
}

# -----------------------------------------------------------------------------
# Generate summary report
# -----------------------------------------------------------------------------
generate_summary() {
    log_stage "Generating Summary Report"

    SUMMARY_FILE="${OUTPUT_DIR}/e2e_summary.txt"

    cat > "${SUMMARY_FILE}" <<EOF
Q250-V3-Opti End-to-End Integration Test Summary
================================================

Date: $(date -u '+%Y-%m-%d %H:%M:%S UTC')
Host: $(hostname)
Jetson: $(cat /proc/device-tree/model 2>/dev/null | tr -d '\0' || echo 'Unknown')
JetPack: $(dpkg -l | grep nvidia-jetpack | awk '{print $3}' | head -1 || echo 'Unknown')
CUDA: $(nvcc --version | grep release | awk '{print $5}' | head -1 || echo 'Unknown')

Test Configuration:
  Frames: ${NUM_FRAMES}
  DLA: ${USE_DLA}
  Valgrind: ${RUN_VALGRIND}
  Quick Mode: ${QUICK}

Results:
EOF

    # Add test results
    if [[ -f "${OUTPUT_DIR}/e2e_results.xml" ]]; then
        echo "  Python E2E Tests: $(grep -o 'tests="[0-9]*"' "${OUTPUT_DIR}/e2e_results.xml" | head -1 | cut -d'"' -f2) tests run" >> "${SUMMARY_FILE}"
        echo "  Failures: $(grep -o 'failures="[0-9]*"' "${OUTPUT_DIR}/e2e_results.xml" | head -1 | cut -d'"' -f2)" >> "${SUMMARY_FILE}"
        echo "  Errors: $(grep -o 'errors="[0-9]*"' "${OUTPUT_DIR}/e2e_results.xml" | head -1 | cut -d'"' -f2)" >> "${SUMMARY_FILE}"
    fi

    if [[ -f "${OUTPUT_DIR}/valgrind_results.xml" ]]; then
        echo "  Valgrind Tests: $(grep -o 'tests="[0-9]*"' "${OUTPUT_DIR}/valgrind_results.xml" | head -1 | cut -d'"' -f2) tests run" >> "${SUMMARY_FILE}"
        echo "  Failures: $(grep -o 'failures="[0-9]*"' "${OUTPUT_DIR}/valgrind_results.xml" | head -1 | cut -d'"' -f2)" >> "${SUMMARY_FILE}"
        echo "  Errors: $(grep -o 'errors="[0-9]*"' "${OUTPUT_DIR}/valgrind_results.xml" | head -1 | cut -d'"' -f2)" >> "${SUMMARY_FILE}"
    fi

    log_info "Summary report: ${SUMMARY_FILE}"
    cat "${SUMMARY_FILE}"
}

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
main() {
    parse_args "$@"

    log_info "Q250-V3-Opti End-to-End Integration Test Runner"
    log_info "Project: ${PROJECT_DIR}"
    log_info "Frames: ${NUM_FRAMES}"
    log_info "DLA: ${USE_DLA}"
    log_info "Valgrind: ${RUN_VALGRIND}"

    local exit_code=0

    preflight_checks || exit_code=1

    if [[ ${exit_code} -eq 0 ]]; then
        run_python_tests || exit_code=1
    fi

    if [[ ${exit_code} -eq 0 && "${RUN_VALGRIND}" == true ]]; then
        run_valgrind_tests || exit_code=1
    fi

    generate_summary

    if [[ ${exit_code} -eq 0 ]]; then
        log_ok "All E2E integration tests PASSED!"
        log_info "Results saved to: ${OUTPUT_DIR}"
    else
        log_err "Some E2E integration tests FAILED!"
        log_info "Check logs in: ${OUTPUT_DIR}"
    fi

    exit ${exit_code}
}

main "$@"