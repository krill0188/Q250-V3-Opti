#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Validate TensorRT Engine Version Metadata
# Compares engine version metadata against pinned versions (TensorRT 8.6.x, cuDNN 8.x, etc.)
# =============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
VALIDATE_SCRIPT="${SCRIPT_DIR}/validate_engine_versions.py"

# Default tensorrt models directory
TENSORRT_DIR="${PROJECT_ROOT}/tensorrt_models"

# Parse arguments
VERBOSE=false
STRICT=false
OUTPUT_JSON=""

while [[ $# -gt 0 ]]; do
    case $1 in
        --tensorrt-dir)
            TENSORRT_DIR="$2"
            shift 2
            ;;
        --output-json)
            OUTPUT_JSON="$2"
            shift 2
            ;;
        --verbose|-v)
            VERBOSE=true
            shift
            ;;
        --strict)
            STRICT=true
            shift
            ;;
        --help|-h)
            echo "Usage: $0 [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --tensorrt-dir DIR    Directory containing .engine files (default: tensorrt_models)"
            echo "  --output-json FILE    Write validation results as JSON"
            echo "  --verbose, -v         Verbose output"
            echo "  --strict              Exit with non-zero on any mismatch"
            echo "  --help, -h            Show this help"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            exit 1
            ;;
    esac
done

# Build Python script arguments
PY_ARGS=("--tensorrt-dir" "${TENSORRT_DIR}")

if [[ -n "${OUTPUT_JSON}" ]]; then
    PY_ARGS+=("--output-json" "${OUTPUT_JSON}")
fi

if [[ "${VERBOSE}" == "true" ]]; then
    PY_ARGS+=("--verbose")
fi

if [[ "${STRICT}" == "true" ]]; then
    PY_ARGS+=("--strict")
fi

# Run validation
echo "=== Q250-V3-Opti TensorRT Engine Version Validation ==="
echo "TensorRT directory: ${TENSORRT_DIR}"
echo "Pinned versions: TensorRT 8.6.x, cuDNN 8.x, CUDA 12.x, sm_87, aarch64"
echo ""

python3 "${VALIDATE_SCRIPT}" "${PY_ARGS[@]}"
EXIT_CODE=$?

if [[ ${EXIT_CODE} -eq 0 ]]; then
    echo ""
    echo "[PASS] All engine version checks passed"
else
    echo ""
    echo "[FAIL] Engine version validation failed"
fi

exit ${EXIT_CODE}
