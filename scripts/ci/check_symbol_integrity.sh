#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: CI helper — symbol integrity check
# Verifies libtrajectory_kernels.so exports all expected CUDA kernel symbols
# (Track A quality gate: symbol integrity)
# =============================================================================
set -euo pipefail

LIB_PATH="${1:-build/libtrajectory_kernels.so}"

if [[ ! -f "${LIB_PATH}" ]]; then
    echo "[SKIP] ${LIB_PATH} not found — symbol integrity check skipped"
    exit 0
fi

echo "[INFO] Checking exported symbols in ${LIB_PATH}"

# Expected exported symbols (extern "C" kernel launch functions from trajectory_kernels.cuh)
EXPECTED_SYMBOLS=(
    launch_geometric_dive_trajectory
    launch_spiral_dive_trajectory
    launch_sine_dive_trajectory
    launch_jink_trajectory
    launch_lut_interpolate
)

MISSING=0
for sym in "${EXPECTED_SYMBOLS[@]}"; do
    if nm -D "${LIB_PATH}" 2>/dev/null | grep -q " T ${sym}"; then
        echo "[OK]   exported symbol: ${sym}"
    else
        echo "[FAIL] missing exported symbol: ${sym}"
        MISSING=1
    fi
done

if [[ ${MISSING} -ne 0 ]]; then
    echo "[FAIL] Symbol integrity check failed — one or more expected symbols are missing"
    exit 1
fi

echo "[PASS] Symbol integrity: all ${#EXPECTED_SYMBOLS[@]} expected symbols present"
