"""
Unit tests for Jetson Orin Phase 2 DLA validator module.

Tests run without GPU/TensorRT hardware using mock-based verification.
Tests marked requires_cuda will be skipped on hosts without TensorRT.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from src.jetson.dla_validator import (
    DLABenchmarkResult,
    DLALayerInfo,
    DLAValidationReport,
    analyze_engine_layers,
    benchmark_dla_execution,
    detect_dla_cores,
    run_dla_validation,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_tensorrt():
    """Mock TensorRT module for DLA testing without GPU."""
    with patch.dict("sys.modules", {"tensorrt": MagicMock()}):
        trt = MagicMock()
        trt.Logger = MagicMock
        trt.Runtime = MagicMock
        trt.Builder = MagicMock
        trt.NetworkDefinitionCreationFlag.EXPLICIT_BATCH = 1
        trt.BuilderFlag.FP16 = "fp16"
        trt.BuilderFlag.INT8 = "int8"
        trt.IInt8EntropyCalibrator2 = MagicMock
        trt.DataType.INT8 = "INT8"
        trt.DataType.HALF = "HALF"
        yield trt


# ---------------------------------------------------------------------------
# DLA hardware detection tests
# ---------------------------------------------------------------------------


class TestDLADetection:
    """Test DLA core detection (graceful degradation without TensorRT)."""

    def test_detect_dla_cores_no_tensorrt(self):
        """DLA detection returns error when TensorRT unavailable."""
        with patch.dict("sys.modules", {"tensorrt": None}):
            result = detect_dla_cores()
            assert result["dla_cores"] == 0
            assert result["error"] is not None
            assert "TensorRT not available" in result["error"]

    @patch("src.jetson.dla_validator._is_tensorrt_available", return_value=True)
    def test_detect_dla_cores_with_tensorrt(self, mock_trt_avail, mock_tensorrt):
        """DLA detection returns hardware info when TensorRT available."""
        mock_builder = MagicMock()
        mock_builder.num_DLA_cores = 2
        mock_builder.platform_has_fast_fp16 = True
        mock_builder.platform_has_fast_int8 = True
        mock_tensorrt.Builder.return_value = mock_builder

        result = detect_dla_cores()
        assert result["dla_cores"] == 2
        assert result["fp16_supported"] is True
        assert result["int8_supported"] is True
        assert result["error"] is None


# ---------------------------------------------------------------------------
# Layer analysis tests
# ---------------------------------------------------------------------------


class TestLayerAnalysis:
    """Test engine layer analysis for DLA assignment."""

    def test_analyze_engine_no_tensorrt(self):
        """Engine analysis returns empty result without TensorRT."""
        with patch.dict("sys.modules", {"tensorrt": None}):
            result = analyze_engine_layers("/fake/path.engine")
            assert result["total_layers"] == 0
            assert result["dla_suitable_layers"] == 0
            assert result["error"] is not None

    def test_dla_layer_info_creation(self):
        """DLALayerInfo dataclass creates correctly."""
        layer = DLALayerInfo(
            index=0,
            name="conv1",
            layer_type="CONVOLUTION",
            precision="INT8",
            dla_suitable=True,
            input_dims=(1, 1, 157, 40),
            output_dims=(1, 32, 157, 40),
        )
        assert layer.index == 0
        assert layer.name == "conv1"
        assert layer.dla_suitable is True
        assert layer.input_dims == (1, 1, 157, 40)


# ---------------------------------------------------------------------------
# Benchmark tests
# ---------------------------------------------------------------------------


class TestDLABenchmark:
    """Test DLA execution benchmarking."""

    def test_benchmark_no_tensorrt(self):
        """Benchmark returns error result without TensorRT."""
        with patch.dict("sys.modules", {"tensorrt": None}):
            result = benchmark_dla_execution("/fake/path.engine")
            assert result.error is not None
            assert "TensorRT not available" in result.error
            assert result.execution_time_ms == 0.0

    def test_benchmark_result_defaults(self):
        """DLABenchmarkResult has correct defaults."""
        result = DLABenchmarkResult(
            engine_path="/test.engine",
            num_layers=10,
            dla_cores_available=2,
            dla_suitable_layers=5,
            dla_assigned_layers=5,
            execution_time_ms=5.5,
            warmup_runs=10,
            benchmark_runs=100,
            fps=181.8,
        )
        assert result.engine_path == "/test.engine"
        assert result.num_layers == 10
        assert result.fps == 181.8


# ---------------------------------------------------------------------------
# Validation report tests
# ---------------------------------------------------------------------------


class TestDLAValidationReport:
    """Test DLA validation report generation."""

    def test_report_creation(self):
        """DLAValidationReport creates with defaults."""
        report = DLAValidationReport(
            dla_cores=2,
            fp16_supported=True,
            int8_supported=True,
            engine_analyzed="/test.engine",
        )
        assert report.dla_cores == 2
        assert report.fp16_supported is True
        assert report.int8_supported is True
        assert report.total_layers == 0
        assert report.dla_suitable_layers == 0
        assert report.timestamp != ""

    def test_report_to_dict(self):
        """Report to_dict produces correct structure."""
        report = DLAValidationReport(
            dla_cores=2,
            fp16_supported=True,
            int8_supported=True,
            engine_analyzed="/test.engine",
            total_layers=10,
            dla_suitable_layers=5,
        )
        d = report.to_dict()
        assert d["dla_cores"] == 2
        assert d["total_layers"] == 10
        assert d["dla_suitable_layers"] == 5
        assert d["dla_suitability_ratio"] == 0.5
        assert d["engine_analyzed"] == "/test.engine"

    def test_report_to_dict_no_layers(self):
        """Report to_dict handles zero total layers (no division by zero)."""
        report = DLAValidationReport(
            dla_cores=0,
            fp16_supported=False,
            int8_supported=False,
            engine_analyzed=None,
        )
        d = report.to_dict()
        assert d["dla_suitability_ratio"] == 0.0

    def test_report_save_json(self, tmp_path):
        """Report saves correctly to JSON."""
        report = DLAValidationReport(
            dla_cores=2,
            fp16_supported=True,
            int8_supported=True,
            engine_analyzed="/test.engine",
            total_layers=10,
            dla_suitable_layers=5,
        )
        out_path = tmp_path / "dla_report.json"
        report.save_json(out_path)
        assert out_path.exists()
        import json
        data = json.loads(out_path.read_text())
        assert data["dla_cores"] == 2


# ---------------------------------------------------------------------------
# Full validation orchestration
# ---------------------------------------------------------------------------


class TestRunDLAValidation:
    """Test complete DLA validation orchestration."""

    def test_run_dla_validation_no_engine(self):
        """Validation without engine path returns hardware-only report."""
        report = run_dla_validation(engine_path=None, benchmark=False)
        assert report.dla_cores >= 0
        assert report.engine_analyzed is None
        assert report.total_layers == 0

    def test_run_dla_validation_with_output(self, tmp_path):
        """Validation saves report when output path provided."""
        out_path = tmp_path / "dla_report.json"
        report = run_dla_validation(
            engine_path=None, benchmark=False, output_report=str(out_path)
        )
        assert out_path.exists()
