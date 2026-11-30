"""
AWS g5.xlarge (A10G, sm_86) specific TensorRT INT8 calibration test fixtures.

Validates:
- INT8 entropy calibrator (IInt8EntropyCalibrator2) on g5.xlarge
- Percentile calibrator (IInt8MinMaxCalibrator) on g5.xlarge
- Calibration cache round-trip with version checking
- Entropy vs Percentile 99.9 calibration comparison
- Calibration data: 1000+ samples, batch size 32+
- Cache version changes with method/batch_size/sample_count/network_hash

Per motion t_e7600ec1 consensus:
  - IInt8EntropyCalibrator2 is default
  - Percentile calibrator available via --calib_method
  - 1000+ samples, batch size 32+
  - Cache version check with network hash + calibration settings

GPU-only tests are gated behind @pytest.mark.requires_aws_g5 and skip
on CPU-only CI hosts.
"""

import json
import os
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

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# Try importing calibrators (may fail on hosts without tensorrt/pycuda)
# ---------------------------------------------------------------------------

try:
    from src.deployment.export_tensorrt import (
        INT8Calibrator,
        PercentileCalibrator,
        build_tensorrt_engine,
    )

    _CALIBRATORS_AVAILABLE = True
except (ImportError, RuntimeError, NameError):
    _CALIBRATORS_AVAILABLE = False

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_calibration_data(num_samples, seed=42):
    """Generate deterministic calibration data of shape (N, 1, 157, 40)."""
    rng = np.random.RandomState(seed)
    data = rng.randn(num_samples, *CALIBRATION_INPUT_SHAPE).astype(np.float32)
    return np.clip(data, -1.0, 1.0)


def _skip_if_no_gpu():
    """Skip if CUDA/TensorRT not available (CPU-only host)."""
    if not _is_cuda_available():
        pytest.skip("CUDA/TensorRT not available on this host")


def _skip_if_no_calibrators():
    """Skip if calibrator classes can't be imported."""
    if not _CALIBRATORS_AVAILABLE:
        pytest.skip("Calibrator classes not available (tensorrt/pycuda missing)")


def _has_real_tensorrt() -> bool:
    """Check if real TensorRT (not stub) is available.

    On CPU-only hosts, export_tensorrt.py imports successfully but provides
    stub classes that raise ImportError on instantiation. This function
    checks whether the real tensorrt module is importable.
    """
    try:
        import types

        import tensorrt as trt

        return isinstance(trt, types.ModuleType) and hasattr(trt, "Logger")
    except ImportError:
        return False


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def calib_data_1000():
    """1000 calibration samples (matches spec minimum)."""
    return _make_calibration_data(CALIBRATION_SAMPLES_MIN)


@pytest.fixture
def calib_data_500():
    """500 calibration samples (below minimum for boundary testing)."""
    return _make_calibration_data(500)


@pytest.fixture
def calib_cache_path(tmp_path):
    """Temporary calibration cache file path."""
    return tmp_path / "calibration.cache"


# ---------------------------------------------------------------------------
# Test classes
# ---------------------------------------------------------------------------


class TestAWSCalibrationDataRequirements:
    """Validate calibration data meets AWS g5.xlarge deployment requirements."""

    def test_minimum_1000_samples(self, calib_data_1000):
        """At least 1000 calibration samples per spec."""
        assert calib_data_1000.shape[0] >= CALIBRATION_SAMPLES_MIN

    def test_batch_size_32(self):
        """Calibration batch size is 32 per spec."""
        assert CALIBRATION_BATCH_SIZE >= 32

    def test_data_shape_4d(self, calib_data_1000):
        """Calibration data shape is (N, 1, 157, 40)."""
        data = calib_data_1000
        assert data.ndim == 4
        assert data.shape[1] == 1  # channel
        assert data.shape[2:] == CALIBRATION_INPUT_SHAPE[1:]

    def test_data_normalized(self, calib_data_1000):
        """Calibration data is normalized to [-1, 1] range."""
        assert calib_data_1000.min() >= -1.0
        assert calib_data_1000.max() <= 1.0


class TestAWSEntropyCalibrator:
    """Test IInt8EntropyCalibrator2 on AWS g5.xlarge (GPU only)."""

    @pytest.mark.requires_aws_g5
    def test_entropy_calibrator_init_on_aws(self, calib_data_1000, calib_cache_path):
        """Entropy calibrator initializes on g5.xlarge with real GPU memory."""
        _skip_if_no_gpu()
        _skip_if_no_calibrators()

        calib = INT8Calibrator(
            calibration_data=calib_data_1000,
            cache_file=str(calib_cache_path),
            batch_size=CALIBRATION_BATCH_SIZE,
        )
        assert calib.batch_size == CALIBRATION_BATCH_SIZE
        assert calib.num_samples == CALIBRATION_SAMPLES_MIN

    @pytest.mark.requires_aws_g5
    def test_entropy_calibrator_get_batch_on_aws(self, calib_data_1000, calib_cache_path):
        """get_batch returns device pointers on g5.xlarge."""
        _skip_if_no_gpu()
        _skip_if_no_calibrators()

        calib = INT8Calibrator(
            calibration_data=calib_data_1000,
            cache_file=str(calib_cache_path),
            batch_size=CALIBRATION_BATCH_SIZE,
        )

        batch = calib.get_batch(["input"])
        assert batch is not None
        assert len(batch) == 1
        assert isinstance(batch[0], int)  # device pointer

        # Exhaust all batches
        num_batches = CALIBRATION_SAMPLES_MIN // CALIBRATION_BATCH_SIZE
        for _ in range(num_batches - 1):
            batch = calib.get_batch(["input"])
            assert batch is not None

        # After exhaustion, returns None
        assert calib.get_batch(["input"]) is None

    @pytest.mark.requires_aws_g5
    def test_entropy_calibrator_cache_roundtrip_on_aws(self, calib_data_1000, calib_cache_path):
        """Calibration cache is written and can be re-read on g5.xlarge."""
        _skip_if_no_gpu()
        _skip_if_no_calibrators()

        calib1 = INT8Calibrator(
            calibration_data=calib_data_1000,
            cache_file=str(calib_cache_path),
            batch_size=CALIBRATION_BATCH_SIZE,
        )
        while calib1.get_batch(["input"]) is not None:
            pass

        assert calib_cache_path.exists()
        cache_data = calib_cache_path.read_bytes()
        assert len(cache_data) > 0

        # Re-create calibrator with same cache -> should load cache
        calib2 = INT8Calibrator(
            calibration_data=calib_data_1000,
            cache_file=str(calib_cache_path),
            batch_size=CALIBRATION_BATCH_SIZE,
        )
        assert calib2.calibration_cache == cache_data


class TestAWSPercentileCalibrator:
    """Test percentile calibrator (IInt8MinMaxCalibrator) on AWS g5.xlarge."""

    def test_percentile_calibrator_unit_without_gpu(self, calib_data_1000, calib_cache_path):
        """Unit tests for percentile calibrator that run without GPU.

        Skips if real TensorRT is not available (stub raises on instantiation).
        """
        if not _has_real_tensorrt():
            pytest.skip(
                "Real TensorRT not available - PercentileCalibrator stub raises on instantiation"
            )

        calib = PercentileCalibrator(
            calibration_data=calib_data_1000,
            cache_file=str(calib_cache_path),
            calib_batches=10,
            calib_batch_size=32,
            percentile=99.9,
        )
        assert calib.batch_size == 32
        assert calib.percentile == 99.9
        assert calib.calib_batches == 10
        assert calib._thresholds.shape == (1,)
        assert calib._thresholds[0] > 0

    def test_percentile_clip_bounds(self, calib_data_1000):
        """_apply_percentile_clip clamps values within +/- threshold."""
        if not _has_real_tensorrt():
            pytest.skip(
                "Real TensorRT not available - PercentileCalibrator stub raises on instantiation"
            )

        calib = PercentileCalibrator(
            calibration_data=calib_data_1000,
            calib_batches=10,
            calib_batch_size=32,
            percentile=99.9,
        )
        batch = calib_data_1000[:32]
        clipped = calib._apply_percentile_clip(batch)
        thresholds = calib._thresholds.reshape(1, -1, 1, 1)
        assert np.all(clipped >= -thresholds)
        assert np.all(clipped <= thresholds)
        assert clipped.dtype == np.float32

    def test_percentile_100_equals_max_abs(self):
        """percentile=100 should equal max(|data|) per channel."""
        if not _has_real_tensorrt():
            pytest.skip(
                "Real TensorRT not available - PercentileCalibrator stub raises on instantiation"
            )

        data = _make_calibration_data(100)
        abs_max = np.max(np.abs(data), axis=(0, 2, 3))
        calib = PercentileCalibrator(
            calibration_data=data, percentile=100.0, calib_batches=4, calib_batch_size=32
        )
        np.testing.assert_allclose(calib._thresholds, abs_max, rtol=1e-5)

    def test_percentile_invalid_raises(self):
        """Invalid percentile values raise ValueError."""
        if not _has_real_tensorrt():
            pytest.skip(
                "Real TensorRT not available - PercentileCalibrator stub raises on instantiation"
            )

        data = _make_calibration_data(100)
        with pytest.raises(ValueError, match="percentile must be in"):
            PercentileCalibrator(calibration_data=data, percentile=0.0)
        with pytest.raises(ValueError, match="percentile must be in"):
            PercentileCalibrator(calibration_data=data, percentile=100.1)

    @pytest.mark.requires_aws_g5
    def test_percentile_calibrator_init_on_aws(self, calib_data_1000, calib_cache_path):
        """Percentile calibrator initializes on g5.xlarge with real GPU."""
        _skip_if_no_gpu()
        _skip_if_no_calibrators()

        calib = PercentileCalibrator(
            calibration_data=calib_data_1000,
            cache_file=str(calib_cache_path),
            calib_batches=32,
            calib_batch_size=32,
            percentile=99.9,
        )
        assert calib.calib_batches == 32
        assert calib.batch_size == 32
        assert calib.percentile == 99.9

    @pytest.mark.requires_aws_g5
    def test_percentile_get_batch_applies_clipping_on_aws(self, calib_data_1000, calib_cache_path):
        """get_batch applies percentile clipping before device copy on g5.xlarge."""
        _skip_if_no_gpu()
        _skip_if_no_calibrators()

        calib = PercentileCalibrator(
            calibration_data=calib_data_1000,
            cache_file=str(calib_cache_path),
            calib_batches=2,
            calib_batch_size=32,
            percentile=50.0,  # aggressive clipping
        )
        batch1 = calib.get_batch(["input"])
        assert batch1 is not None
        batch2 = calib.get_batch(["input"])
        assert batch2 is not None
        assert calib.get_batch(["input"]) is None  # calib_batches exhausted


class TestAWSInt8CalibrationComparison:
    """Test INT8 entropy vs percentile calibration comparison on AWS g5.xlarge.

    Per motion consensus: both calibration methods should produce valid
    INT8 engines. The outputs should be within 1% top-1 agreement with FP32.
    """

    def test_entropy_vs_percentile_cache_versions_differ(self):
        """Different calibration methods produce different cache versions."""
        network_hash = _compute_network_hash(b"test_model")
        v_entropy = _compute_cache_version(
            "entropy", CALIBRATION_BATCH_SIZE, CALIBRATION_SAMPLES_MIN, network_hash
        )
        v_percentile = _compute_cache_version(
            "percentile", CALIBRATION_BATCH_SIZE, CALIBRATION_SAMPLES_MIN, network_hash
        )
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

    @pytest.mark.requires_aws_g5
    def test_int8_entropy_vs_percentile_agreement_on_aws(self):
        """INT8 entropy and percentile engines agree within 1% on g5.xlarge.

        Both calibration methods produce engines whose top-1 predictions
        match FP32 within 1% tolerance.
        """
        _skip_if_no_gpu()
        _skip_if_no_calibrators()

        # Build FP32 engine as reference
        import torch
        import torch.nn as nn

        class ToyCNN(nn.Module):
            def __init__(self, num_classes=3):
                super().__init__()
                self.features = nn.Sequential(
                    nn.Conv2d(1, 8, kernel_size=3, stride=1, padding=1),
                    nn.ReLU(),
                    nn.AdaptiveAvgPool2d((1, 1)),
                )
                self.classifier = nn.Linear(8, num_classes)

            def forward(self, x):
                x = self.features(x)
                x = x.flatten(1)
                return self.classifier(x)

        model = ToyCNN().eval()
        dummy_input = torch.randn(1, 1, 157, 40)

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            onnx_path = td / "toy_cnn.onnx"
            torch.onnx.export(
                model,
                dummy_input,
                str(onnx_path),
                opset_version=11,
                input_names=["input"],
                output_names=["output"],
            )

            # Build FP32 engine
            fp32_engine = td / "toy_fp32.engine"
            ok = build_tensorrt_engine(
                str(onnx_path),
                str(fp32_engine),
                fp16_mode=False,
                int8_mode=False,
            )
            assert ok, "FP32 engine build failed"

            # Build INT8 entropy engine
            entropy_engine = td / "toy_int8_entropy.engine"
            calib_data = _make_calibration_data(1024)
            ok = build_tensorrt_engine(
                str(onnx_path),
                str(entropy_engine),
                fp16_mode=False,
                int8_mode=True,
                calibration_data=calib_data,
                calib_method="entropy",
                calib_batches=32,
                calib_batch_size=32,
            )
            assert ok, "INT8 entropy engine build failed"

            # Build INT8 percentile engine
            pct_engine = td / "toy_int8_percentile.engine"
            ok = build_tensorrt_engine(
                str(onnx_path),
                str(pct_engine),
                fp16_mode=False,
                int8_mode=True,
                calibration_data=calib_data,
                calib_method="percentile",
                calib_percentile=99.9,
                calib_batches=32,
                calib_batch_size=32,
            )
            assert ok, "INT8 percentile engine build failed"

            # Run inference with all three engines
            import pycuda.autoinit
            import pycuda.driver as cuda
            import tensorrt as trt

            def _infer(engine_path, input_np):
                TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
                runtime = trt.Runtime(TRT_LOGGER)
                with open(engine_path, "rb") as f:
                    engine = runtime.deserialize_cuda_engine(f.read())
                context = engine.create_execution_context()
                d_input = cuda.mem_alloc(input_np.nbytes)
                output_shape = list(engine.get_binding_shape(1))
                output_shape[0] = input_np.shape[0]
                d_output = cuda.mem_alloc(int(np.prod(output_shape)) * 4)
                cuda.memcpy_htod(d_input, input_np)
                bindings = [int(d_input), int(d_output)]
                context.execute_v2(bindings)
                output = np.empty(output_shape, dtype=np.float32)
                cuda.memcpy_dtoh(output, d_output)
                return output

            test_input = np.random.randn(4, 1, 157, 40).astype(np.float32)
            fp32_out = _infer(fp32_engine, test_input)
            entropy_out = _infer(entropy_engine, test_input)
            pct_out = _infer(pct_engine, test_input)

            fp32_pred = np.argmax(fp32_out, axis=1)
            entropy_pred = np.argmax(entropy_out, axis=1)
            pct_pred = np.argmax(pct_out, axis=1)

            entropy_agreement = np.mean(fp32_pred == entropy_pred)
            pct_agreement = np.mean(fp32_pred == pct_pred)

            assert entropy_agreement >= 0.99, (
                f"INT8 entropy predictions deviate from FP32: "
                f"top-1 agreement {entropy_agreement:.2%} (required >= 99%)"
            )
            assert pct_agreement >= 0.99, (
                f"INT8 percentile predictions deviate from FP32: "
                f"top-1 agreement {pct_agreement:.2%} (required >= 99%)"
            )


class TestAWSCacheVersioning:
    """Test calibration cache versioning on AWS g5.xlarge."""

    def test_cache_version_format(self):
        """Cache version string contains all required components."""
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

    def test_cache_invalidation_on_parameter_change(self, tmp_path):
        """Cache is invalidated when calibration parameters change."""
        network_hash = _compute_network_hash(b"test_model")

        v1 = _compute_cache_version("entropy", 32, 1000, network_hash)
        v2 = _compute_cache_version("entropy", 64, 1000, network_hash)

        cache_file = tmp_path / "test.cache"
        cache_file.write_text(json.dumps({"version": v1}))

        cached = json.loads(cache_file.read_text())
        assert cached["version"] == v1
        assert cached["version"] != v2  # Would trigger rebuild


# ---------------------------------------------------------------------------
# Pytest markers
# ---------------------------------------------------------------------------


def pytest_configure(config):
    """Register AWS-specific skip markers."""
    config.addinivalue_line(
        "markers",
        "requires_aws_g5: skip if not running on AWS g5.xlarge (A10G, sm_86)",
    )


def pytest_collection_modifyitems(config, items):
    """Auto-skip AWS g5 tests when not on AWS g5.xlarge."""
    import os

    def _is_aws_g5():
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
        return False

    requires_aws = pytest.mark.skip(reason="Not running on AWS g5.xlarge (A10G, sm_86)")
    for item in items:
        if item.get_closest_marker("requires_aws_g5") and not _is_aws_g5():
            item.add_marker(requires_aws)
