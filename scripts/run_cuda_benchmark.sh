#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: CUDA Kernel Performance Benchmark Runner
# Runs on target hardware (Jetson Orin sm_87 or AWS g5.xlarge sm_86)
# =============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
BUILD_DIR="${PROJECT_DIR}/build"

echo "================================================================================
Q250-V3-Opti CUDA Kernel Performance Benchmark
================================================================================
Project: ${PROJECT_DIR}
Build:   ${BUILD_DIR}
"

# Detect CUDA architecture
detect_cuda_arch() {
    if command -v nvidia-smi &> /dev/null; then
        GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)
        echo "Detected GPU: ${GPU_NAME}"
        
        case "${GPU_NAME}" in
            *Orin*|*T234*|*AGX*Orin*) echo "87" ;;      # Jetson Orin
            *A10G*|*A10*|*RTX*30*|*A100*|*A30*) echo "86" ;;       # Ampere (g5.xlarge A10G = sm_86)
            *RTX*40*|*H100*) echo "89;90" ;;            # Hopper/Ada
            *T4*|*RTX*20*) echo "75" ;;                  # Turing
            *V100*) echo "70" ;;                         # Volta
            *P100*) echo "60" ;;                         # Pascal
            *) echo "87;86;80;75;70;60" ;;               # Default: broad support
        esac
    else
        echo "87;86;80;75;70;60"
    fi
}

CUDA_ARCH=$(detect_cuda_arch)
echo "Target CUDA architectures: ${CUDA_ARCH}"
echo ""

# Build
echo "Building with CMake..."
mkdir -p "${BUILD_DIR}"
cd "${BUILD_DIR}"

cmake .. \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_CUDA_ARCHITECTURES="${CUDA_ARCH}" \
    -DBUILD_TESTING=OFF \
    -DCMAKE_EXPORT_COMPILE_COMMANDS=ON

echo "Compiling..."
cmake --build . -j$(nproc) --target trajectory_kernels benchmark_kernels

# Check if benchmark executable exists
BENCHMARK_EXE="${BUILD_DIR}/benchmark_kernels"
if [[ ! -f "${BENCHMARK_EXE}" ]]; then
    echo "ERROR: Benchmark executable not found at ${BENCHMARK_EXE}"
    exit 1
fi

echo ""
echo "================================================================================
Running benchmark (this will take ~30-60 seconds)...
================================================================================
"

# Run benchmark
cd "${BUILD_DIR}"
./benchmark_kernels

# Check results
EXIT_CODE=$?
echo ""
if [[ ${EXIT_CODE} -eq 0 ]]; then
    echo "================================================================================
BENCHMARK PASSED - All kernels meet <0.1ms p99, E2E <2ms p99
================================================================================
"
else
    echo "================================================================================
BENCHMARK FAILED - Some kernels exceed latency thresholds
================================================================================
"
fi

# Copy CSV to project root for easy access
if [[ -f "${BUILD_DIR}/benchmark_results.csv" ]]; then
    cp "${BUILD_DIR}/benchmark_results.csv" "${PROJECT_DIR}/benchmark_results.csv"
    echo "Results copied to: ${PROJECT_DIR}/benchmark_results.csv"
    echo ""
    echo "CSV contents:"
    cat "${PROJECT_DIR}/benchmark_results.csv"
fi

exit ${EXIT_CODE}
