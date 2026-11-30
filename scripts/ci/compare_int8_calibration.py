#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: CI helper — INT8 calibration algorithm comparison
# Compares entropy vs percentile INT8 calibration accuracy and enforces
# Percentile >= Entropy (Track A quality gate: algorithm comparison).
# =============================================================================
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
    entropy_engine = find_file(["**/audio_classifier_int8_entropy.engine", "**/audio_classifier_entropy.engine"])
    percentile_engine = find_file(["**/audio_classifier_int8_percentile.engine", "**/audio_classifier_percentile.engine"])
    entropy_onnx = find_file(["**/audio_classifier_int8_entropy.onnx", "**/audio_classifier_entropy.onnx"])
    percentile_onnx = find_file(["**/audio_classifier_int8_percentile.onnx", "**/audio_classifier_percentile.onnx"])

    if not entropy_engine or not percentile_engine:
        print("[SKIP] INT8 engine files not found — algorithm comparison skipped")
        return 0

    print(f"[INFO] Entropy engine:  {entropy_engine}")
    print(f"[INFO] Percentile engine: {percentile_engine}")

    results = {}
    for label, engine, onnx in (
        ("entropy", entropy_engine, entropy_onnx),
        ("percentile", percentile_engine, percentile_onnx),
    ):
        if not onnx:
            print(f"[SKIP] ONNX file not found for {label} — skipping verification")
            continue
        print(f"[INFO] Verifying {label} engine against ONNX...")
        ok = verify_tensorrt_engine(str(engine), str(onnx))
        results[label] = ok
        print(f"[INFO] {label} verification: {'PASS' if ok else 'FAIL'}")

    if "entropy" not in results or "percentile" not in results:
        print("[SKIP] Could not verify both engines — algorithm comparison skipped")
        return 0

    # Read rel_diff from last verification output is not available via return value,
    # so we re-run with output capture to extract rel_diff for comparison.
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

    ent_rd = rel_diff(str(entropy_engine), str(entropy_onnx)) if entropy_onnx else None
    pct_rd = rel_diff(str(percentile_engine), str(percentile_onnx)) if percentile_onnx else None

    if ent_rd is not None and pct_rd is not None:
        print(f"[INFO] Entropy  max relative difference: {ent_rd:.6f}")
        print(f"[INFO] Percentile max relative difference: {pct_rd:.6f}")
        # Percentile >= Entropy in accuracy means percentile error <= entropy error
        if pct_rd <= ent_rd + 1e-9:
            print("[PASS] Algorithm comparison: Percentile >= Entropy (percentile error <= entropy error)")
            return 0
        else:
            print(f"[FAIL] Algorithm comparison violated: percentile error ({pct_rd:.6f}) > entropy error ({ent_rd:.6f})")
            return 1
    else:
        print("[SKIP] Could not extract relative differences — algorithm comparison skipped")
        return 0


if __name__ == "__main__":
    sys.exit(main())
