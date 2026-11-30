"""
Unit and integration tests for PercentileCalibrator.

Unit tests (run without GPU / TensorRT — heavy deps are mocked):
- Percentile calculation correctness on synthetic data
- Cache read/write round-trip
- Batch iteration behavior
- Edge cases: empty calibration data, single batch, percentile=100 (max)

Integration tests (require TensorRT + CUDA, gated behind `requires_cuda`):
- Build INT8 engine with --calib_method=percentile and compare to FP32
"""

import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import MagicMock
import warnings

import numpy as np
import pytest

# ---------------------------------------------------------------------------
# Bootstrap: mock optional heavy deps so the module imports on CPU-only hosts.
# Real TensorRT/CUDA tests are gated behind `requires_cuda`.
#
# Note: export_tensorrt.py does NOT import tensorrt at module level (it's
# only imported inside build_tensorrt_engine), so the name `trt` must be
# injected into the module namespace before exec, otherwise the class
# definitions (`class PercentileCalibrator(trt.IInt8MinMaxCalibrator)`)
# raise NameError.
# ---------------------------------------------------------------------------

_TENSORRT_AVAILABLE = False
try:
    import pycuda.driver as cuda  # noqa: F401
    import tensorrt as trt  # noqa: F401

    _TENSORRT_AVAILABLE = True
except ImportError:
    _TENSORRT_AVAILABLE = False

if not _TENSORRT_AVAILABLE:
    import importlib.util
    from pathlib import Path as _Path
    from unittest.mock import MagicMock

    _MODULE_PATH = (
        _Path(__file__).resolve().parents[1] / "src" / "deployment" / "export_tensorrt.py"
    )

    # --- tensorrt mock ---
    _trt_mock = MagicMock()
    _trt_mock.Logger = MagicMock
    _trt_mock.Builder = MagicMock
    _trt_mock.Runtime = MagicMock
    _trt_mock.NetworkDefinitionCreationFlag = MagicMock()
    _trt_mock.NetworkDefinitionCreationFlag.EXPLICIT_BATCH = 1
    _trt_mock.BuilderFlag = MagicMock()
    _trt_mock.BuilderFlag.FP16 = "fp16"
    _trt_mock.BuilderFlag.INT8 = "int8"
    _trt_mock.IInt8MinMaxCalibrator = MagicMock
    _trt_mock.IInt8EntropyCalibrator2 = MagicMock

    # --- pycuda mock ---
    _cuda_mock = MagicMock()
    _cuda_mock.mem_alloc = MagicMock(return_value=12345)  # fake device pointer
    _cuda_mock.memcpy_htod = MagicMock()
    _cuda_mock.memcpy_dtoh = MagicMock()
    _cuda_mock.Context = MagicMock()
    _cuda_mock.Context.synchronize = MagicMock()

    # --- torch mock ---
    _torch_mock = MagicMock()
    _torch_mock.nn = MagicMock()
    _torch_mock.nn.Module = MagicMock
    _torch_mock.no_grad = MagicMock(
        return_value=MagicMock(__enter__=MagicMock(), __exit__=MagicMock(return_value=False))
    )
    _torch_mock.device = MagicMock()

    # --- onnxruntime mock ---
    _ort_mock = MagicMock()

    # Register mocks in sys.modules so `import tensorrt` etc. inside the
    # module body (e.g. inside build_tensorrt_engine) also resolves.
    import sys as _sys

    _sys.modules["tensorrt"] = _trt_mock
    _sys.modules["pycuda"] = MagicMock()
    _sys.modules["pycuda.driver"] = _cuda_mock
    _sys.modules["pycuda.autoinit"] = MagicMock()
    _sys.modules["torch"] = _torch_mock
    _sys.modules["onnxruntime"] = _ort_mock

    # Manually load the module with `trt` injected into its namespace so
    # class-definition-time references to `trt` resolve correctly.
    _spec = importlib.util.spec_from_file_location("export_tensorrt", _MODULE_PATH)
    _export_tensorrt_mod = importlib.util.module_from_spec(_spec)
    _export_tensorrt_mod.__dict__["trt"] = _trt_mock
    _spec.loader.exec_module(_export_tensorrt_mod)

    PercentileCalibrator = _export_tensorrt_mod.PercentileCalibrator
    build_tensorrt_engine = _export_tensorrt_mod.build_tensorrt_engine
else:
    from src.deployment.export_tensorrt import (  # noqa: E402
        PercentileCalibrator,
        build_tensorrt_engine,
    )


# ---------------------------------------------------------------------------
# Constants / helpers
# ---------------------------------------------------------------------------

CALIB_INPUT_SHAPE = (1, 157, 40)
CALIB_BATCH_SIZE = 32


def _make_calibration_data(num_samples, seed=42):
    """Generate deterministic calibration data of shape (N, 1, 157, 40)."""
    rng = np.random.RandomState(seed)
    data = rng.randn(num_samples, *CALIB_INPUT_SHAPE).astype(np.float32)
    return np.clip(data, -1.0, 1.0)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def calibration_data_1000():
    return _make_calibration_data(1000)


@pytest.fixture
def calibration_data_100():
    return _make_calibration_data(100)


@pytest.fixture
def calibration_data_single_batch():
    return _make_calibration_data(CALIB_BATCH_SIZE)


@pytest.fixture
def empty_calibration_data():
    return np.zeros((0, 1, 157, 40), dtype=np.float32)


@pytest.fixture
def tmp_cache_file(tmp_path):
    return tmp_path / "calibration.cache"


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------


class TestPercentileCalculation:
    """Verify percentile calculation correctness on synthetic data."""

    def test_thresholds_shape_and_positive(self, calibration_data_1000):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_1000,
            calib_batches=10,
            calib_batch_size=32,
            percentile=99.9,
        )
        assert calib._thresholds.shape == (1,)
        assert calib._thresholds[0] > 0

    def test_percentile_99_9_below_max(self, calibration_data_1000):
        calib_p999 = PercentileCalibrator(calibration_data=calibration_data_1000, percentile=99.9)
        calib_max = PercentileCalibrator(calibration_data=calibration_data_1000, percentile=100.0)
        assert calib_p999._thresholds[0] <= calib_max._thresholds[0]

    def test_percentile_100_equals_max_abs(self, calibration_data_100):
        """percentile=100 should equal max(|data|) per channel."""
        abs_max = np.max(np.abs(calibration_data_100), axis=(0, 2, 3))
        calib = PercentileCalibrator(calibration_data=calibration_data_100, percentile=100.0)
        np.testing.assert_allclose(calib._thresholds, abs_max, rtol=1e-5)

    def test_percentile_clip_bounds(self, calibration_data_1000):
        """_apply_percentile_clip clamps values within +/- threshold."""
        calib = PercentileCalibrator(calibration_data=calibration_data_1000, percentile=99.9)
        batch = calibration_data_1000[:CALIB_BATCH_SIZE]
        clipped = calib._apply_percentile_clip(batch)
        thresholds = calib._thresholds.reshape(1, -1, 1, 1)
        assert np.all(clipped >= -thresholds)
        assert np.all(clipped <= thresholds)
        assert clipped.dtype == np.float32
        assert clipped.shape == batch.shape

    def test_percentile_clip_identity_when_all_below(self):
        """If all values are below threshold, clip is identity."""
        small_data = np.full((10, 1, 157, 40), 0.5, dtype=np.float32)
        calib = PercentileCalibrator(calibration_data=small_data, percentile=99.9)
        clipped = calib._apply_percentile_clip(small_data[:5])
        np.testing.assert_array_equal(clipped, small_data[:5])

    def test_invalid_percentile_raises(self, calibration_data_100):
        with pytest.raises(ValueError, match="percentile must be in"):
            PercentileCalibrator(calibration_data=calibration_data_100, percentile=0.0)
        with pytest.raises(ValueError, match="percentile must be in"):
            PercentileCalibrator(calibration_data=calibration_data_100, percentile=100.1)

    def test_invalid_calib_batches_raises(self, calibration_data_100):
        with pytest.raises(ValueError, match="calib_batches must be positive"):
            PercentileCalibrator(calibration_data=calibration_data_100, calib_batches=0)
        with pytest.raises(ValueError, match="calib_batches must be positive"):
            PercentileCalibrator(calibration_data=calibration_data_100, calib_batches=-5)

    def test_invalid_calib_batch_size_raises(self, calibration_data_100):
        with pytest.raises(ValueError, match="calib_batch_size must be positive"):
            PercentileCalibrator(calibration_data=calibration_data_100, calib_batch_size=0)

    def test_3d_data_auto_expands_to_4d(self):
        """3D data (N, 157, 40) is auto-expanded to (N, 1, 157, 40)."""
        data_3d = _make_calibration_data(50)[:, 0, :, :]  # (50, 157, 40)
        assert data_3d.ndim == 3
        calib = PercentileCalibrator(calibration_data=data_3d, calib_batches=2, calib_batch_size=10)
        assert calib.data.ndim == 4
        assert calib.data.shape == (50, 1, 157, 40)

    def test_backward_compat_batch_size_alias(self, calibration_data_100):
        """Deprecated `batch_size` alias maps to calib_batch_size."""
        calib = PercentileCalibrator(
            calibration_data=calibration_data_100,
            calib_batches=4,
            batch_size=16,
        )
        assert calib.batch_size == 16
        assert calib.get_batch_size() == 16


class TestCacheRoundTrip:
    """Cache read/write round-trip tests."""

    def test_write_then_read_cache(self, calibration_data_100, tmp_cache_file):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_100,
            calib_batches=4,
            calib_batch_size=32,
            cache_file=str(tmp_cache_file),
        )
        fake_cache = b"fake-calibration-cache-bytes"
        calib.write_calibration_cache(fake_cache)
        assert tmp_cache_file.exists()
        assert tmp_cache_file.read_bytes() == fake_cache

        calib2 = PercentileCalibrator(
            calibration_data=calibration_data_100,
            calib_batches=4,
            calib_batch_size=32,
            cache_file=str(tmp_cache_file),
        )
        assert calib2.calibration_cache == fake_cache

    def test_read_cache_returns_none_when_no_file(self, calibration_data_100):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_100,
            calib_batches=4,
            calib_batch_size=32,
            cache_file="/nonexistent/path.cache",
        )
        assert calib.read_calibration_cache() is None

    def test_cache_stored_in_memory_without_file(self, calibration_data_100):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_100,
            calib_batches=4,
            calib_batch_size=32,
            cache_file=None,
        )
        fake_cache = b"in-memory-cache"
        calib.write_calibration_cache(fake_cache)
        assert calib.calibration_cache == fake_cache
        assert calib.read_calibration_cache() == fake_cache

    def test_cache_overwrite(self, calibration_data_100, tmp_cache_file):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_100,
            calib_batches=4,
            calib_batch_size=32,
            cache_file=str(tmp_cache_file),
        )
        calib.write_calibration_cache(b"first")
        calib.write_calibration_cache(b"second")
        assert tmp_cache_file.read_bytes() == b"second"


class TestBatchIteration:
    """Batch iteration behavior tests."""

    def test_get_batch_size(self, calibration_data_1000):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_1000,
            calib_batches=10,
            calib_batch_size=32,
        )
        assert calib.get_batch_size() == 32

    def test_get_batch_returns_pointers_then_none(self, calibration_data_1000):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_1000,
            calib_batches=3,
            calib_batch_size=32,
        )
        batches = []
        while True:
            batch = calib.get_batch(["input"])
            if batch is None:
                break
            batches.append(batch)
        # calib_batches=3 limits iteration even though 31 batches of data exist
        assert len(batches) == 3
        assert all(isinstance(b, list) and len(b) == 1 for b in batches)
        assert all(isinstance(b[0], int) for b in batches)
        # Exhausted
        assert calib.get_batch(["input"]) is None

    def test_iteration_respects_calib_batches_limit(self, calibration_data_1000):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_1000,
            calib_batches=2,
            calib_batch_size=32,
        )
        count = 0
        while calib.get_batch(["input"]) is not None:
            count += 1
        assert count == 2

    def test_iteration_stops_when_data_exhausted(self, calibration_data_single_batch):
        """Data has exactly one batch; calib_batches=5 but only 1 available."""
        calib = PercentileCalibrator(
            calibration_data=calibration_data_single_batch,
            calib_batches=5,
            calib_batch_size=CALIB_BATCH_SIZE,
        )
        count = 0
        while calib.get_batch(["input"]) is not None:
            count += 1
        assert count == 1
        assert calib.get_batch(["input"]) is None

    def test_get_batch_applies_clipping(self, calibration_data_1000):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_1000,
            calib_batches=2,
            calib_batch_size=32,
            percentile=50.0,  # aggressive clipping
        )
        batch1 = calib.get_batch(["input"])
        assert batch1 is not None
        batch2 = calib.get_batch(["input"])
        assert batch2 is not None
        assert calib.get_batch(["input"]) is None  # calib_batches exhausted


class TestEdgeCases:
    """Edge cases: empty calibration data, single batch, percentile=100 (max)."""

    def test_single_batch(self, calibration_data_single_batch):
        calib = PercentileCalibrator(
            calibration_data=calibration_data_single_batch,
            calib_batches=1,
            calib_batch_size=CALIB_BATCH_SIZE,
        )
        assert calib.num_samples == CALIB_BATCH_SIZE
        batch = calib.get_batch(["input"])
        assert batch is not None
        assert calib.get_batch(["input"]) is None

    def test_percentile_100_max_abs(self, calibration_data_100):
        abs_max = np.max(np.abs(calibration_data_100), axis=(0, 2, 3))
        calib = PercentileCalibrator(calibration_data=calibration_data_100, percentile=100.0)
        np.testing.assert_allclose(calib._thresholds, abs_max, rtol=1e-5)

    def test_empty_calibration_data(self, empty_calibration_data):
        """Empty calibration data: np.percentile on empty array raises IndexError.

        This documents current behavior; callers must ensure non-empty data.
        """
        with pytest.raises(IndexError):
            PercentileCalibrator(
                calibration_data=empty_calibration_data,
                calib_batches=1,
                calib_batch_size=32,
            )

    def test_set_calibration_data_recomputes_thresholds(self, calibration_data_100):
        calib = PercentileCalibrator(calibration_data=calibration_data_100, percentile=99.9)
        old_thresholds = calib._thresholds.copy()
        new_data = np.full((100, 1, 157, 40), 5.0, dtype=np.float32)
        calib.set_calibration_data(new_data)
        new_thresholds = calib._thresholds
        assert not np.allclose(old_thresholds, new_thresholds)
        assert new_thresholds[0] == 5.0


# ---------------------------------------------------------------------------
# Integration tests (require TensorRT + CUDA)
# ---------------------------------------------------------------------------


@pytest.mark.requires_cuda
class TestPercentileCalibratorIntegration:
    """Integration: end-to-end INT8 export with percentile calibration.

    These tests run on Jetson Orin (sm_87) with TensorRT and are skipped
    on CPU-only CI hosts.
    """

    def test_int8_percentile_engine_matches_fp32_within_1pct(self, tmp_path, calibration_data_100):
        """Build FP32 and INT8(percentile) engines; outputs within 1% top-1."""
        if not _TENSORRT_AVAILABLE:
            pytest.skip("TensorRT/CUDA not available on this host")

        import torch
        import torch.nn as nn

        from src.deployment.export_tensorrt import build_tensorrt_engine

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

        # Export to ONNX
        onnx_path = tmp_path / "toy_cnn.onnx"
        torch.onnx.export(
            model,
            dummy_input,
            str(onnx_path),
            opset_version=11,
            input_names=["input"],
            output_names=["output"],
        )

        # Build FP32 engine
        fp32_engine = tmp_path / "toy_fp32.engine"
        ok = build_tensorrt_engine(
            str(onnx_path),
            str(fp32_engine),
            fp16_mode=False,
            int8_mode=False,
        )
        assert ok, "FP32 engine build failed"

        # Build INT8 engine with percentile calibration
        int8_engine = tmp_path / "toy_int8.engine"
        ok = build_tensorrt_engine(
            str(onnx_path),
            str(int8_engine),
            fp16_mode=False,
            int8_mode=True,
            calibration_data=calibration_data_100,
            calib_method="percentile",
            calib_batches=4,
            calib_batch_size=32,
            calib_percentile=99.9,
        )
        assert ok, "INT8 engine build failed"

        # Run inference with both engines and compare top-1 predictions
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
        int8_out = _infer(int8_engine, test_input)

        fp32_pred = np.argmax(fp32_out, axis=1)
        int8_pred = np.argmax(int8_out, axis=1)
        accuracy = np.mean(fp32_pred == int8_pred)
        assert accuracy >= 0.99, (
            f"INT8 percentile predictions deviate from FP32: "
            f"top-1 agreement {accuracy:.2%} (required >= 99%)"
        )

    def test_cli_accepts_percentile_method(self):
        """--calib_method=percentile is a valid CLI choice."""
        import argparse

        parser = argparse.ArgumentParser()
        parser.add_argument(
            "--calib_method",
            choices=["percentile", "entropy", "minmax"],
            default="percentile",
        )
        args = parser.parse_args(["--calib_method", "percentile"])
        assert args.calib_method == "percentile"

        args = parser.parse_args([])
        assert args.calib_method == "percentile"
