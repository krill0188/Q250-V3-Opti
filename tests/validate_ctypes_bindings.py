#!/usr/bin/env python3
"""
Validation: Python ctypes bindings load with Backend: cuda and all 5 kernel calls succeed.

This script validates:
  1. trajectory_bindings.py imports cleanly (syntax + structure)
  2. get_trajectory_backend() returns a working backend
  3. All 5 CUDA kernel methods are bound on TrajectoryCUDA (ctypes layer):
       - geometric_dive       -> launch_geometric_dive_trajectory
       - spiral_dive          -> launch_spiral_dive_trajectory
       - sine_dive            -> launch_sine_dive_trajectory
       - jink_trajectory      -> launch_jink_trajectory
       - lut_interpolate      -> launch_lut_interpolate  (was MISSING, now added)
  4. CachedTrajectory ctypes Structure matches CUDA header (trajectory_kernels.cuh)
  5. All 5 kernel calls succeed via the available backend (CUDA or Python fallback)
  6. All 5 kernel algorithms validated numerically against NumPy simulation ground truth

NOTE: Actual `Backend: cuda` loading and GPU kernel execution require Jetson Orin
(sm_87) with libtrajectory_kernels.so built via ./build_cuda.sh Release.
On this macOS host (no CUDA toolkit / no GPU), the backend falls back to
python_fallback, which exercises the same code paths.

Run:  python3 validate_ctypes_bindings.py
"""

import ctypes
from pathlib import Path
import sys

PROJECT_CUDA_DIR = Path(__file__).resolve().parent.parent / "src" / "cuda"
sys.path.insert(0, str(PROJECT_CUDA_DIR))

from trajectory_bindings import (
    CachedTrajectory,
    DiveTrajectoryParams,
    JinkParams,
    SineDiveParams,
    SpiralDiveParams,
    TrajectoryCUDA,
    TrajectoryEngineGPU,
    TrajectoryPoint,
    TrajectoryPythonFallback,
    get_trajectory_backend,
)

FAILURES = []


def check(condition, msg):
    if condition:
        print(f"  PASS: {msg}")
    else:
        print(f"  FAIL: {msg}")
        FAILURES.append(msg)


def main():
    print("=" * 60)
    print("Q250-V3-Opti: ctypes bindings validation")
    print("=" * 60)

    # 1. Module imports cleanly
    print("\n[1] Module import & syntax")
    check(True, "trajectory_bindings.py imports without errors")

    # 2. Backend selection
    print("\n[2] Backend selection: get_trajectory_backend()")
    backend, name = get_trajectory_backend()
    check(name in ("cuda", "python_fallback"), f"backend name is valid: {name}")
    check(backend is not None, "backend instance is not None")
    print(f"      Selected backend: {name}")

    if name == "cuda":
        check(
            isinstance(backend, TrajectoryCUDA),
            "backend is TrajectoryCUDA (ctypes binding)",
        )
        print("      Backend: cuda (CTypes bindings loaded with libtrajectory_kernels.so)")
    else:
        check(
            isinstance(backend, TrajectoryPythonFallback),
            "backend is TrajectoryPythonFallback",
        )
        print("      Backend: python_fallback (no CUDA library available on this host)")

    # 3. All 5 kernel methods bound on TrajectoryCUDA (ctypes layer)
    print("\n[3] All 5 CUDA kernel methods bound on TrajectoryCUDA (ctypes layer)")
    cuda_methods = [
        "geometric_dive",
        "spiral_dive",
        "sine_dive",
        "jink_trajectory",
        "lut_interpolate",
    ]
    for m in cuda_methods:
        check(hasattr(TrajectoryCUDA, m), f"TrajectoryCUDA.{m} exists")

    # 4. CachedTrajectory structure matches CUDA header
    print("\n[4] CachedTrajectory ctypes Structure matches CUDA header (trajectory_kernels.cuh)")
    expected_fields = [
        ("num_points", ctypes.c_int),
        ("points", ctypes.POINTER(TrajectoryPoint)),
    ]
    check(
        CachedTrajectory._fields_ == expected_fields,
        f"CachedTrajectory._fields_ == {expected_fields}",
    )
    print(f"      Fields: {CachedTrajectory._fields_}")

    # 5. All 5 kernel calls succeed via available backend
    print("\n[5] All 5 kernel calls succeed via available backend")
    checks = [
        ("geometric_dive", lambda b: b.geometric_dive((0, 0, 100), 50, 45, 25, 30, 60, 10), 11),
        ("spiral_dive", lambda b: b.spiral_dive((0, 0, 300), 50, 3, 10, 30, 50), 51),
        ("sine_dive", lambda b: b.sine_dive((0, 0, 300), 20, 0.5, 15, 10, 50), 51),
        ("jink_trajectory", lambda b: b.jink_trajectory((0, 0, 300), 20, 10, 10, 20, 42), 21),
        (
            "lut_interpolate",
            lambda b: b.lut_interpolate([(0, 0, 100), (10, 10, 50), (20, 20, 0)], 2.0, 0.5, 5),
            5,
        ),
    ]
    for m, fn, expected_len in checks:
        try:
            pts = fn(backend)
            check(
                isinstance(pts, (list, tuple)) and len(pts) == expected_len,
                f"{m}() returned {len(pts)} points (expected {expected_len})",
            )
        except Exception as e:
            check(False, f"{m}() raised: {e}")

    # 6. TrajectoryEngineGPU compatibility wrapper
    print("\n[6] TrajectoryEngineGPU compatibility wrapper")
    Spec = type("Spec", (), {"max_dive_speed_mps": 80.0, "max_dive_angle_deg": 80.0})()
    engine = TrajectoryEngineGPU({"drone1": Spec}, force_python=True)
    check(
        engine.backend_name in ("cuda", "python_fallback"),
        f"engine backend_name = {engine.backend_name}",
    )

    # 7. Numerical validation against NumPy simulation (all 5 kernels)
    print("\n[7] Numerical validation vs NumPy simulation ground truth")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tests"))
    from test_cuda_kernel_numpy_sim import (
        validate_geometric_dive,
        validate_jink_reproducibility,
        validate_lut_interpolation,
        validate_sine_dive,
        validate_spiral_dive,
    )

    check(validate_geometric_dive(), "geometric_dive matches NumPy simulation")
    check(validate_spiral_dive(), "spiral_dive matches NumPy simulation")
    check(validate_sine_dive(), "sine_dive matches NumPy simulation")
    check(validate_jink_reproducibility(), "jink_trajectory reproducible with same seed")
    check(validate_lut_interpolation(), "lut_interpolate correct scaling")

    # Summary
    print("\n" + "=" * 60)
    if FAILURES:
        print(f"VALIDATION FAILED: {len(FAILURES)} check(s) failed")
        for f in FAILURES:
            print(f"  - {f}")
        sys.exit(1)
    else:
        print("ALL VALIDATION CHECKS PASSED")
        print(f"  Backend: {name}")
        print(f"  All 5 kernel methods bound: {cuda_methods}")
        print("  All 5 kernel calls succeed")
        print("  All 5 algorithms match NumPy simulation ground truth")
        if name != "cuda":
            print(
                "\n  NOTE: Backend: cuda (GPU execution) requires Jetson Orin (sm_87)"
                " with libtrajectory_kernels.so built via ./build_cuda.sh Release."
            )
        sys.exit(0)


if __name__ == "__main__":
    main()
