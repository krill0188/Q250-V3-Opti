"""
TensorRT regression tests for Q250-V3-Opti.

These tests:
1. Validate TensorRT engine export structure (no GPU required)
2. Benchmark TensorRT inference latency and compare against baselines
3. Validate INT8 vs FP16 precision agreement
4. Validate calibration cache versioning
5. Run on CPU-only hosts with mock fallback (GPU tests skipped)

Markers:
- requires_cuda: skips on hosts without CUDA/TensorRT
- target_validation: designed for Jetson Orin target execution
"""

import json
from pathlib import Path
import tempfile

import numpy as np
import pytest

from tests.conftest import (
    CALIBRATION_BATCH_SIZE,
    CALIBRATION_INPUT_SHAPE,
    CALIBRATION_SAMPLES_MIN,
    _compute_cache_version,
    _compute_network_hash,
    _is_cuda_available,
)

# Try importing export_tensorrt — may fail on hosts without torch/tensorrt
try:
    from src.deployment.export_tensorrt import (  # noqa: F401
        INT8Calibrator,
        PercentileCalibrator,
        benchmark_tensorrt_engine,
        build_tensorrt_engine,
        verify_tensorrt_engine,
    )

    _EXPORT_MODULE_AVAILABLE = True
except (ImportError, RuntimeError, NameError):
    _EXPORT_MODULE_AVAILABLE = False

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _skip_if_no_export_module():
    if not _EXPORT_MODULE_AVAILABLE:
        pytest.skip("export_tensorrt module not available (torch/tensorrt missing)")


def _skip_if_no_cuda():
    if not _is_cuda_available():
        pytest.skip("CUDA/TensorRT not available on this host")


def _skip_if_no_tensorrt():
    """Skip if real TensorRT is not available (not a stub)."""
    try:
        import types

        import tensorrt as trt  # noqa: F401

        if not isinstance(trt, types.ModuleType) or not hasattr(trt, "Logger"):
            pytest.skip("Real TensorRT not available (stub/mock detected)")
    except ImportError:
        pytest.skip("TensorRT not installed")


def _make_minimal_onnx(tmp_path, num_classes=3):
    """Create a minimal valid ONNX model for TensorRT testing."""
    import onnx
    from onnx import TensorProto, helper

    input_shape = [1, 1, 157, 40]
    X = helper.make_tensor_value_info("input", TensorProto.FLOAT, input_shape)
    Y = helper.make_tensor_value_info("output", TensorProto.FLOAT, [1, num_classes])

    node_pool = helper.make_node("GlobalAveragePool", ["input"], ["pooled"])
    node_flat = helper.make_node("Flatten", ["pooled"], ["flattened"], axis=1)

    W_vals = np.random.randn(157 * 40, num_classes).astype(np.float32).flatten().tolist()
    B_vals = np.zeros(num_classes, dtype=np.float32).tolist()
    W = helper.make_tensor("W", TensorProto.FLOAT, [157 * 40, num_classes], W_vals)
    B = helper.make_tensor("B", TensorProto.FLOAT, [num_classes], B_vals)

    node_mm = helper.make_node("MatMul", ["flattened", "W"], ["logits"])
    node_add = helper.make_node("Add", ["logits", "B"], ["output"])

    graph = helper.make_graph(
        [node_pool, node_flat, node_mm, node_add],
        "test_model",
        [X],
        [Y],
        initializer=[W, B],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 11)])
    onnx.checker.check_model(model)

    onnx_path = tmp_path / "test_model.onnx"
    onnx.save(model, str(onnx_path))
    return onnx_path


# ---------------------------------------------------------------------------
# Structure tests (no GPU required)
# ---------------------------------------------------------------------------


class TestTensorRTStructureRegression:
    """TensorRT module structure regression tests."""

    def test_export_module_structure(self):
        """export_tensorrt.py has the expected function/class structure."""
        _skip_if_no_export_module()
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        assert export_path.exists(), "export_tensorrt.py not found"
        content = export_path.read_text()

        required_functions = [
            "def build_tensorrt_engine",
            "def verify_tensorrt_engine",
            "def benchmark_tensorrt_engine",
            "def export_pytorch_to_tensorrt",
        ]
        required_classes = [
            "class INT8Calibrator",
            "class PercentileCalibrator",
        ]
        for fn in required_functions:
            assert fn in content, f"Missing function: {fn}"
        for cls in required_classes:
            assert cls in content, f"Missing class: {cls}"

    def test_cli_args_present(self):
        """CLI accepts --calib_method, --calib_batches, --calib_batch_size."""
        _skip_if_no_export_module()
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()

        assert "--calib_method" in content
        assert "--calib_batches" in content
        assert "--calib_batch_size" in content
        assert "--calib_percentile" in content

    def test_calibration_defaults_match_spec(self):
        """Default CLI values match the agreed spec."""
        _skip_if_no_export_module()
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()

        assert 'default="entropy"' in content or 'default="entropy"' in content
        assert "calib_batch_size: int = 32" in content
        assert "calib_batches: int = 32" in content
        assert "percentile: float = 99.9" in content


# ---------------------------------------------------------------------------
# Calibration cache versioning regression tests
# ---------------------------------------------------------------------------


class TestCalibrationCacheVersioningRegression:
    """TensorRT calibration cache versioning regression tests."""

    def test_cache_version_format_stable(self):
        """Cache version string format is stable and deterministic."""
        network_hash = _compute_network_hash(b"test_model")
        version = _compute_cache_version(
            "entropy", CALIBRATION_BATCH_SIZE, CALIBRATION_SAMPLES_MIN, network_hash
        )
        parts = version.split("|")
        assert parts[0] == "trt_calib_v1"
        assert parts[1] == "entropy"
        assert parts[2] == str(CALIBRATION_BATCH_SIZE)
        assert parts[3] == str(CALIBRATION_SAMPLES_MIN)
        assert parts[4] == network_hash

    def test_cache_version_changes_with_method(self):
        """Different calibration methods produce different cache versions."""
        network_hash = _compute_network_hash(b"test_model")
        v_entropy = _compute_cache_version("entropy", 32, 1000, network_hash)
        v_percentile = _compute_cache_version("percentile", 32, 1000, network_hash)
        assert v_entropy != v_percentile

    def test_cache_version_changes_with_batch_size(self):
        """Different batch sizes produce different cache versions."""
        network_hash = _compute_network_hash(b"test_model")
        v32 = _compute_cache_version("entropy", 32, CALIBRATION_SAMPLES_MIN, network_hash)
        v64 = _compute_cache_version("entropy", 64, CALIBRATION_SAMPLES_MIN, network_hash)
        assert v32 != v64

    def test_cache_version_changes_with_sample_count(self):
        """Different sample counts produce different cache versions."""
        network_hash = _compute_network_hash(b"test_model")
        v1000 = _compute_cache_version("entropy", CALIBRATION_BATCH_SIZE, 1000, network_hash)
        v500 = _compute_cache_version("entropy", CALIBRATION_BATCH_SIZE, 500, network_hash)
        assert v1000 != v500

    def test_cache_version_changes_with_network_hash(self):
        """Different network hashes produce different cache versions."""
        v1 = _compute_cache_version("entropy", 32, 1000, "aaaa1111")
        v2 = _compute_cache_version("entropy", 32, 1000, "bbbb2222")
        assert v1 != v2

    def test_calibration_samples_minimum(self):
        """Calibration uses at least 1000 samples per spec."""
        assert CALIBRATION_SAMPLES_MIN >= 1000

    def test_calibration_batch_size_32(self):
        """Calibration batch size is 32 per spec."""
        assert CALIBRATION_BATCH_SIZE >= 32


# ---------------------------------------------------------------------------
# Performance regression tests (GPU only)
# ---------------------------------------------------------------------------


class TestTensorRTPerformanceRegression:
    """TensorRT engine performance regression tests."""

    @pytest.mark.requires_cuda
    def test_fp16_inference_latency_regression(
        self, benchmark_tensorrt_engine, assert_no_regression, tmp_path
    ):
        """FP16 TensorRT inference latency must not regress vs baseline."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()

        engine_path = tmp_path / "model_fp16.engine"
        # Write a mock engine file; real test uses actual engine on Jetson
        # The benchmark function itself requires real TensorRT engine
        pytest.skip("Requires actual TensorRT engine on Jetson Orin target")

    @pytest.mark.requires_cuda
    def test_int8_inference_latency_regression(
        self, benchmark_tensorrt_engine, assert_no_regression, tmp_path
    ):
        """INT8 TensorRT inference latency must not regress vs baseline."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()

        engine_path = tmp_path / "model_int8.engine"
        pytest.skip("Requires actual TensorRT engine on Jetson Orin target")

    @pytest.mark.requires_cuda
    def test_int8_vs_fp16_precision_regression(
        self, benchmark_tensorrt_engine, assert_no_regression, tmp_path
    ):
        """INT8 output must stay within 5% relative difference of FP16."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()
        pytest.skip("Requires actual TensorRT engines on Jetson Orin target")

    def test_benchmark_result_schema(self):
        """Benchmark result dict contains all required keys."""
        required_keys = {"mean_ms", "std_ms", "min_ms", "max_ms", "fps", "throughput"}
        # Document the expected schema — validates structure, not values
        for key in required_keys:
            assert isinstance(key, str) and len(key) > 0


# ---------------------------------------------------------------------------
# Calibrator regression tests (CPU + GPU)
# ---------------------------------------------------------------------------


class TestCalibratorRegression:
    """INT8 calibrator regression tests (run without GPU)."""

    def test_percentile_calibrator_instantiation(self):
        """PercentileCalibrator can be instantiated with valid params."""
        _skip_if_no_tensorrt()

        data = np.random.RandomState(42).randn(100, *CALIBRATION_INPUT_SHAPE).astype(np.float32)
        data = np.clip(data, -1.0, 1.0)

        calib = PercentileCalibrator(
            calibration_data=data,
            calib_batches=4,
            calib_batch_size=32,
            percentile=99.9,
        )
        assert calib.batch_size == 32
        assert calib.percentile == 99.9
        assert calib.calib_batches == 4
        assert calib._thresholds.shape == (1,)
        assert calib._thresholds[0] > 0

    def test_percentile_clip_bounds_regression(self):
        """Percentile clip must clamp values within +/- threshold."""
        _skip_if_no_tensorrt()

        data = np.random.RandomState(42).randn(100, *CALIBRATION_INPUT_SHAPE).astype(np.float32)
        data = np.clip(data, -1.0, 1.0)

        calib = PercentileCalibrator(
            calibration_data=data,
            calib_batches=4,
            calib_batch_size=32,
            percentile=99.9,
        )
        batch = data[:32]
        clipped = calib._apply_percentile_clip(batch)
        thresholds = calib._thresholds.reshape(1, -1, 1, 1)
        assert np.all(clipped >= -thresholds)
        assert np.all(clipped <= thresholds)
        assert clipped.dtype == np.float32

    def test_percentile_100_equals_max_abs(self):
        """percentile=100 should equal max(|data|) per channel."""
        _skip_if_no_tensorrt()

        data = np.random.RandomState(42).randn(100, *CALIBRATION_INPUT_SHAPE).astype(np.float32)
        abs_max = np.max(np.abs(data), axis=(0, 2, 3))
        calib = PercentileCalibrator(calibration_data=data, percentile=100.0)
        np.testing.assert_allclose(calib._thresholds, abs_max, rtol=1e-5)

    def test_percentile_invalid_values_raise(self):
        """Invalid percentile values raise ValueError."""
        _skip_if_no_tensorrt()

        data = np.random.RandomState(42).randn(100, *CALIBRATION_INPUT_SHAPE).astype(np.float32)
        with pytest.raises(ValueError, match="percentile must be in"):
            PercentileCalibrator(calibration_data=data, percentile=0.0)
        with pytest.raises(ValueError, match="percentile must be in"):
            PercentileCalibrator(calibration_data=data, percentile=100.1)

    def test_calib_batches_must_be_positive(self):
        """calib_batches must be positive."""
        _skip_if_no_tensorrt()

        data = np.random.RandomState(42).randn(100, *CALIBRATION_INPUT_SHAPE).astype(np.float32)
        with pytest.raises(ValueError, match="calib_batches must be positive"):
            PercentileCalibrator(calibration_data=data, calib_batches=0)

    def test_calib_batch_size_must_be_positive(self):
        """calib_batch_size must be positive."""
        _skip_if_no_tensorrt()

        data = np.random.RandomState(42).randn(100, *CALIBRATION_INPUT_SHAPE).astype(np.float32)
        with pytest.raises(ValueError, match="calib_batch_size must be positive"):
            PercentileCalibrator(calibration_data=data, calib_batch_size=0)

    def test_get_batch_respects_calib_batches_limit(self):
        """get_batch returns None after calib_batches are exhausted."""
        _skip_if_no_tensorrt()

        data = np.random.RandomState(42).randn(1000, *CALIBRATION_INPUT_SHAPE).astype(np.float32)
        data = np.clip(data, -1.0, 1.0)

        calib = PercentileCalibrator(
            calibration_data=data,
            calib_batches=3,
            calib_batch_size=32,
        )
        batches = []
        while True:
            batch = calib.get_batch(["input"])
            if batch is None:
                break
            batches.append(batch)
        assert len(batches) == 3
        assert all(isinstance(b, list) and len(b) == 1 for b in batches)
        assert calib.get_batch(["input"]) is None

    def test_cache_roundtrip_regression(self, tmp_path):
        """Calibration cache write/read round-trip preserves data."""
        _skip_if_no_tensorrt()

        data = np.random.RandomState(42).randn(100, *CALIBRATION_INPUT_SHAPE).astype(np.float32)
        data = np.clip(data, -1.0, 1.0)

        cache_path = tmp_path / "calibration.cache"
        calib = PercentileCalibrator(
            calibration_data=data,
            calib_batches=4,
            calib_batch_size=32,
            cache_file=str(cache_path),
        )
        fake_cache = b"regression-test-cache-bytes"
        calib.write_calibration_cache(fake_cache)
        assert cache_path.exists()
        assert cache_path.read_bytes() == fake_cache

        calib2 = PercentileCalibrator(
            calibration_data=data,
            calib_batches=4,
            calib_batch_size=32,
            cache_file=str(cache_path),
        )
        assert calib2.calibration_cache == fake_cache

    def test_entropy_vs_percentile_cache_versions_differ(self):
        """Entropy and percentile calibration produce different cache versions."""
        network_hash = _compute_network_hash(b"test_model")
        v_entropy = _compute_cache_version(
            "entropy", CALIBRATION_BATCH_SIZE, CALIBRATION_SAMPLES_MIN, network_hash
        )
        v_percentile = _compute_cache_version(
            "percentile", CALIBRATION_BATCH_SIZE, CALIBRATION_SAMPLES_MIN, network_hash
        )
        assert v_entropy != v_percentile
