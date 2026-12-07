"""
CUDA trajectory kernel regression tests for Q250-V3-Opti.

These tests:
1. Validate CUDA kernel correctness (vs NumPy simulation ground truth)
2. Benchmark CUDA kernel latency and compare against stored baselines
3. Detect performance regressions (fail if >20% slower than baseline)
4. Run on CPU-only hosts via Python fallback (skipped regression checks)
5. Run on GPU hosts (Jetson Orin / AWS g5.xlarge) with real CUDA execution

Markers:
- requires_cuda: skips on hosts without CUDA backend
- target_validation: designed for Jetson Orin target execution
"""

import math
from pathlib import Path
import sys

import numpy as np
import pytest

# Add src/cuda to path for trajectory_bindings import
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "cuda"))

from trajectory_bindings import (  # noqa: E402
    TrajectoryPythonFallback,
    get_trajectory_backend,
)

# Import NumPy simulation ground truth
sys.path.insert(0, str(PROJECT_ROOT / "tests"))
from test_cuda_kernel_numpy_sim import (  # noqa: E402
    validate_geometric_dive,
    validate_jink_reproducibility,
    validate_lut_interpolation,
    validate_sine_dive,
    validate_spiral_dive,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _point_to_tuple(p):
    """Normalize a trajectory point to (x, y, z, vx, vy, vz, timestamp)."""
    if hasattr(p, "x"):
        return (p.x, p.y, p.z, p.vx, p.vy, p.vz, p.timestamp)
    return (p[0], p[1], p[2], 0.0, 0.0, 0.0, 0.0)


def _get_backend():
    """Get backend, falling back to Python if CUDA unavailable."""
    try:
        backend, name = get_trajectory_backend(force_python=False)
        return backend, name
    except Exception:
        backend, name = get_trajectory_backend(force_python=True)
        return backend, name


# ---------------------------------------------------------------------------
# Correctness tests (run on CPU + GPU)
# ---------------------------------------------------------------------------


class TestCUDACorrectnessRegression:
    """CUDA kernel correctness regression tests."""

    def test_geometric_dive_matches_numpy_simulation(self):
        """Geometric dive matches NumPy simulation ground truth."""
        assert validate_geometric_dive(), "geometric_dive diverged from NumPy simulation"

    def test_spiral_dive_matches_numpy_simulation(self):
        """Spiral dive matches NumPy simulation ground truth."""
        assert validate_spiral_dive(), "spiral_dive diverged from NumPy simulation"

    def test_sine_dive_matches_numpy_simulation(self):
        """Sine dive matches NumPy simulation ground truth."""
        assert validate_sine_dive(), "sine_dive diverged from NumPy simulation"

    def test_jink_reproducibility(self):
        """Jink trajectory is reproducible with same seed."""
        assert validate_jink_reproducibility(), "jink_trajectory not reproducible"

    def test_lut_interpolation_correct(self):
        """LUT interpolation produces correct scaling."""
        assert validate_lut_interpolation(), "lut_interpolate incorrect scaling"

    def test_backend_selection_stable(self):
        """Backend selection is stable across repeated calls."""
        b1, n1 = _get_backend()
        b2, n2 = _get_backend()
        assert n1 == n2, f"Backend changed between calls: {n1} vs {n2}"
        assert n1 in ("cuda", "python_fallback")
        assert b1 is not None

    def test_all_five_kernels_bound(self):
        """All 5 CUDA kernel methods are bound on TrajectoryCUDA class."""
        from trajectory_bindings import TrajectoryCUDA

        methods = [
            "geometric_dive",
            "spiral_dive",
            "sine_dive",
            "jink_trajectory",
            "lut_interpolate",
        ]
        for m in methods:
            assert hasattr(TrajectoryCUDA, m), f"TrajectoryCUDA.{m} not bound"


# ---------------------------------------------------------------------------
# Performance regression tests
# ---------------------------------------------------------------------------


class TestCUDAPerformanceRegression:
    """CUDA kernel performance regression tests with baseline comparison."""

    @pytest.mark.requires_cuda
    def test_geometric_dive_latency_regression(
        self, benchmark_cuda_kernel, assert_no_regression, cuda_backend_available
    ):
        """Geometric dive latency must not regress vs baseline."""
        if not cuda_backend_available:
            pytest.skip("CUDA backend not available")

        backend, _ = _get_backend()
        stats = benchmark_cuda_kernel(
            backend.geometric_dive,
            (0.0, 0.0, 500.0),
            100.0,
            45.0,
            30.0,
            iterations=1000,
            warmup=10,
        )
        print(
            f"\n  Geometric dive CUDA: mean={stats['mean_ms']:.4f}ms, p99={stats['p99_ms']:.4f}ms"
        )
        assert_no_regression("geometric_dive_cuda_ms", stats["mean_ms"])

    @pytest.mark.requires_cuda
    def test_spiral_dive_latency_regression(
        self, benchmark_cuda_kernel, assert_no_regression, cuda_backend_available
    ):
        """Spiral dive latency must not regress vs baseline."""
        if not cuda_backend_available:
            pytest.skip("CUDA backend not available")

        backend, _ = _get_backend()
        stats = benchmark_cuda_kernel(
            backend.spiral_dive,
            (0.0, 0.0, 300.0),
            50.0,
            3.0,
            10.0,
            10.0,
            iterations=500,
            warmup=5,
        )
        print(f"\n  Spiral dive CUDA: mean={stats['mean_ms']:.4f}ms")
        assert_no_regression("spiral_dive_cuda_ms", stats["mean_ms"])

    @pytest.mark.requires_cuda
    def test_sine_dive_latency_regression(
        self, benchmark_cuda_kernel, assert_no_regression, cuda_backend_available
    ):
        """Sine dive latency must not regress vs baseline."""
        if not cuda_backend_available:
            pytest.skip("CUDA backend not available")

        backend, _ = _get_backend()
        stats = benchmark_cuda_kernel(
            backend.sine_dive,
            (0.0, 0.0, 300.0),
            20.0,
            0.5,
            15.0,
            10.0,
            iterations=500,
            warmup=5,
        )
        print(f"\n  Sine dive CUDA: mean={stats['mean_ms']:.4f}ms")
        assert_no_regression("sine_dive_cuda_ms", stats["mean_ms"])

    @pytest.mark.requires_cuda
    def test_jink_latency_regression(
        self, benchmark_cuda_kernel, assert_no_regression, cuda_backend_available
    ):
        """Jink trajectory latency must not regress vs baseline."""
        if not cuda_backend_available:
            pytest.skip("CUDA backend not available")

        backend, _ = _get_backend()
        stats = benchmark_cuda_kernel(
            backend.jink_trajectory,
            (0.0, 0.0, 300.0),
            seed=42,
            iterations=500,
            warmup=5,
        )
        print(f"\n  Jink CUDA: mean={stats['mean_ms']:.4f}ms")
        assert_no_regression("jink_cuda_ms", stats["mean_ms"])

    @pytest.mark.requires_cuda
    def test_lut_interpolate_latency_regression(
        self, benchmark_cuda_kernel, assert_no_regression, cuda_backend_available
    ):
        """LUT interpolation latency must not regress vs baseline."""
        if not cuda_backend_available:
            pytest.skip("CUDA backend not available")

        backend, _ = _get_backend()
        stats = benchmark_cuda_kernel(
            backend.lut_interpolate,
            [(0, 0, 100), (10, 10, 50), (20, 20, 0)],
            2.0,
            0.5,
            5,
            iterations=500,
            warmup=5,
        )
        print(f"\n  LUT interpolate CUDA: mean={stats['mean_ms']:.4f}ms")
        assert_no_regression("lut_interpolate_cuda_ms", stats["mean_ms"])

    def test_python_fallback_latency_regression(self, benchmark_cuda_kernel, assert_no_regression):
        """Python fallback latency must not regress vs baseline."""
        backend = TrajectoryPythonFallback()
        stats = benchmark_cuda_kernel(
            backend.geometric_dive,
            (0.0, 0.0, 500.0),
            100.0,
            45.0,
            30.0,
            iterations=100,
            warmup=10,
        )
        print(f"\n  Geometric dive Python: mean={stats['mean_ms']:.3f}ms")
        assert_no_regression("geometric_dive_python_ms", stats["mean_ms"])

    @pytest.mark.requires_cuda
    def test_cuda_speedup_over_python(self, benchmark_cuda_kernel, cuda_backend_available):
        """CUDA must be at least 10x faster than Python fallback."""
        if not cuda_backend_available:
            pytest.skip("CUDA backend not available")

        backend, name = _get_backend()
        if name != "cuda":
            pytest.skip("CUDA backend not active")

        cuda_backend = backend
        python_backend = TrajectoryPythonFallback()

        # Benchmark both
        cuda_stats = benchmark_cuda_kernel(
            cuda_backend.geometric_dive,
            (0.0, 0.0, 500.0),
            100.0,
            45.0,
            30.0,
            iterations=500,
            warmup=10,
        )
        python_stats = benchmark_cuda_kernel(
            python_backend.geometric_dive,
            (0.0, 0.0, 500.0),
            100.0,
            45.0,
            30.0,
            iterations=100,
            warmup=10,
        )

        speedup = python_stats["mean_ms"] / cuda_stats["mean_ms"]
        print(
            f"\n  CUDA speedup: {speedup:.1f}x (CUDA {cuda_stats['mean_ms']:.4f}ms vs Python {python_stats['mean_ms']:.3f}ms)"
        )

        assert speedup > 10.0, f"CUDA speedup {speedup:.1f}x below 10x minimum target"


# ---------------------------------------------------------------------------
# Constraint regression tests
# ---------------------------------------------------------------------------


class TestCUDAConstraintRegression:
    """CUDA kernel constraint clamping regression tests."""

    def test_speed_clamping_regression(self):
        """Speed clamping must still enforce max_dive_speed limit."""
        backend, _ = _get_backend()
        points = backend.geometric_dive((0, 0, 500), 100, 45, 100.0, max_dive_speed=50.0)
        for p in points:
            _, _, _, vx, vy, vz, _ = _point_to_tuple(p)
            speed = math.sqrt(vx**2 + vy**2 + vz**2)
            assert speed <= 50.0 + 0.1, f"Speed {speed} exceeds clamped max 50.0"

    def test_angle_clamping_regression(self):
        """Angle clamping must still enforce max_dive_angle limit."""
        backend, _ = _get_backend()
        points = backend.geometric_dive((0, 0, 500), 100, 85.0, 60.0, max_dive_angle=80.0)
        for p in points:
            _, _, _, vx, _, vz, _ = _point_to_tuple(p)
            actual_angle = math.degrees(math.atan2(abs(vz), abs(vx)))
            assert actual_angle <= 80.0 + 1.0, f"Angle {actual_angle:.1f} exceeds clamped max 80.0"

    def test_waypoint_count_regression(self):
        """Configurable waypoint count must produce exact count."""
        backend, _ = _get_backend()
        for num_points in [5, 10, 20, 50]:
            points = backend.geometric_dive((0, 0, 100), 10, 45, 20, num_points=num_points)
            assert (
                len(points) == num_points + 1
            ), f"Expected {num_points + 1} waypoints, got {len(points)}"

    def test_timestamp_monotonicity_regression(self):
        """Timestamps must be monotonically increasing."""
        backend, _ = _get_backend()
        points = backend.geometric_dive((0, 0, 500), 100, 45, 30)
        timestamps = [_point_to_tuple(p)[6] for p in points]
        if any(t > 0 for t in timestamps):
            for i in range(1, len(points)):
                assert (
                    timestamps[i] >= timestamps[i - 1]
                ), f"Timestamp regression at index {i}: {timestamps[i]} < {timestamps[i-1]}"
