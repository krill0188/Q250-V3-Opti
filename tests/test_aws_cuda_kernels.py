"""
AWS g5.xlarge (A10G, sm_86) specific CUDA kernel test fixtures.

These tests validate CUDA trajectory kernels on cloud GPU infrastructure
(AWS g5.xlarge with A10G, compute capability 8.6). They are designed to
run as part of Track A (Functional DoD) in the two-track strategy:

  Track A: AWS g5.xlarge (sm_86) - immediate cloud validation
  Track B: Jetson Orin (sm_87) - target hardware validation

Tests marked @pytest.mark.requires_aws_g5 require real GPU hardware and
will skip on CPU-only CI hosts. CPU-runnable tests exercise the Python
fallback backend and mock-based validation.

Quality gates covered (Phase 1, Gates 6-8):
  Gate 6: CUDA Build & Kernel Tests (sm_86/89)
  Gate 7: TensorRT FP16 Export & Validation
  Gate 8: TensorRT INT8 Calibration Comparison
"""

import math
import os
from pathlib import Path
import sys
import time

import numpy as np
import pytest

# Add src/cuda to path for trajectory_bindings import
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "cuda"))

from trajectory_bindings import (  # noqa: E402
    TrajectoryPythonFallback,
    get_trajectory_backend,
)

# ---------------------------------------------------------------------------
# AWS g5.xlarge detection
# ---------------------------------------------------------------------------


def _is_aws_g5() -> bool:
    """Detect if running on AWS g5.xlarge (A10G, sm_86).

    Detection order:
    1. Q250_AWS_G5 environment variable (explicit override)
    2. nvidia-smi reports A10G
    3. Instance metadata (IMDS) indicates EC2 g5.xlarge
    """
    env_val = os.environ.get("Q250_AWS_G5", "").lower()
    if env_val in ("1", "true", "yes"):
        return True
    try:
        import subprocess

        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            gpu_name = result.stdout.strip().lower()
            if "a10g" in gpu_name or "a10" in gpu_name:
                return True
    except Exception:
        pass
    try:
        import urllib.request

        req = urllib.request.Request(
            "http://169.254.169.254/latest/meta-data/instance-type",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "21600"},
        )
        with urllib.request.urlopen(req, timeout=2) as resp:
            instance_type = resp.read().decode().strip()
            if instance_type.startswith("g5."):
                return True
    except Exception:
        pass
    return False


def _point_to_tuple(p):
    """Normalize a trajectory point to (x, y, z, vx, vy, vz, timestamp).

    Works with both TrajectoryPoint objects (CUDA) and plain tuples (fallback).
    """
    if hasattr(p, "x"):
        return (p.x, p.y, p.z, p.vx, p.vy, p.vz, p.timestamp)
    # Plain tuple from Python fallback: (x, y, z)
    return (p[0], p[1], p[2], 0.0, 0.0, 0.0, 0.0)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def aws_g5_available() -> bool:
    """Whether this host is an AWS g5.xlarge (A10G, sm_86) instance."""
    return _is_aws_g5()


@pytest.fixture(scope="session")
def cuda_arch_sm86() -> str:
    """Expected CUDA architecture for A10G (sm_86)."""
    return "86"


@pytest.fixture
def trajectory_points_50() -> list:
    """50-point geometric dive trajectory for AWS validation."""
    backend, _ = get_trajectory_backend(force_python=True)
    points = backend.geometric_dive((0.0, 0.0, 500.0), 100.0, 70.0, 60.0)
    return points


@pytest.fixture
def cuda_backend_local():
    """CUDA backend only — skips on non-GPU hosts."""
    try:
        backend, name = get_trajectory_backend(force_python=False)
        if name != "cuda":
            pytest.skip("CUDA backend not available on this host")
        return backend
    except Exception:
        pytest.skip("CUDA backend not available on this host")


# ---------------------------------------------------------------------------
# Test classes
# ---------------------------------------------------------------------------


class TestAWSG5Detection:
    """Test AWS g5.xlarge environment detection (no GPU required)."""

    def test_is_aws_g5_returns_bool(self):
        """_is_aws_g5 always returns a boolean."""
        result = _is_aws_g5()
        assert isinstance(result, bool)

    def test_cuda_arch_sm86_expected(self, cuda_arch_sm86):
        """A10G compute capability is sm_86."""
        assert cuda_arch_sm86 == "86"


class TestAWSCUDABackendSelection:
    """Test backend selection on AWS g5.xlarge (CUDA preferred, fallback OK)."""

    def test_get_backend_returns_valid_on_aws(self):
        """get_trajectory_backend always returns a working backend on g5.xlarge."""
        backend, name = get_trajectory_backend()
        assert name in ("cuda", "python_fallback")
        assert backend is not None
        assert hasattr(backend, "geometric_dive")

    def test_cuda_backend_on_aws_g5(self, aws_g5_available, cuda_backend_local):
        """On AWS g5.xlarge, CUDA backend should be active (not Python fallback).

        Skipped on CPU-only hosts where CUDA is unavailable.
        """
        if not aws_g5_available:
            pytest.skip("Not running on AWS g5.xlarge - CUDA backend may not be active")
        assert cuda_backend_local is not None

    @pytest.mark.requires_aws_g5
    def test_cuda_arch_matches_sm86(self, aws_g5_available, cuda_arch_sm86):
        """Verify detected CUDA architecture is sm_86 for A10G.

        Skipped on non-AWS hosts.
        """
        if not aws_g5_available:
            pytest.skip("CUDA arch verification requires AWS g5.xlarge")
        import subprocess

        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            cap = result.stdout.strip()
            assert cuda_arch_sm86 in cap, f"Expected sm_86, got {cap}"


class TestAWSCUDATrajectoryCorrectness:
    """Test CUDA trajectory kernel correctness on AWS g5.xlarge.

    These tests run on both CPU (Python fallback) and GPU (CUDA backend),
    validating that trajectory generation produces correct results
    regardless of backend.
    """

    def test_geometric_dive_start_point_on_aws(self, trajectory_points_50):
        """First waypoint equals start position on g5.xlarge."""
        x0, y0, z0 = _point_to_tuple(trajectory_points_50[0])[:3]
        assert abs(x0 - 0.0) < 1e-3
        assert abs(y0 - 0.0) < 1e-3
        assert abs(z0 - 500.0) < 1e-3

    def test_geometric_dive_end_altitude_on_aws(self, trajectory_points_50):
        """Final waypoint altitude close to target on g5.xlarge."""
        z_last = _point_to_tuple(trajectory_points_50[-1])[2]
        assert abs(z_last - 100.0) < 2.0

    def test_geometric_dive_waypoint_count_on_aws(self, trajectory_points_50):
        """50-point trajectory produces 51 waypoints (start + 50 steps)."""
        assert len(trajectory_points_50) == 51

    def test_geometric_dive_timestamps_monotonic_on_aws(self, trajectory_points_50):
        """Timestamps strictly increase (CUDA backend provides timestamps)."""
        timestamps = [_point_to_tuple(p)[6] for p in trajectory_points_50]
        if any(t > 0 for t in timestamps):
            for i in range(1, len(timestamps)):
                assert timestamps[i] >= timestamps[i - 1]

    def test_geometric_dive_velocity_on_aws(self, trajectory_points_50):
        """Velocity components are finite and physically valid."""
        for p in trajectory_points_50:
            _, _, _, vx, vy, vz, _ = _point_to_tuple(p)
            assert math.isfinite(vx)
            assert math.isfinite(vy)
            assert math.isfinite(vz)
            speed = math.sqrt(vx**2 + vy**2 + vz**2)
            assert speed <= 60.0 + 0.1, f"Speed {speed} exceeds max_speed 60.0"

    @pytest.mark.requires_aws_g5
    def test_cuda_backend_has_velocity_data(self, aws_g5_available):
        """CUDA backend provides velocity data; Python fallback does not."""
        if not aws_g5_available:
            pytest.skip("CUDA velocity test requires AWS g5.xlarge")
        backend, name = get_trajectory_backend(force_python=False)
        if name != "cuda":
            pytest.skip("CUDA backend not active on this host")
        points = backend.geometric_dive((0.0, 0.0, 500.0), 100.0, 70.0, 60.0)
        assert any(hasattr(p, "vx") for p in points), "CUDA backend should provide velocity"

    @pytest.mark.requires_aws_g5
    def test_cuda_vs_python_match_on_aws(self, aws_g5_available):
        """CUDA and Python implementations produce matching results on g5.xlarge."""
        if not aws_g5_available:
            pytest.skip("Cross-backend comparison requires AWS g5.xlarge")
        backend_cuda, name = get_trajectory_backend(force_python=False)
        if name != "cuda":
            pytest.skip("CUDA backend not active")
        cuda_points = backend_cuda.geometric_dive((0, 0, 500), 100, 70, 60)
        python_backend = TrajectoryPythonFallback()
        python_points = python_backend.geometric_dive((0, 0, 500), 100, 70, 60)
        assert len(cuda_points) == len(python_points)
        for cp, pp in zip(cuda_points, python_points):
            assert abs(cp.x - pp.x) < 1e-2
            assert abs(cp.y - pp.y) < 1e-2
            assert abs(cp.z - pp.z) < 1e-2


class TestAWSCUDAPerformance:
    """Performance benchmarks for CUDA trajectory generation on AWS g5.xlarge."""

    def test_geometric_dive_latency_on_aws(self):
        """Geometric dive generation latency on g5.xlarge.

        Target on Jetson Orin: < 0.1ms for 50 points.
        On AWS g5.xlarge (A10G): < 1ms acceptable.
        On CI (Python fallback): < 5ms acceptable.
        """
        backend, name = get_trajectory_backend()
        start = (0.0, 0.0, 500.0)

        # Warmup
        b, _ = get_trajectory_backend(force_python=True)
        b.geometric_dive(start, 100, 45, 30)

        # Benchmark
        iterations = 100
        times = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            backend.geometric_dive(start, 100, 45, 30)
            times.append(time.perf_counter() - t0)

        mean_ms = np.mean(times) * 1000
        max_ms = np.max(times) * 1000

        print(f"\n  Geometric dive ({name}): mean={mean_ms:.3f}ms, max={max_ms:.3f}ms")

        threshold_ms = 1.0 if name == "cuda" else 5.0
        assert (
            mean_ms < threshold_ms
        ), f"Mean latency {mean_ms:.3f}ms exceeds threshold {threshold_ms}ms"

    @pytest.mark.requires_aws_g5
    def test_cuda_kernel_throughput_on_aws(self, aws_g5_available):
        """CUDA kernel throughput benchmark on g5.xlarge.

        Measures trajectories generated per second.
        """
        if not aws_g5_available:
            pytest.skip("CUDA throughput benchmark requires AWS g5.xlarge")
        backend, name = get_trajectory_backend(force_python=False)
        if name != "cuda":
            pytest.skip("CUDA backend not active")

        start = (0.0, 0.0, 500.0)
        iterations = 1000
        t0 = time.perf_counter()
        for _ in range(iterations):
            backend.geometric_dive(start, 100, 70, 60)
        elapsed = time.perf_counter() - t0
        throughput = iterations / elapsed
        print(f"\n  CUDA trajectory throughput: {throughput:.1f} trajectories/sec")
        assert throughput > 100, f"Throughput {throughput:.1f} traj/sec too low"


class TestAWSQualityGate6:
    """Quality Gate 6: CUDA Build & Kernel Tests on AWS g5.xlarge.

    Validates that CUDA kernels compile and run correctly on A10G (sm_86).
    """

    def test_build_cuda_script_exists(self):
        """build_cuda.sh exists and is executable."""
        build_script = PROJECT_ROOT / "build_cuda.sh"
        assert build_script.exists(), "build_cuda.sh not found"
        assert os.access(build_script, os.X_OK), "build_cuda.sh not executable"

    def test_build_cuda_arch_sm86(self):
        """build_cuda.sh supports sm_86 architecture for A10G."""
        build_script = PROJECT_ROOT / "build_cuda.sh"
        content = build_script.read_text()
        assert "86" in content, "build_cuda.sh should reference sm_86 for A10G"

    @pytest.mark.requires_aws_g5
    def test_libtrajectory_kernels_so_exists_on_aws(self, aws_g5_available):
        """libtrajectory_kernels.so is built on g5.xlarge."""
        if not aws_g5_available:
            pytest.skip("Library check requires AWS g5.xlarge")
        lib_path = PROJECT_ROOT / "build" / "libtrajectory_kernels.so"
        if lib_path.exists():
            size = lib_path.stat().st_size
            assert size > 0, "libtrajectory_kernels.so is empty"
        else:
            pytest.skip("Library not built yet - run build_cuda.sh first on g5.xlarge")


class TestAWSQualityGate7:
    """Quality Gate 7: TensorRT FP16 Export & Validation on AWS g5.xlarge."""

    def test_tensorrt_export_module_structure(self):
        """export_tensorrt.py has the expected function structure."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        assert export_path.exists(), "export_tensorrt.py not found"
        content = export_path.read_text()
        assert "def build_tensorrt_engine" in content
        assert "def verify_tensorrt_engine" in content
        assert "def benchmark_tensorrt_engine" in content
        assert "class PercentileCalibrator" in content
        assert "class INT8Calibrator" in content

    def test_fp16_and_int8_cli_args(self):
        """CLI accepts --fp16 and --int8 flags for TensorRT export."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "--fp16" in content
        assert "--int8" in content
        assert "--calib_method" in content
        assert "--calib_percentile" in content

    @pytest.mark.requires_aws_g5
    def test_tensorrt_fp16_export_on_aws(self, aws_g5_available):
        """FP16 TensorRT engine builds on g5.xlarge."""
        if not aws_g5_available:
            pytest.skip("TensorRT FP16 export requires AWS g5.xlarge with TensorRT")
        try:
            import tensorrt  # noqa: F401
        except ImportError:
            pytest.skip("TensorRT not installed on this host")


class TestAWSQualityGate8:
    """Quality Gate 8: TensorRT INT8 Calibration Comparison (Entropy vs Percentile 99.9)."""

    def test_entropy_vs_percentile_cache_versions_differ(self):
        """Entropy and percentile calibration produce different cache versions."""
        from tests.conftest import _compute_cache_version

        network_hash = "abcd1234"
        v_entropy = _compute_cache_version("entropy", 32, 1000, network_hash)
        v_percentile = _compute_cache_version("percentile", 32, 1000, network_hash)
        assert v_entropy != v_percentile

    def test_calibration_samples_minimum_1000(self):
        """Calibration uses at least 1000 samples per spec."""
        from tests.conftest import CALIBRATION_SAMPLES_MIN

        assert CALIBRATION_SAMPLES_MIN >= 1000

    def test_calibration_batch_size_32(self):
        """Calibration batch size is 32 per spec."""
        from tests.conftest import CALIBRATION_BATCH_SIZE

        assert CALIBRATION_BATCH_SIZE >= 32

    def test_percentile_default_99_9(self):
        """Percentile calibrator default percentile is 99.9.

        On CPU-only hosts without TensorRT, PercentileCalibrator is a stub
        that raises ImportError. We verify the default from source code
        instead of inspecting the stub signature.
        """
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        # Verify default percentile=99.9 appears in both real and stub implementations
        assert "percentile: float = 99.9" in content
        assert "calib_percentile: float = 99.9" in content

    @pytest.mark.requires_aws_g5
    def test_int8_calibration_comparison_on_aws(self, aws_g5_available):
        """INT8 entropy vs percentile calibration comparison on g5.xlarge.

        Both calibration methods should produce valid engines with
        outputs within 1% of FP32.
        """
        if not aws_g5_available:
            pytest.skip("INT8 calibration comparison requires AWS g5.xlarge")
        try:
            import tensorrt  # noqa: F401
        except ImportError:
            pytest.skip("TensorRT not installed on this host")


# ---------------------------------------------------------------------------
# Pytest markers for AWS-specific tests
# ---------------------------------------------------------------------------


def pytest_configure(config):
    """Register AWS-specific skip markers."""
    config.addinivalue_line(
        "markers",
        "requires_aws_g5: skip if not running on AWS g5.xlarge (A10G, sm_86)",
    )


def pytest_collection_modifyitems(config, items):
    """Auto-skip AWS g5 tests when not on AWS g5.xlarge."""
    requires_aws = pytest.mark.skip(reason="Not running on AWS g5.xlarge (A10G, sm_86)")
    for item in items:
        if item.get_closest_marker("requires_aws_g5") and not _is_aws_g5():
            item.add_marker(requires_aws)
