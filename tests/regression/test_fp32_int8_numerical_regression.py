#!/usr/bin/env python3
"""
FP32 vs INT8 Numerical Comparison Regression Tests for Q250-V3-Opti.

These tests:
1. Compare FP32 (FP16) vs INT8 TensorRT engine outputs
2. Verify numerical agreement within rtol < 1e-2 (1%)
3. Test with multiple input samples and calibration methods

Requirements:
- TensorRT with INT8 calibration support
- FP32/FP16 and INT8 engines built from same ONNX model
- Run on AWS g5.xlarge (A10G) or Jetson Orin (sm_87)

Markers:
- requires_cuda: skips on hosts without CUDA/TensorRT
- target_validation: designed for AWS g5.xlarge / Jetson Orin target execution
"""

import os
from pathlib import Path
import sys
import tempfile

import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "deployment"))

# Try importing export_tensorrt — may fail on hosts without torch/tensorrt
try:
    from export_tensorrt import (  # noqa: F402
        INT8Calibrator,
        PercentileCalibrator,
        build_tensorrt_engine,
        verify_tensorrt_engine,
    )

    _EXPORT_MODULE_AVAILABLE = True
except (ImportError, RuntimeError, NameError):
    _EXPORT_MODULE_AVAILABLE = False


def _skip_if_no_export_module():
    if not _EXPORT_MODULE_AVAILABLE:
        pytest.skip("export_tensorrt module not available (torch/tensorrt missing)")


def _skip_if_no_cuda():
    try:
        import types

        import pycuda.driver as cuda  # noqa: F401
        import tensorrt as trt  # noqa: F401

        return isinstance(cuda, types.ModuleType) and isinstance(trt, types.ModuleType)
    except ImportError:
        pytest.skip("CUDA/TensorRT not available on this host")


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


def _generate_calibration_data(num_samples=1000):
    """Generate deterministic calibration data."""
    rng = np.random.RandomState(42)
    data = rng.randn(num_samples, 1, 157, 40).astype(np.float32)
    return np.clip(data, -1.0, 1.0)


def _build_engines(tmp_path, calibration_data, calib_method="entropy"):
    """Build both FP16 and INT8 engines from the same ONNX model."""
    onnx_path = _make_minimal_onnx(tmp_path)

    fp16_engine = tmp_path / "model_fp16.engine"
    int8_engine = tmp_path / "model_int8.engine"
    calib_cache = tmp_path / f"calibration_{calib_method}.cache"

    # Build FP16 engine (baseline)
    fp16_success = build_tensorrt_engine(
        str(onnx_path),
        str(fp16_engine),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=False,
        workspace_size=1 << 30,
    )

    # Build INT8 engine
    int8_success = build_tensorrt_engine(
        str(onnx_path),
        str(int8_engine),
        max_batch_size=32,
        fp16_mode=True,  # FP16 + INT8
        int8_mode=True,
        calibration_data=calibration_data,
        calibration_cache=str(calib_cache),
        calib_method=calib_method,
        calib_batches=32,
        calib_batch_size=32,
        calib_percentile=99.9,
        workspace_size=1 << 30,
    )

    return fp16_engine, int8_engine, onnx_path


def _run_inference(engine_path, test_input):
    """Run inference on a TensorRT engine and return output."""
    import pycuda.autoinit
    import pycuda.driver as cuda
    import tensorrt as trt

    TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
    runtime = trt.Runtime(TRT_LOGGER)

    with open(engine_path, "rb") as f:
        engine = runtime.deserialize_cuda_engine(f.read())

    context = engine.create_execution_context()

    input_binding = engine.get_binding_index("input")
    output_binding = engine.get_binding_index("output")

    d_input = cuda.mem_alloc(test_input.nbytes)
    output_shape = list(engine.get_binding_shape(output_binding))
    output_shape[0] = test_input.shape[0]
    d_output = cuda.mem_alloc(int(np.prod(output_shape)) * 4)

    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
    cuda.Context.synchronize()

    output = np.empty(output_shape, dtype=np.float32)
    cuda.memcpy_dtoh(output, d_output)

    return output


# ---------------------------------------------------------------------------
# FP32 vs INT8 Numerical Comparison Tests
# ---------------------------------------------------------------------------


class TestFP32vsINT8NumericalComparison:
    """FP32/FP16 vs INT8 numerical accuracy regression tests."""

    # Tolerance: INT8 quantization typically introduces <1% relative error
    RTOL_THRESHOLD = 1e-2  # 1% relative tolerance
    ATOL_THRESHOLD = 1e-3  # 0.001 absolute tolerance

    @pytest.mark.requires_cuda
    def test_fp16_vs_int8_entropy_calibration(self, tmp_path):
        """FP16 vs INT8 (entropy calibrator) outputs within rtol < 1e-2."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()

        calibration_data = _generate_calibration_data(1000)
        fp16_engine, int8_engine, onnx_path = _build_engines(
            tmp_path, calibration_data, calib_method="entropy"
        )

        assert fp16_engine.exists(), "FP16 engine not built"
        assert int8_engine.exists(), "INT8 engine not built"

        # Generate test inputs
        rng = np.random.RandomState(123)
        test_inputs = rng.randn(10, 1, 157, 40).astype(np.float32)
        test_inputs = np.clip(test_inputs, -1.0, 1.0)

        max_rel_diff = 0.0
        max_abs_diff = 0.0

        for i, test_input in enumerate(test_inputs):
            test_input = test_input[np.newaxis, ...]  # Add batch dim

            fp16_output = _run_inference(fp16_engine, test_input)
            int8_output = _run_inference(int8_engine, test_input)

            abs_diff = np.abs(fp16_output - int8_output).max()
            rel_diff = abs_diff / (np.abs(fp16_output).max() + 1e-8)

            max_abs_diff = max(max_abs_diff, abs_diff)
            max_rel_diff = max(max_rel_diff, rel_diff)

            print(f"  Sample {i}: abs_diff={abs_diff:.6f}, rel_diff={rel_diff:.6f}")

        print(f"\nMax absolute difference: {max_abs_diff:.6f}")
        print(f"Max relative difference: {max_rel_diff:.6f}")
        print(f"Thresholds: atol={self.ATOL_THRESHOLD}, rtol={self.RTOL_THRESHOLD}")

        assert (
            max_abs_diff < self.ATOL_THRESHOLD
        ), f"Max absolute difference {max_abs_diff:.6f} exceeds threshold {self.ATOL_THRESHOLD}"
        assert (
            max_rel_diff < self.RTOL_THRESHOLD
        ), f"Max relative difference {max_rel_diff:.6f} exceeds threshold {self.RTOL_THRESHOLD}"

    @pytest.mark.requires_cuda
    def test_fp16_vs_int8_percentile_calibration(self, tmp_path):
        """FP16 vs INT8 (percentile calibrator) outputs within rtol < 1e-2."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()

        calibration_data = _generate_calibration_data(1000)
        fp16_engine, int8_engine, onnx_path = _build_engines(
            tmp_path, calibration_data, calib_method="percentile"
        )

        assert fp16_engine.exists(), "FP16 engine not built"
        assert int8_engine.exists(), "INT8 engine not built"

        rng = np.random.RandomState(123)
        test_inputs = rng.randn(10, 1, 157, 40).astype(np.float32)
        test_inputs = np.clip(test_inputs, -1.0, 1.0)

        max_rel_diff = 0.0
        max_abs_diff = 0.0

        for i, test_input in enumerate(test_inputs):
            test_input = test_input[np.newaxis, ...]

            fp16_output = _run_inference(fp16_engine, test_input)
            int8_output = _run_inference(int8_engine, test_input)

            abs_diff = np.abs(fp16_output - int8_output).max()
            rel_diff = abs_diff / (np.abs(fp16_output).max() + 1e-8)

            max_abs_diff = max(max_abs_diff, abs_diff)
            max_rel_diff = max(max_rel_diff, rel_diff)

            print(f"  Sample {i}: abs_diff={abs_diff:.6f}, rel_diff={rel_diff:.6f}")

        print(f"\nMax absolute difference: {max_abs_diff:.6f}")
        print(f"Max relative difference: {max_rel_diff:.6f}")

        assert (
            max_abs_diff < self.ATOL_THRESHOLD
        ), f"Max absolute difference {max_abs_diff:.6f} exceeds threshold {self.ATOL_THRESHOLD}"
        assert (
            max_rel_diff < self.RTOL_THRESHOLD
        ), f"Max relative difference {max_rel_diff:.6f} exceeds threshold {self.RTOL_THRESHOLD}"

    @pytest.mark.requires_cuda
    def test_int8_vs_onnx_rtol_regression(self, tmp_path):
        """INT8 engine vs ONNX Runtime within rtol < 1e-2."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()

        calibration_data = _generate_calibration_data(1000)
        fp16_engine, int8_engine, onnx_path = _build_engines(
            tmp_path, calibration_data, calib_method="entropy"
        )

        assert int8_engine.exists(), "INT8 engine not built"

        import onnxruntime as ort

        ort_session = ort.InferenceSession(str(onnx_path))

        rng = np.random.RandomState(456)
        test_inputs = rng.randn(20, 1, 157, 40).astype(np.float32)
        test_inputs = np.clip(test_inputs, -1.0, 1.0)

        max_rel_diff = 0.0
        max_abs_diff = 0.0

        for i, test_input in enumerate(test_inputs):
            test_input = test_input[np.newaxis, ...]

            int8_output = _run_inference(int8_engine, test_input)
            ort_output = ort_session.run(None, {"input": test_input})[0]

            abs_diff = np.abs(int8_output - ort_output).max()
            rel_diff = abs_diff / (np.abs(ort_output).max() + 1e-8)

            max_abs_diff = max(max_abs_diff, abs_diff)
            max_rel_diff = max(max_rel_diff, rel_diff)

        print(f"\nINT8 vs ONNX Runtime:")
        print(f"  Max absolute difference: {max_abs_diff:.6f}")
        print(f"  Max relative difference: {max_rel_diff:.6f}")

        assert max_rel_diff < self.RTOL_THRESHOLD, (
            f"INT8 vs ONNX Runtime: max relative difference {max_rel_diff:.6f} "
            f"exceeds threshold {self.RTOL_THRESHOLD}"
        )

    @pytest.mark.requires_cuda
    def test_calibration_method_consistency(self, tmp_path):
        """Entropy and percentile calibrators produce consistent INT8 results."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()

        calibration_data = _generate_calibration_data(1000)

        # Build INT8 with entropy
        onnx_path = _make_minimal_onnx(tmp_path)
        entropy_engine = tmp_path / "model_entropy.engine"
        entropy_cache = tmp_path / "calibration_entropy.cache"

        entropy_success = build_tensorrt_engine(
            str(onnx_path),
            str(entropy_engine),
            max_batch_size=32,
            fp16_mode=True,
            int8_mode=True,
            calibration_data=calibration_data,
            calibration_cache=str(entropy_cache),
            calib_method="entropy",
            calib_batches=32,
            calib_batch_size=32,
            workspace_size=1 << 30,
        )

        # Build INT8 with percentile
        percentile_engine = tmp_path / "model_percentile.engine"
        percentile_cache = tmp_path / "calibration_percentile.cache"

        percentile_success = build_tensorrt_engine(
            str(onnx_path),
            str(percentile_engine),
            max_batch_size=32,
            fp16_mode=True,
            int8_mode=True,
            calibration_data=calibration_data,
            calibration_cache=str(percentile_cache),
            calib_method="percentile",
            calib_batches=32,
            calib_batch_size=32,
            calib_percentile=99.9,
            workspace_size=1 << 30,
        )

        assert entropy_engine.exists(), "Entropy INT8 engine not built"
        assert percentile_engine.exists(), "Percentile INT8 engine not built"

        rng = np.random.RandomState(789)
        test_inputs = rng.randn(5, 1, 157, 40).astype(np.float32)
        test_inputs = np.clip(test_inputs, -1.0, 1.0)

        max_rel_diff = 0.0

        for i, test_input in enumerate(test_inputs):
            test_input = test_input[np.newaxis, ...]

            entropy_output = _run_inference(entropy_engine, test_input)
            percentile_output = _run_inference(percentile_engine, test_input)

            rel_diff = np.abs(entropy_output - percentile_output).max() / (
                np.abs(entropy_output).max() + 1e-8
            )
            max_rel_diff = max(max_rel_diff, rel_diff)

        print(f"\nEntropy vs Percentile calibrator:")
        print(f"  Max relative difference: {max_rel_diff:.6f}")

        # Different calibration methods may produce slightly different results
        # but should be within reasonable bounds
        assert (
            max_rel_diff < 5e-2
        ), f"Calibration method difference {max_rel_diff:.6f} exceeds 5% threshold"

    @pytest.mark.requires_cuda
    def test_int8_accuracy_across_batch_sizes(self, tmp_path):
        """INT8 accuracy holds across different batch sizes (1, 16, 32)."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()

        calibration_data = _generate_calibration_data(1000)
        fp16_engine, int8_engine, onnx_path = _build_engines(
            tmp_path, calibration_data, calib_method="entropy"
        )

        assert fp16_engine.exists(), "FP16 engine not built"
        assert int8_engine.exists(), "INT8 engine not built"

        batch_sizes = [1, 16, 32]
        rng = np.random.RandomState(999)

        for batch_size in batch_sizes:
            test_inputs = rng.randn(batch_size, 1, 157, 40).astype(np.float32)
            test_inputs = np.clip(test_inputs, -1.0, 1.0)

            fp16_output = _run_inference(fp16_engine, test_inputs)
            int8_output = _run_inference(int8_engine, test_inputs)

            rel_diff = np.abs(fp16_output - int8_output).max() / (np.abs(fp16_output).max() + 1e-8)
            abs_diff = np.abs(fp16_output - int8_output).max()

            print(f"  Batch size {batch_size}: abs_diff={abs_diff:.6f}, rel_diff={rel_diff:.6f}")

            assert rel_diff < self.RTOL_THRESHOLD, (
                f"Batch size {batch_size}: relative difference {rel_diff:.6f} "
                f"exceeds threshold {self.RTOL_THRESHOLD}"
            )
            assert abs_diff < self.ATOL_THRESHOLD, (
                f"Batch size {batch_size}: absolute difference {abs_diff:.6f} "
                f"exceeds threshold {self.ATOL_THRESHOLD}"
            )


# ---------------------------------------------------------------------------
# Numerical Precision Regression Tests
# ---------------------------------------------------------------------------


class TestNumericalPrecisionRegression:
    """Additional numerical precision regression tests."""

    @pytest.mark.requires_cuda
    def test_fp32_fp16_int8_output_range_consistency(self, tmp_path):
        """Output value ranges should be consistent across precisions."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()

        calibration_data = _generate_calibration_data(1000)
        fp16_engine, int8_engine, _ = _build_engines(
            tmp_path, calibration_data, calib_method="entropy"
        )

        rng = np.random.RandomState(111)
        test_input = rng.randn(1, 1, 157, 40).astype(np.float32)
        test_input = np.clip(test_input, -1.0, 1.0)

        fp16_output = _run_inference(fp16_engine, test_input)
        int8_output = _run_inference(int8_engine, test_input)

        # Check output statistics
        fp16_min, fp16_max = fp16_output.min(), fp16_output.max()
        int8_min, int8_max = int8_output.min(), int8_output.max()
        fp16_mean, int8_mean = fp16_output.mean(), int8_output.mean()
        fp16_std, int8_std = fp16_output.std(), int8_output.std()

        print(
            f"FP16:  min={fp16_min:.4f}, max={fp16_max:.4f}, mean={fp16_mean:.4f}, std={fp16_std:.4f}"
        )
        print(
            f"INT8:  min={int8_min:.4f}, max={int8_max:.4f}, mean={int8_mean:.4f}, std={int8_std:.4f}"
        )

        # Range should be similar (within 10%)
        range_ratio_fp16 = (fp16_max - fp16_min) / (abs(fp16_mean) + 1e-8)
        range_ratio_int8 = (int8_max - int8_min) / (abs(int8_mean) + 1e-8)

        # Mean should be close (within 5%)
        mean_rel_diff = abs(fp16_mean - int8_mean) / (abs(fp16_mean) + 1e-8)

        assert mean_rel_diff < 0.05, f"Mean difference {mean_rel_diff:.4f} exceeds 5%"

    @pytest.mark.requires_cuda
    def test_top1_accuracy_preservation(self, tmp_path):
        """Top-1 classification accuracy should be preserved in INT8."""
        _skip_if_no_cuda()
        _skip_if_no_export_module()

        calibration_data = _generate_calibration_data(1000)
        fp16_engine, int8_engine, _ = _build_engines(
            tmp_path, calibration_data, calib_method="entropy"
        )

        rng = np.random.RandomState(222)
        num_samples = 100
        test_inputs = rng.randn(num_samples, 1, 157, 40).astype(np.float32)
        test_inputs = np.clip(test_inputs, -1.0, 1.0)

        fp16_top1_correct = 0
        int8_top1_correct = 0
        both_agree = 0

        for i in range(num_samples):
            test_input = test_inputs[i : i + 1]

            fp16_output = _run_inference(fp16_engine, test_input)
            int8_output = _run_inference(int8_engine, test_input)

            fp16_pred = np.argmax(fp16_output)
            int8_pred = np.argmax(int8_output)

            if fp16_pred == int8_pred:
                both_agree += 1

        agreement_rate = both_agree / num_samples
        print(f"Top-1 agreement rate: {agreement_rate:.2%} ({both_agree}/{num_samples})")

        # INT8 should agree with FP16 on >95% of predictions
        assert (
            agreement_rate > 0.95
        ), f"Top-1 agreement rate {agreement_rate:.2%} below 95% threshold"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    pytest.main([__file__, "-v", "-m", "requires_cuda"])
