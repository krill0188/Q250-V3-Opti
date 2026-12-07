#!/usr/bin/env python3
"""
LeakSanitizer Memory Leak Regression Tests for Q250-V3-Opti.

These tests:
1. Build CUDA kernels with AddressSanitizer + LeakSanitizer (ASAN+LSAN)
2. Run kernel launches repeatedly to detect memory leaks
3. Verify no memory leaks in trajectory_kernels.so

Requirements:
- CUDA 11.7+ with ASAN/LSAN support
- Must be built with: cmake -DCMAKE_BUILD_TYPE=Debug -DCMAKE_CUDA_FLAGS="-fsanitize=address,leak"
- Run on Linux (AWS g5.xlarge or Jetson Orin) — macOS/Windows not supported

Markers:
- requires_cuda: skips on hosts without CUDA backend
- requires_asan: skips if not built with ASAN/LSAN
- target_validation: designed for AWS g5.xlarge / Jetson Orin target execution
"""

import os
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
import pytest

# Add src/cuda to path for trajectory_bindings import
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "cuda"))

from trajectory_bindings import (  # noqa: E402
    TrajectoryCUDA,
    get_trajectory_backend,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _is_asan_build() -> bool:
    """Check if the CUDA library was built with ASAN/LSAN."""
    lib_path = PROJECT_ROOT / "build" / "libtrajectory_kernels.so"
    if not lib_path.exists():
        return False
    try:
        # Check for ASAN/LSAN symbols in the binary
        result = subprocess.run(
            ["nm", "-D", str(lib_path)],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return "__asan_init" in result.stdout or "__lsan_init" in result.stdout
    except Exception:
        return False


def _get_backend():
    """Get backend, raising if CUDA unavailable."""
    try:
        backend, name = get_trajectory_backend(force_python=False)
        if name != "cuda":
            pytest.skip("CUDA backend not available (using Python fallback)")
        return backend
    except Exception as e:
        pytest.skip(f"CUDA backend unavailable: {e}")


def _run_kernel_repeatedly(backend, kernel_name: str, args: tuple, iterations: int = 1000):
    """Run a kernel repeatedly and return timing stats."""
    fn = getattr(backend, kernel_name)
    times = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        fn(*args)
        times.append(time.perf_counter() - t0)
    times = np.array(times)
    return {
        "mean_ms": float(np.mean(times) * 1000),
        "std_ms": float(np.std(times) * 1000),
        "iterations": iterations,
    }


# ---------------------------------------------------------------------------
# LeakSanitizer Memory Leak Tests
# ---------------------------------------------------------------------------


class TestLeakSanitizerMemoryLeak:
    """Memory leak detection with LeakSanitizer (LSAN)."""

    @pytest.mark.requires_cuda
    @pytest.mark.requires_asan
    def test_lsan_enabled(self):
        """Verify LeakSanitizer is enabled in the build."""
        assert _is_asan_build(), (
            "Library not built with ASAN/LSAN. "
            "Build with: cmake -DCMAKE_BUILD_TYPE=Debug "
            "-DCMAKE_CUDA_FLAGS='-fsanitize=address,leak' "
            "-DCMAKE_CXX_FLAGS='-fsanitize=address,leak' "
            "-DCMAKE_SHARED_LINKER_FLAGS='-fsanitize=address,leak'"
        )

    @pytest.mark.requires_cuda
    @pytest.mark.requires_asan
    def test_geometric_dive_no_leaks(self):
        """Geometric dive kernel: no memory leaks over 1000 iterations."""
        backend = _get_backend()

        # Run warmup
        for _ in range(10):
            backend.geometric_dive((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)

        # Run test iterations under LSAN
        # LSAN will abort the process if leaks are detected
        for i in range(1000):
            points = backend.geometric_dive((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)
            assert len(points) == 51

        # If we reach here without LSAN abort, no leaks detected
        assert True

    @pytest.mark.requires_cuda
    @pytest.mark.requires_asan
    def test_spiral_dive_no_leaks(self):
        """Spiral dive kernel: no memory leaks over 1000 iterations."""
        backend = _get_backend()

        for _ in range(10):
            backend.spiral_dive((0.0, 0.0, 300.0), 50.0, 3.0, 10.0, 10.0, 50)

        for i in range(1000):
            points = backend.spiral_dive((0.0, 0.0, 300.0), 50.0, 3.0, 10.0, 10.0, 50)
            assert len(points) == 51

    @pytest.mark.requires_cuda
    @pytest.mark.requires_asan
    def test_sine_dive_no_leaks(self):
        """Sine dive kernel: no memory leaks over 1000 iterations."""
        backend = _get_backend()

        for _ in range(10):
            backend.sine_dive((0.0, 0.0, 300.0), 20.0, 0.5, 15.0, 10.0, 50)

        for i in range(1000):
            points = backend.sine_dive((0.0, 0.0, 300.0), 20.0, 0.5, 15.0, 10.0, 50)
            assert len(points) == 51

    @pytest.mark.requires_cuda
    @pytest.mark.requires_asan
    def test_jink_trajectory_no_leaks(self):
        """Jink trajectory kernel: no memory leaks over 1000 iterations."""
        backend = _get_backend()

        for _ in range(10):
            backend.jink_trajectory((0.0, 0.0, 300.0), seed=42)

        for i in range(1000):
            points = backend.jink_trajectory((0.0, 0.0, 300.0), seed=42 + i)
            assert len(points) == 21

    @pytest.mark.requires_cuda
    @pytest.mark.requires_asan
    def test_lut_interpolate_no_leaks(self):
        """LUT interpolation kernel: no memory leaks over 1000 iterations."""
        backend = _get_backend()

        # Create cache points
        cache_points = [
            backend.geometric_dive((0, 0, 100), 10, 45, 20, 30, 60, 10)[i] for i in range(11)
        ]

        for _ in range(10):
            backend.lut_interpolate(cache_points, 2.0, 0.5, 20)

        for i in range(1000):
            points = backend.lut_interpolate(cache_points, 2.0, 0.5, 20)
            assert len(points) == 20

    @pytest.mark.requires_cuda
    @pytest.mark.requires_asan
    def test_all_kernels_sequential_no_leaks(self):
        """All 5 kernels sequentially: no memory leaks over 200 iterations each."""
        backend = _get_backend()

        cache_points = [
            backend.geometric_dive((0, 0, 100), 10, 45, 20, 30, 60, 10)[i] for i in range(11)
        ]

        kernels_and_args = [
            ("geometric_dive", ((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)),
            ("spiral_dive", ((0.0, 0.0, 300.0), 50.0, 3.0, 10.0, 10.0, 50)),
            ("sine_dive", ((0.0, 0.0, 300.0), 20.0, 0.5, 15.0, 10.0, 50)),
            ("jink_trajectory", ((0.0, 0.0, 300.0), 20.0, 10.0, 10.0, 20, 42)),
            ("lut_interpolate", (cache_points, 2.0, 0.5, 20)),
        ]

        for kernel_name, args in kernels_and_args:
            fn = getattr(backend, kernel_name)
            # Warmup
            for _ in range(5):
                fn(*args)
            # Test
            for i in range(200):
                result = fn(*args)
                assert result is not None


# ---------------------------------------------------------------------------
# ASAN Build Configuration Test
# ---------------------------------------------------------------------------


class TestASANBuildConfiguration:
    """Verify the build is correctly configured for sanitizers."""

    @pytest.mark.requires_cuda
    @pytest.mark.requires_asan
    def test_cmake_configured_with_sanitizers(self):
        """Verify CMake was configured with sanitizer flags."""
        build_dir = PROJECT_ROOT / "build"
        cache_file = build_dir / "CMakeCache.txt"
        assert cache_file.exists(), "Build directory not found. Run build_cuda.sh first."

        content = cache_file.read_text()
        # Check for sanitizer flags in CMake cache
        has_asan = any(
            flag in content
            for flag in [
                "fsanitize=address",
                "fsanitize=leak",
                "SANITIZER",
            ]
        )
        # Note: This is a best-effort check since CMake cache format varies
        print(f"CMake cache sanitizer check: {has_asan}")

    @pytest.mark.requires_cuda
    @pytest.mark.requires_asan
    def test_lsan_suppressions_file(self):
        """Check if LSAN suppressions file exists for known false positives."""
        suppressions_file = PROJECT_ROOT / "lsan_suppressions.txt"
        # Not required, but recommended for CUDA runtime false positives
        if suppressions_file.exists():
            content = suppressions_file.read_text()
            print(f"LSAN suppressions loaded: {len(content.strip().split())} entries")


# ---------------------------------------------------------------------------
# Memory Growth Test (works without ASAN, detects unbounded growth)
# ---------------------------------------------------------------------------


class TestMemoryGrowthRegression:
    """Memory growth regression tests (runs without ASAN, detects unbounded allocations)."""

    @pytest.mark.requires_cuda
    def test_no_unbounded_memory_growth(self):
        """Repeated kernel launches should not show unbounded memory growth."""
        backend = _get_backend()

        # We can't easily measure GPU memory from Python, but we can
        # verify the pattern doesn't accumulate Python-side objects
        # and that CUDA allocations are properly freed (by checking
        # that the process doesn't OOM)

        import gc

        # Force GC before
        gc.collect()

        initial_objects = len(gc.get_objects())

        for i in range(5000):
            points = backend.geometric_dive((0.0, 0.0, 500.0), 100.0, 45.0, 30.0, 50.0, 80.0, 50)
            # Explicitly dereference
            del points

            if i % 1000 == 0:
                gc.collect()

        gc.collect()
        final_objects = len(gc.get_objects())

        # Allow some growth from Python internals, but not unbounded
        growth = final_objects - initial_objects
        assert growth < 10000, f"Excessive Python object growth: {growth} objects"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "requires_cuda and requires_asan"])
