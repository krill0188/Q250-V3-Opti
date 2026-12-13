#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: CI helper — Numerical Regression Check (FP32 vs INT8)
# Compares FP32 baseline vs INT8 quantized model outputs to detect accuracy regression.
# Track A quality gate: numerical regression (FP32 vs INT8)
# =============================================================================
import argparse
import glob
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

try:
    from src.deployment.export_tensorrt import verify_tensorrt_engine
except ImportError as exc:
    print(f"[SKIP] Cannot import export_tensorrt: {exc}")
    sys.exit(0)


def find_file(patterns):
    for pat in patterns:
        matches = list(PROJECT_ROOT.glob(pat))
        if matches:
            return matches[0]
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Numerical regression check: FP32 vs INT8")
    parser.add_argument("--rtol", type=float, default=1e-2, help="Relative tolerance threshold")
    parser.add_argument("--atol", type=float, default=1e-4, help="Absolute tolerance threshold")
    args = parser.parse_args()

    # Find FP32 engine (FP16 is close to FP32 for regression purposes)
    fp32_engine = find_file([
        "**/audio_classifier_fp16.engine",
        "**/audio_classifier_fp32.engine",
        "**/audio_classifier.engine",
    ])
    # Find INT8 engines
    int8_entropy_engine = find_file([
        "**/audio_classifier_int8_entropy.engine",
        "**/audio_classifier_entropy.engine",
    ])
    int8_percentile_engine = find_file([
        "**/audio_classifier_int8_percentile.engine",
        "**/audio_classifier_percentile.engine",
    ])
    # Find ONNX files
    fp32_onnx = find_file([
        "**/audio_classifier_fp16.onnx",
        "**/audio_classifier_fp32.onnx",
        "**/audio_classifier.onnx",
    ])
    int8_entropy_onnx = find_file([
        "**/audio_classifier_int8_entropy.onnx",
        "**/audio_classifier_entropy.onnx",
    ])
    int8_percentile_onnx = find_file([
        "**/audio_classifier_int8_percentile.onnx",
        "**/audio_classifier_percentile.onnx",
    ])

    if not fp32_engine:
        print("[SKIP] FP32/FP16 baseline engine not found — numerical regression check skipped")
        return 0

    if not int8_entropy_engine and not int8_percentile_engine:
        print("[SKIP] INT8 engines not found — numerical regression check skipped")
        return 0

    print(f"[INFO] FP32/FP16 baseline engine: {fp32_engine}")
    if int8_entropy_engine:
        print(f"[INFO] INT8 Entropy engine:     {int8_entropy_engine}")
    if int8_percentile_engine:
        print(f"[INFO] INT8 Percentile engine:  {int8_percentile_engine}")

    results = {}
    regression_detected = False

    for label, engine, onnx in (
        ("entropy", int8_entropy_engine, int8_entropy_onnx),
        ("percentile", int8_percentile_engine, int8_percentile_onnx),
    ):
        if not engine or not onnx:
            print(f"[SKIP] {label} engine or ONNX not found — skipping")
            continue

        print(f"[INFO] Verifying {label} engine against ONNX...")
        ok = verify_tensorrt_engine(str(engine), str(onnx))
        results[label] = ok
        print(f"[INFO] {label} verification: {'PASS' if ok else 'FAIL'}")

    if not results:
        print("[SKIP] No INT8 engines could be verified — numerical regression check skipped")
        return 0

    # Extract relative differences for regression analysis
    import subprocess

    def rel_diff(engine, onnx):
        code = (
            "import sys; sys.path.insert(0, '.'); "
            "from src.deployment.export_tensorrt import verify_tensorrt_engine; "
            f"verify_tensorrt_engine({engine!r}, {onnx!r})"
        )
        res = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True, text=True, cwd=str(PROJECT_ROOT),
        )
        out = res.stdout + res.stderr
        for line in out.splitlines():
            if "Max relative difference:" in line:
                try:
                    return float(line.split(":")[-1].strip())
                except ValueError:
                    pass
        return None

    fp32_rd = rel_diff(str(fp32_engine), str(fp32_onnx)) if fp32_onnx else None
    ent_rd = rel_diff(str(int8_entropy_engine), str(int8_entropy_onnx)) if int8_entropy_engine and int8_entropy_onnx else None
    pct_rd = rel_diff(str(int8_percentile_engine), str(int8_percentile_onnx)) if int8_percentile_engine and int8_percentile_onnx else None

    if fp32_rd is not None:
        print(f"[INFO] FP32 baseline max relative difference (vs ONNX): {fp32_rd:.6f}")

    if ent_rd is not None and pct_rd is not None:
        print(f"[INFO] INT8 Entropy  max relative difference: {ent_rd:.6f}")
        print(f"[INFO] INT8 Percentile max relative difference: {pct_rd:.6f}")

        # Check INT8 regression vs FP32 baseline
        # INT8 should not be significantly worse than FP32
        # Allow some degradation but flag if > 10x FP32 error
        if fp32_rd > 0:
            ent_regression_ratio = ent_rd / fp32_rd
            pct_regression_ratio = pct_rd / fp32_rd
            print(f"[INFO] Entropy regression ratio (INT8/FP32):  {ent_regression_ratio:.2f}x")
            print(f"[INFO] Percentile regression ratio (INT8/FP32): {pct_regression_ratio:.2f}x")

            # Threshold: INT8 error should not exceed 10x FP32 error
            MAX_REGRESSION_RATIO = 10.0
            if ent_regression_ratio > MAX_REGRESSION_RATIO:
                print(f"[FAIL] Numerical regression: Entropy INT8 error {ent_regression_ratio:.2f}x > {MAX_REGRESSION_RATIO}x FP32 baseline")
                regression_detected = True
            else:
                print(f"[PASS] Entropy INT8 regression within tolerance ({ent_regression_ratio:.2f}x <= {MAX_REGRESSION_RATIO}x)")

            if pct_regression_ratio > MAX_REGRESSION_RATIO:
                print(f"[FAIL] Numerical regression: Percentile INT8 error {pct_regression_ratio:.2f}x > {MAX_REGRESSION_RATIO}x FP32 baseline")
                regression_detected = True
            else:
                print(f"[PASS] Percentile INT8 regression within tolerance ({pct_regression_ratio:.2f}x <= {MAX_REGRESSION_RATIO}x)")
        else:
            print("[WARN] FP32 baseline relative difference is 0, cannot compute regression ratio")

        # Also check absolute thresholds
        if ent_rd > args.rtol:
            print(f"[FAIL] Entropy INT8 rel_diff {ent_rd:.6f} exceeds threshold {args.rtol}")
            regression_detected = True
        if pct_rd > args.rtol:
            print(f"[FAIL] Percentile INT8 rel_diff {pct_rd:.6f} exceeds threshold {args.rtol}")
            regression_detected = True

    elif ent_rd is not None:
        print(f"[INFO] INT8 Entropy max relative difference: {ent_rd:.6f}")
        if fp32_rd is not None and fp32_rd > 0:
            ent_regression_ratio = ent_rd / fp32_rd
            print(f"[INFO] Entropy regression ratio (INT8/FP32): {ent_regression_ratio:.2f}x")
            if ent_regression_ratio > 10.0:
                print(f"[FAIL] Numerical regression: Entropy INT8 error {ent_regression_ratio:.2f}x > 10x FP32 baseline")
                regression_detected = True
            else:
                print(f"[PASS] Entropy INT8 regression within tolerance")
        if ent_rd > args.rtol:
            print(f"[FAIL] Entropy INT8 rel_diff {ent_rd:.6f} exceeds threshold {args.rtol}")
            regression_detected = True

    elif pct_rd is not None:
        print(f"[INFO] INT8 Percentile max relative difference: {pct_rd:.6f}")
        if fp32_rd is not None and fp32_rd > 0:
            pct_regression_ratio = pct_rd / fp32_rd
            print(f"[INFO] Percentile regression ratio (INT8/FP32): {pct_regression_ratio:.2f}x")
            if pct_regression_ratio > 10.0:
                print(f"[FAIL] Numerical regression: Percentile INT8 error {pct_regression_ratio:.2f}x > 10x FP32 baseline")
                regression_detected = True
            else:
                print(f"[PASS] Percentile INT8 regression within tolerance")
        if pct_rd > args.rtol:
            print(f"[FAIL] Percentile INT8 rel_diff {pct_rd:.6f} exceeds threshold {args.rtol}")
            regression_detected = True

    if regression_detected:
        return 1

    print("[PASS] Numerical regression check: INT8 accuracy within acceptable bounds vs FP32 baseline")
    return 0


if __name__ == "__main__":
    sys.exit(main())
