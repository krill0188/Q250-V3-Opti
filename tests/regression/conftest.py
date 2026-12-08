"""Pytest fixtures for CUDA/TensorRT regression testing.

Provides:
- Baseline loading/storing (JSON)
- Performance regression comparison with configurable thresholds
- Benchmark result fixtures (CUDA kernels, TensorRT engines)
- Backend detection (CUDA vs Python fallback)
- Regression assertion helpers
- ASAN/LSAN build detection

Baselines are stored in tests/regression/baselines.json and versioned.
On regression detection, tests fail with a clear message showing the
baseline vs measured values.
"""

import json
from pathlib import Path
import time
from typing import Any, Dict, Optional

import numpy as np
import pytest

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

REGRESSION_DIR = Path(__file__).resolve().parent
BASELINE_FILE = REGRESSION_DIR / "baselines.json"
RESULTS_DIR = REGRESSION_DIR / "results"
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# ---------------------------------------------------------------------------
# Regression thresholds
# ---------------------------------------------------------------------------

# Maximum allowed performance regression (as a fraction of baseline).
# 0.20 = measured may be up to 20% slower than baseline before failing.
REGRESSION_THRESHOLD = 0.20

# Minimum speedup CUDA must show over Python fallback (for GPU runs).
CUDA_MIN_SPEEDUP = 10.0


def _load_baselines() -> Dict[str, Any]:
    """Load baselines from JSON file. Returns empty dict if file missing."""
    if BASELINE_FILE.exists():
        try:
            return json.loads(BASELINE_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _save_baselines(baselines: Dict[str, Any]) -> None:
    """Persist baselines to JSON file."""
    BASELINE_FILE.write_text(json.dumps(baselines, indent=2))


def _check_regression(
    name: str,
    measured_ms: float,
    baseline_ms: float,
    threshold: float = REGRESSION_THRESHOLD,
) -> Optional[str]:
    """Check if measured latency regressed beyond baseline * (1 + threshold).

    Returns an error message if regression detected, None otherwise.
    """
    if baseline_ms <= 0:
        return None  # No baseline to compare against
    limit = baseline_ms * (1.0 + threshold)
    if measured_ms > limit:
        return (
            f"PERFORMANCE REGRESSION: {name} measured {measured_ms:.4f}ms "
            f"exceeds baseline {baseline_ms:.4f}ms + {threshold:.0%} "
            f"threshold ({limit:.4f}ms)"
        )
    return None


# ---------------------------------------------------------------------------
# Fixtures: Baseline storage
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def regression_baselines() -> Dict[str, Any]:
    """Load all stored performance baselines."""
    return _load_baselines()


@pytest.fixture(scope="session")
def regression_results_dir(tmp_path_factory) -> Path:
    """Directory for writing benchmark result artifacts during the session."""
    d = tmp_path_factory.mktemp("regression_results")
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# Fixtures: Backend detection
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def cuda_backend_available() -> bool:
    """Whether a real CUDA backend (libtrajectory_kernels.so) is available."""
    try:
        from trajectory_bindings import get_trajectory_backend

        _, name = get_trajectory_backend(force_python=False)
        return name == "cuda"
    except Exception:
        return False


@pytest.fixture(scope="session")
def tensorrt_available() -> bool:
    """Whether real TensorRT is importable (not a stub/mock)."""
    try:
        import types

        import tensorrt as trt  # noqa: F401

        return isinstance(trt, types.ModuleType) and hasattr(trt, "Logger")
    except ImportError:
        return False


# ---------------------------------------------------------------------------
# Fixtures: Benchmark runner
# ---------------------------------------------------------------------------


@pytest.fixture
def benchmark_cuda_kernel():
    """Fixture that benchmarks a CUDA kernel call and returns latency stats.

    Usage:
        def test_something(benchmark_cuda_kernel):
            stats = benchmark_cuda_kernel(
                backend.geometric_dive, (0, 0, 500), 100, 45, 30,
                iterations=1000, warmup=10,
            )
            assert stats["mean_ms"] < 0.1
    """

    def _run(fn, *args, iterations: int = 100, warmup: int = 10, **kwargs):
        # Warmup
        for _ in range(warmup):
            fn(*args, **kwargs)

        times = []
        for _ in range(iterations):
            t0 = time.perf_counter()
            fn(*args, **kwargs)
            times.append(time.perf_counter() - t0)

        times = np.array(times)
        return {
            "mean_ms": float(np.mean(times) * 1000),
            "std_ms": float(np.std(times) * 1000),
            "min_ms": float(np.min(times) * 1000),
            "max_ms": float(np.max(times) * 1000),
            "p99_ms": float(np.percentile(times, 99) * 1000),
            "iterations": iterations,
        }

    return _run


@pytest.fixture
def assert_no_regression(regression_baselines):
    """Fixture that asserts a measured latency does not regress vs baseline.

    Usage:
        def test_something(assert_no_regression):
            stats = benchmark_cuda_kernel(...)
            assert_no_regression("geometric_dive", stats["mean_ms"])
    """

    def _check(name: str, measured_ms: float, threshold: float = REGRESSION_THRESHOLD):
        baselines = regression_baselines
        baseline_entry = baselines.get(name)
        if baseline_entry is None:
            pytest.skip(f"No baseline stored for '{name}' — skipping regression check")
            return

        baseline_ms = baseline_entry.get("mean_ms", 0.0)
        msg = _check_regression(name, measured_ms, baseline_ms, threshold)
        if msg:
            pytest.fail(msg)

    return _check


# ---------------------------------------------------------------------------
# Fixtures: TensorRT engine benchmark
# ---------------------------------------------------------------------------


@pytest.fixture
def benchmark_tensorrt_engine():
    """Fixture that benchmarks a TensorRT engine and returns latency stats.

    Requires TensorRT + CUDA. Skips on CPU-only hosts.
    """

    def _run(engine_path, input_shape=(1, 1, 157, 40), num_warmup=10, num_iter=100):
        try:
            import time

            import pycuda.autoinit
            import pycuda.driver as cuda
            import tensorrt as trt
        except ImportError:
            pytest.skip("TensorRT/pycuda not available for benchmarking")

        TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
        runtime = trt.Runtime(TRT_LOGGER)

        with open(engine_path, "rb") as f:
            engine = runtime.deserialize_cuda_engine(f.read())

        context = engine.create_execution_context()

        input_shape = list(input_shape)
        test_input = np.random.randn(*input_shape).astype(np.float32)

        input_binding = engine.get_binding_index("input")
        output_binding = engine.get_binding_index("output")

        d_input = cuda.mem_alloc(test_input.nbytes)
        output_shape = list(engine.get_binding_shape(output_binding))
        output_shape[0] = input_shape[0]
        d_output = cuda.mem_alloc(int(np.prod(output_shape)) * 4)

        # Warmup
        for _ in range(num_warmup):
            cuda.memcpy_htod(d_input, test_input)
            context.execute_v2([int(d_input), int(d_output)])
        cuda.Context.synchronize()

        # Benchmark
        times = []
        for _ in range(num_iter):
            start = time.perf_counter()
            cuda.memcpy_htod(d_input, test_input)
            context.execute_v2([int(d_input), int(d_output)])
            cuda.Context.synchronize()
            times.append(time.perf_counter() - start)

        times = np.array(times)
        return {
            "mean_ms": float(np.mean(times) * 1000),
            "std_ms": float(np.std(times) * 1000),
            "min_ms": float(np.min(times) * 1000),
            "max_ms": float(np.max(times) * 1000),
            "p99_ms": float(np.percentile(times, 99) * 1000),
            "fps": float(1.0 / np.mean(times)),
            "throughput": float(input_shape[0] / np.mean(times)),
            "iterations": num_iter,
        }

    return _run


# ---------------------------------------------------------------------------
# Fixtures: ASAN/LSAN detection
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def asan_build_available() -> bool:
    """Whether the CUDA library was built with AddressSanitizer/LeakSanitizer."""
    lib_path = PROJECT_ROOT / "build" / "libtrajectory_kernels.so"
    if not lib_path.exists():
        return False
    try:
        import subprocess

        result = subprocess.run(
            ["nm", "-D", str(lib_path)],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return "__asan_init" in result.stdout or "__lsan_init" in result.stdout
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Hook: store baseline on first run (optional, via env var)
# ---------------------------------------------------------------------------


def pytest_sessionfinish(session, exitstatus):
    """Optionally store measured baselines after the session.

    Set Q250_STORE_BASELINES=1 to write measured values to baselines.json.
    This should only be run on known-good hardware to establish new baselines.
    """
    import os

    if os.environ.get("Q250_STORE_BASELINES", "").lower() not in ("1", "true", "yes"):
        return

    baselines = _load_baselines()

    # Collect any benchmark results stored on the session
    results = getattr(session, "_regression_results", {})
    for name, stats in results.items():
        baselines[name] = {
            "mean_ms": stats["mean_ms"],
            "std_ms": stats.get("std_ms", 0.0),
            "source": stats.get("source", "regression_run"),
        }

    _save_baselines(baselines)
    session.config._regression_baselines_updated = True


def pytest_configure(config):
    """Register custom pytest markers."""
    config.addinivalue_line(
        "markers",
        "requires_asan: skip if not built with AddressSanitizer/LeakSanitizer",
    )
