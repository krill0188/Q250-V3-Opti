#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti CUDA Kernels Build Script
# Jetson Orin (sm_87) 및 데스크톱 GPU 지원
# =============================================================================

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/build"
SRC_DIR="${SCRIPT_DIR}/src/cuda"

echo "============================================================"
echo "Q250-V3-Opti Trajectory CUDA Kernels Build"
echo "============================================================"

# 빌드 타입 / 크로스 컴파일 설정
CROSS_COMPILE=0
BUILD_TYPE="Release"
for arg in "$@"; do
    case "$arg" in
        --cross) CROSS_COMPILE=1 ;;
        Release|Debug|RelWithDebInfo|MinSizeRel) BUILD_TYPE="$arg" ;;
    esac
done
# 환경 변수 오버라이드
if [[ "${Q250_CROSS_COMPILE:-0}" == "1" ]]; then CROSS_COMPILE=1; fi
echo "Build type: ${BUILD_TYPE}"
if [[ $CROSS_COMPILE -eq 1 ]]; then
    echo "Cross-compile: ON  (ARM64 aarch64, Jetson Orin sm_87 via cmake/toolchain_jetson_orin.cmake)"
else
    echo "Cross-compile: OFF (native build)"
fi

# CUDA 아키텍처 자동 감지
detect_cuda_arch() {
    if command -v nvidia-smi &> /dev/null; then
        # GPU 이름에서 아키텍처 추정
        GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader | head -1)
        echo "Detected GPU: ${GPU_NAME}"
        
        case "${GPU_NAME}" in
            *Orin*|*T234*|*AGX*Orin*) echo "87" ;;      # Jetson Orin
            *A10G*|*A10*|*RTX*30*|*A100*|*A30*) echo "86" ;;       # Ampere (g5.xlarge A10G = sm_86)
            *RTX*40*|*H100*) echo "89;90" ;;            # Hopper/Ada
            *T4*|*RTX*20*) echo "75" ;;                  # Turing
            *V100*) echo "70" ;;                         # Volta
            *P100*) echo "60" ;;                         # Pascal
            *) echo "87;86;80;75;70;60" ;;               # 기본값: 광범위 지원
        esac
    else
        echo "87;86;80;75;70;60"
    fi
}

CUDA_ARCH=$(detect_cuda_arch)
echo "Target CUDA architectures: ${CUDA_ARCH}"

# 빌드 디렉토리 생성
mkdir -p "${BUILD_DIR}"
cd "${BUILD_DIR}"

# CMake 구성
echo "Configuring with CMake..."
CMAKE_ARGS=(
    -DCMAKE_BUILD_TYPE="${BUILD_TYPE}"
    -DCMAKE_CUDA_ARCHITECTURES="${CUDA_ARCH}"
    -DBUILD_TESTING=ON
    -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
)

if [[ $CROSS_COMPILE -eq 1 ]]; then
    CMAKE_ARGS+=(
        -DCMAKE_TOOLCHAIN_FILE="${SCRIPT_DIR}/cmake/toolchain_jetson_orin.cmake"
    )
    # 크로스 컴파일 시 타겟 아키텍처는 고정 sm_87
    CUDA_ARCH="87"
    echo "Cross-compile toolchain: cmake/toolchain_jetson_orin.cmake"
fi

cmake .. \
    "${CMAKE_ARGS[@]}"

# 빌드
echo "Building..."
cmake --build . -j$(nproc)

# Python 바인딩 복사
echo "Installing Python bindings..."
cmake --build . --target install_python_bindings -j$(nproc)

# 빌드 결과 확인
LIB_PATH="${BUILD_DIR}/libtrajectory_kernels.so"
BINDINGS_PATH="${BUILD_DIR}/trajectory_bindings.py"
if [[ -f "${LIB_PATH}" ]]; then
    echo ""
    echo "============================================================="
    echo "Build SUCCESS!"
    echo "Library: ${LIB_PATH}"
    echo "Size: $(du -h ${LIB_PATH} | cut -f1)"
    echo ""
    echo "Python bindings: ${BINDINGS_PATH}"
    echo ""
    echo "Test run:"
    echo "  cd ${BUILD_DIR}"
    echo "  python3 ../src/cuda/trajectory_bindings.py"
    echo "============================================================="
else
    echo "ERROR: Library not found at ${LIB_PATH}"
    exit 1
fi