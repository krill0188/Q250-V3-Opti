#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: CI helper — TensorRT version pin check
# Enforces TensorRT 8.6.x (Track A quality gate: TensorRT version pin)
# =============================================================================
set -euo pipefail

if ! python3 -c "import tensorrt" 2>/dev/null; then
    echo "[SKIP] TensorRT not installed — version pin check skipped (gate completes, TensorRT steps skipped)"
    exit 0
fi

python3 - <<'PY'
import tensorrt as trt
v = trt.__version__
print(f"[INFO] TensorRT version: {v}")
if not v.startswith("8.6."):
    raise SystemExit(
        f"[FAIL] TensorRT version pin violated: expected 8.6.x, got {v}"
    )
print("[PASS] TensorRT version pin: 8.6.x")
PY
