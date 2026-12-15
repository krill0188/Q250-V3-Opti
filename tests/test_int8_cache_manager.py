"""
Unit tests for Jetson Orin Phase 2 INT8 cache manager module.

Tests run without GPU/TensorRT hardware using mock-based verification.
Tests marked requires_cuda will be skipped on hosts without TensorRT.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from src.jetson.int8_cache_manager import (
    CacheRoundtripResult,
    CalibCacheInfo,
    CalibCacheReport,
    CACHE_FILE_EXTENSION,
    CACHE_VERSION_PREFIX,
    SUPPORTED_CALIB_METHODS,
    compute_cache_version,
    compute_file_sha256,
    compute_network_hash,
    create_tensorrt_calibrator,
    extract_cache_info,
    generate_and_validate_caches,
    generate_cache_path,
    read_calib_cache,
    validate_cache_roundtrip,
    write_calib_cache,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_network_hash():
    """A deterministic network hash for testing."""
    return "aaaa1111bbbb2222"


@pytest.fixture
def sample_calibration_data():
    """Deterministic calibration data (N, 1, 157, 40)."""
    rng = np.random.RandomState(42)
    return rng.randn(1000, 1, 157, 40).astype(np.float32)


# ---------------------------------------------------------------------------
# Cache version computation tests
# ---------------------------------------------------------------------------


class TestCacheVersioning:
    """Test cache version computation (no GPU required)."""

    def test_compute_network_hash_deterministic(self):
        """Network hash is deterministic for same input."""
        h1 = compute_network_hash(b"test_model_bytes")
        h2 = compute_network_hash(b"test_model_bytes")
        assert h1 == h2
        assert len(h1) == 16  # short hash

    def test_compute_network_hash_different(self):
        """Different inputs produce different hashes."""
        h1 = compute_network_hash(b"model_a")
        h2 = compute_network_hash(b"model_b")
        assert h1 != h2

    def test_compute_cache_version_format(self, sample_network_hash):
        """Cache version contains all required components."""
        version = compute_cache_version(
            "entropy", 32, 1000, sample_network_hash
        )
        parts = version.split("|")
        assert parts[0] == CACHE_VERSION_PREFIX
        assert parts[1] == "entropy"
        assert parts[2] == "32"
        assert parts[3] == "1000"
        assert parts[4] == sample_network_hash

    def test_cache_version_changes_with_method(self, sample_network_hash):
        """Different calibration methods produce different versions."""
        v_entropy = compute_cache_version("entropy", 32, 1000, sample_network_hash)
        v_percentile = compute_cache_version("percentile", 32, 1000, sample_network_hash)
        assert v_entropy != v_percentile

    def test_cache_version_changes_with_batch_size(self, sample_network_hash):
        """Different batch sizes produce different versions."""
        v32 = compute_cache_version("entropy", 32, 1000, sample_network_hash)
        v64 = compute_cache_version("entropy", 64, 1000, sample_network_hash)
        assert v32 != v64

    def test_cache_version_changes_with_samples(self, sample_network_hash):
        """Different sample counts produce different versions."""
        v1000 = compute_cache_version("entropy", 32, 1000, sample_network_hash)
        v500 = compute_cache_version("entropy", 32, 500, sample_network_hash)
        assert v1000 != v500

    def test_supported_methods(self):
        """Supported calibration methods are entropy and percentile."""
        assert "entropy" in SUPPORTED_CALIB_METHODS
        assert "percentile" in SUPPORTED_CALIB_METHODS


# ---------------------------------------------------------------------------
# Cache file I/O tests
# ---------------------------------------------------------------------------


class TestCacheFileIO:
    """Test cache file read/write operations (no GPU required)."""

    def test_write_and_read_cache(self, tmp_path):
        """Cache data can be written and read back."""
        cache_path = tmp_path / "test.calib"
        original_data = b"\x00\x01\x02\x03\x04\x05"

        assert write_calib_cache(cache_path, original_data) is True
        assert cache_path.exists()

        loaded = read_calib_cache(cache_path)
        assert loaded == original_data

    def test_read_nonexistent_cache(self, tmp_path):
        """Reading nonexistent cache returns None."""
        cache_path = tmp_path / "nonexistent.calib"
        assert read_calib_cache(cache_path) is None

    def test_generate_cache_path(self):
        """Cache path generation follows naming convention."""
        path = generate_cache_path("/output", "my_model", "entropy")
        assert path == Path("/output") / "my_model_entropy.calib"

        path2 = generate_cache_path("/output", "my_model", "percentile")
        assert path2 == Path("/output") / "my_model_percentile.calib"

    def test_cache_file_extension(self):
        """Cache file extension is .calib."""
        assert CACHE_FILE_EXTENSION == ".calib"

    def test_compute_file_sha256(self, tmp_path):
        """SHA-256 checksum is computed correctly."""
        file_path = tmp_path / "test.bin"
        file_path.write_bytes(b"hello world")
        sha = compute_file_sha256(file_path)
        assert len(sha) == 64  # SHA-256 hex digest

        # Same file = same hash
        sha2 = compute_file_sha256(file_path)
        assert sha == sha2

        # Different file = different hash
        file_path2 = tmp_path / "test2.bin"
        file_path2.write_bytes(b"different")
        sha3 = compute_file_sha256(file_path2)
        assert sha != sha3


# ---------------------------------------------------------------------------
# Cache roundtrip validation tests
# ---------------------------------------------------------------------------


class TestCacheRoundtrip:
    """Test cache roundtrip validation (save -> load -> verify)."""

    def test_roundtrip_success(self, tmp_path):
        """Successful roundtrip: save, load, verify integrity."""
        cache_path = tmp_path / "roundtrip.calib"
        original_data = b"\x00\x01\x02\x03" * 256  # 1024 bytes

        result = validate_cache_roundtrip(
            cache_path=cache_path,
            calib_method="entropy",
            original_data=original_data,
        )

        assert result.save_success is True
        assert result.load_success is True
        assert result.cache_loaded is True
        assert result.data_matches is True
        assert result.integrity_verified is True
        assert result.passed is True
        assert result.error is None

    def test_roundtrip_percentile(self, tmp_path):
        """Roundtrip works for percentile method too."""
        cache_path = tmp_path / "pct.calib"
        original_data = b"\xAA\xBB\xCC\xDD" * 128

        result = validate_cache_roundtrip(
            cache_path=cache_path,
            calib_method="percentile",
            original_data=original_data,
        )
        assert result.passed is True

    def test_roundtrip_result_defaults(self):
        """CacheRoundtripResult has correct defaults."""
        result = CacheRoundtripResult(
            cache_path="/test.calib",
            method="entropy",
            save_success=False,
            load_success=False,
        )
        assert result.passed is False


# ---------------------------------------------------------------------------
# Cache info extraction tests
# ---------------------------------------------------------------------------


class TestCacheInfo:
    """Test cache info extraction."""

    def test_extract_cache_info(self, tmp_path, sample_network_hash):
        """Cache info contains all required metadata."""
        cache_path = tmp_path / "test_entropy.calib"
        cache_path.write_bytes(b"\x00" * 512)

        info = extract_cache_info(
            cache_path=cache_path,
            method="entropy",
            batch_size=32,
            num_samples=1000,
            network_hash=sample_network_hash,
        )

        assert info.path == str(cache_path)
        assert info.method == "entropy"
        assert info.batch_size == 32
        assert info.num_samples == 1000
        assert info.network_hash == sample_network_hash
        assert info.cache_version.startswith("trt_calib_v1|entropy|")
        assert info.file_size_bytes == 512
        assert len(info.sha256) == 64
        assert info.valid is True
        assert info.created_at != ""

    def test_extract_cache_info_nonexistent(self, sample_network_hash):
        """Cache info for nonexistent file reports invalid."""
        info = extract_cache_info(
            cache_path="/nonexistent.calib",
            method="entropy",
            batch_size=32,
            num_samples=1000,
            network_hash=sample_network_hash,
        )
        assert info.valid is False
        assert info.file_size_bytes == 0
        assert info.sha256 == ""


# ---------------------------------------------------------------------------
# Full cache management orchestration tests
# ---------------------------------------------------------------------------


class TestGenerateAndValidateCaches:
    """Test full cache generation and validation pipeline."""

    def test_generate_and_validate_caches(self, tmp_path, sample_network_hash):
        """Full pipeline generates caches and validates roundtrip."""
        report = generate_and_validate_caches(
            output_dir=str(tmp_path),
            model_name="test_model",
            network_hash=sample_network_hash,
            num_samples=1000,
            batch_size=32,
            methods=["entropy", "percentile"],
        )

        assert len(report.caches_generated) == 2
        assert len(report.roundtrip_results) == 2

        # Check cache info entries
        methods_found = {c.method for c in report.caches_generated}
        assert methods_found == {"entropy", "percentile"}

        # Check roundtrip results
        for r in report.roundtrip_results:
            assert r.passed is True
            assert r.integrity_verified is True

        # Cache versions differ between methods
        versions = {c.cache_version for c in report.caches_generated}
        assert len(versions) == 2

    def test_generate_caches_single_method(self, tmp_path, sample_network_hash):
        """Pipeline works with a single calibration method."""
        report = generate_and_validate_caches(
            output_dir=str(tmp_path),
            model_name="test_model",
            network_hash=sample_network_hash,
            num_samples=1000,
            batch_size=32,
            methods=["entropy"],
        )
        assert len(report.caches_generated) == 1
        assert report.caches_generated[0].method == "entropy"

    def test_generate_caches_invalid_method_skipped(self, tmp_path, sample_network_hash):
        """Invalid calibration methods are skipped."""
        report = generate_and_validate_caches(
            output_dir=str(tmp_path),
            model_name="test_model",
            network_hash=sample_network_hash,
            num_samples=1000,
            batch_size=32,
            methods=["entropy", "invalid_method"],
        )
        assert len(report.caches_generated) == 1  # Only entropy


# ---------------------------------------------------------------------------
# TensorRT calibrator integration (mock-based)
# ---------------------------------------------------------------------------


class TestTensorRTCalibrator:
    """Test TensorRT calibrator creation (mock-based)."""

    def test_create_calibrator_no_tensorrt(self, sample_calibration_data, tmp_path):
        """Calibrator creation returns None without TensorRT."""
        with patch.dict("sys.modules", {"tensorrt": None}):
            result = create_tensorrt_calibrator(
                calib_method="entropy",
                calibration_data=sample_calibration_data,
                cache_file=str(tmp_path / "test.calib"),
                batch_size=32,
            )
            assert result is None

    @patch("src.jetson.int8_cache_manager._is_tensorrt_available", return_value=False)
    def test_create_calibrator_trt_not_available(self, mock_avail, sample_calibration_data, tmp_path):
        """Returns None when TensorRT availability check fails."""
        result = create_tensorrt_calibrator(
            calib_method="entropy",
            calibration_data=sample_calibration_data,
            cache_file=str(tmp_path / "test.calib"),
            batch_size=32,
        )
        assert result is None

    def test_create_calibrator_entropy(self, sample_calibration_data, tmp_path):
        """Creates INT8Calibrator for entropy method."""
        with patch(
            "src.jetson.int8_cache_manager._is_tensorrt_available", return_value=True
        ), patch(
            "src.jetson.int8_cache_manager._CALIBRATORS_AVAILABLE", True
        ), patch(
            "src.jetson.int8_cache_manager.INT8Calibrator"
        ) as mock_calib:
            mock_calib.return_value = MagicMock()
            result = create_tensorrt_calibrator(
                calib_method="entropy",
                calibration_data=sample_calibration_data,
                cache_file=str(tmp_path / "test.calib"),
                batch_size=32,
            )
            assert result is not None
            mock_calib.assert_called_once()

    def test_create_calibrator_percentile(self, sample_calibration_data, tmp_path):
        """Creates PercentileCalibrator for percentile method."""
        with patch(
            "src.jetson.int8_cache_manager._is_tensorrt_available", return_value=True
        ), patch(
            "src.jetson.int8_cache_manager._CALIBRATORS_AVAILABLE", True
        ), patch(
            "src.jetson.int8_cache_manager.PercentileCalibrator"
        ) as mock_calib:
            mock_calib.return_value = MagicMock()
            result = create_tensorrt_calibrator(
                calib_method="percentile",
                calibration_data=sample_calibration_data,
                cache_file=str(tmp_path / "test.calib"),
                batch_size=32,
                percentile=99.9,
            )
            assert result is not None
            mock_calib.assert_called_once()

    def test_calib_cache_info_to_dict(self, sample_network_hash):
        """CalibCacheInfo.to_dict produces correct structure."""
        info = CalibCacheInfo(
            path="/test.calib",
            method="entropy",
            batch_size=32,
            num_samples=1000,
            network_hash=sample_network_hash,
            cache_version="trt_calib_v1|entropy|32|1000|aaaa1111bbbb2222",
            file_size_bytes=512,
            sha256="abc123",
            created_at="2026-01-01T00:00:00+00:00",
            valid=True,
        )
        d = info.to_dict()
        assert d["path"] == "/test.calib"
        assert d["method"] == "entropy"
        assert d["valid"] is True

    def test_calib_cache_report_to_dict(self):
        """CalibCacheReport.to_dict produces correct structure."""
        report = CalibCacheReport()
        d = report.to_dict()
        assert d["caches_generated"] == []
        assert d["roundtrip_results"] == []
