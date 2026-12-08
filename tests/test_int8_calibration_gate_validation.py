#!/usr/bin/env python3
"""
Unit tests for INT8 Calibration Gate Validation Logic
These tests mock TensorRT/CUDA and validate the comparison logic.
"""

import json
import os
from pathlib import Path

# Import the validation functions
import sys
import tempfile
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from validate_int8_calibration_gate import (
    ATOL_THRESHOLD,
    CALIBRATION_CONFIG,
    RTOL_THRESHOLD,
    compare_outputs,
    compute_sha256,
    generate_test_inputs,
    verify_bitwise_determinism,
)


class TestValidationLogic:
    """Test the core validation logic without GPU."""

    def test_compare_outputs_identical(self):
        """Test that identical arrays produce zero difference."""
        a = np.random.randn(1, 3).astype(np.float32)
        b = a.copy()

        abs_diff, rel_diff = compare_outputs(a, b)

        assert abs_diff == 0.0
        assert rel_diff == 0.0

    def test_compare_outputs_small_difference(self):
        """Test comparison with small known difference."""
        a = np.array([[1.0, 2.0, 3.0]], dtype=np.float32)
        b = np.array([[1.001, 2.001, 3.001]], dtype=np.float32)  # 0.1% difference

        abs_diff, rel_diff = compare_outputs(a, b)

        assert abs_diff == pytest.approx(0.001, abs=1e-6)
        assert rel_diff < RTOL_THRESHOLD  # Should pass 1% threshold

    def test_compare_outputs_large_difference(self):
        """Test comparison with large difference exceeding threshold."""
        a = np.array([[1.0, 2.0, 3.0]], dtype=np.float32)
        b = np.array([[2.0, 4.0, 6.0]], dtype=np.float32)  # 100% difference

        abs_diff, rel_diff = compare_outputs(a, b)

        assert abs_diff > ATOL_THRESHOLD
        assert rel_diff > RTOL_THRESHOLD

    def test_generate_test_inputs_deterministic(self):
        """Test that test input generation is deterministic."""
        inputs1 = generate_test_inputs(10)
        inputs2 = generate_test_inputs(10)

        assert len(inputs1) == 10
        assert len(inputs2) == 10
        for i in range(10):
            np.testing.assert_array_equal(inputs1[i], inputs2[i])

    def test_generate_test_inputs_shape(self):
        """Test that generated inputs have correct shape."""
        inputs = generate_test_inputs(5)

        assert len(inputs) == 5
        for inp in inputs:
            assert inp.shape == (1, 157, 40)
            assert inp.dtype == np.float32
            # Values should be clipped to [-1, 1]
            assert inp.min() >= -1.0
            assert inp.max() <= 1.0

    def test_compute_sha256(self):
        """Test SHA256 computation."""
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"test content")
            temp_path = Path(f.name)

        try:
            hash1 = compute_sha256(temp_path)
            hash2 = compute_sha256(temp_path)

            assert hash1 == hash2
            assert len(hash1) == 64  # SHA256 hex length
        finally:
            temp_path.unlink()

    def test_compute_sha256_different_content(self):
        """Test that different content produces different hashes."""
        with tempfile.NamedTemporaryFile(delete=False) as f1:
            f1.write(b"content 1")
            path1 = Path(f1.name)
        with tempfile.NamedTemporaryFile(delete=False) as f2:
            f2.write(b"content 2")
            path2 = Path(f2.name)

        try:
            hash1 = compute_sha256(path1)
            hash2 = compute_sha256(path2)

            assert hash1 != hash2
        finally:
            path1.unlink()
            path2.unlink()


class TestBitwiseDeterminism:
    """Test bitwise determinism verification logic."""

    @patch("validate_int8_calibration_gate.run_inference")
    def test_verify_bitwise_determinism_pass(self, mock_run_inference):
        """Test determinism check passes for identical outputs."""
        # Mock run_inference to return same output every time
        fixed_output = np.array([[0.1, 0.2, 0.7]], dtype=np.float32)
        mock_run_inference.return_value = fixed_output

        test_inputs = [np.random.randn(1, 157, 40).astype(np.float32) for _ in range(3)]

        with tempfile.NamedTemporaryFile(suffix=".engine", delete=False) as f:
            engine_path = f.name

        try:
            result = verify_bitwise_determinism(engine_path, test_inputs, num_runs=3)
            assert result is True
            assert mock_run_inference.call_count == 9  # 3 inputs * 3 runs
        finally:
            os.unlink(engine_path)

    @patch("validate_int8_calibration_gate.run_inference")
    def test_verify_bitwise_determinism_fail(self, mock_run_inference):
        """Test determinism check fails for different outputs."""
        # Mock run_inference to return different outputs on second run
        call_count = [0]

        def side_effect(*args, **kwargs):
            call_count[0] += 1
            if call_count[0] <= 3:  # First run (3 inputs)
                return np.array([[0.1, 0.2, 0.7]], dtype=np.float32)
            else:  # Second run
                return np.array([[0.11, 0.2, 0.7]], dtype=np.float32)  # Different!

        mock_run_inference.side_effect = side_effect

        test_inputs = [np.random.randn(1, 157, 40).astype(np.float32) for _ in range(3)]

        with tempfile.NamedTemporaryFile(suffix=".engine", delete=False) as f:
            engine_path = f.name

        try:
            result = verify_bitwise_determinism(engine_path, test_inputs, num_runs=2)
            assert result is False
        finally:
            os.unlink(engine_path)


class TestThresholds:
    """Test that thresholds are correctly defined."""

    def test_rtol_threshold(self):
        """RTOL threshold should be 1% (1e-2)."""
        assert RTOL_THRESHOLD == 1e-2

    def test_atol_threshold(self):
        """ATOL threshold should be 0.001 (1e-3)."""
        assert ATOL_THRESHOLD == 1e-3

    def test_calibration_config(self):
        """Calibration config should have expected values."""
        assert CALIBRATION_CONFIG["calib_batches"] == 32
        assert CALIBRATION_CONFIG["calib_batch_size"] == 32
        assert CALIBRATION_CONFIG["calib_percentile"] == 99.9


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
