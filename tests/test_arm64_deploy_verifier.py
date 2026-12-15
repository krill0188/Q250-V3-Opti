"""
Unit tests for Jetson Orin Phase 2 ARM64 deploy verifier module.

Tests run without Jetson Orin hardware using mock-based verification.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.jetson.arm64_deploy_verifier import (
    ARM64DeployReport,
    BinaryInfo,
    EngineCompatibility,
    EXPECTED_ARCH,
    EXPECTED_CUDA_ARCH,
    PackageIntegrity,
    compute_file_sha256,
    detect_jetson_orin,
    verify_binary_architecture,
    verify_deploy_package,
    verify_engine_compatibility,
    verify_package_integrity,
)


# ---------------------------------------------------------------------------
# Constants tests
# ---------------------------------------------------------------------------


class TestConstants:
    """Test module constants."""

    def test_expected_arch(self):
        """Expected architecture is aarch64."""
        assert EXPECTED_ARCH == "aarch64"

    def test_expected_cuda_arch(self):
        """Expected CUDA arch is sm_87."""
        assert EXPECTED_CUDA_ARCH == "87"


# ---------------------------------------------------------------------------
# Target detection tests
# ---------------------------------------------------------------------------


class TestJetsonOrinDetection:
    """Test Jetson Orin hardware detection."""

    @patch("src.jetson.arm64_deploy_verifier._run_cmd")
    @patch("pathlib.Path.read_text")
    def test_detect_jetson_orin_from_device_tree(
        self, mock_read_text, mock_run_cmd
    ):
        """Detects Jetson Orin from /proc/device-tree/model."""
        mock_read_text.return_value = "NVIDIA Jetson Orin AGX\x00"
        mock_run_cmd.return_value = (0, "", "")

        result = detect_jetson_orin()
        assert result["is_jetson_orin"] is True
        assert "orin" in result["device_model"].lower()

    @patch("src.jetson.arm64_deploy_verifier._run_cmd")
    @patch("pathlib.Path.read_text")
    def test_detect_not_jetson_orin(
        self, mock_read_text, mock_run_cmd
    ):
        """Returns false for non-Orin devices."""
        mock_read_text.side_effect = OSError("No such file")
        mock_run_cmd.return_value = (0, "NVIDIA GeForce RTX 3080", "")

        result = detect_jetson_orin()
        assert result["is_jetson_orin"] is False

    @patch("src.jetson.arm64_deploy_verifier._run_cmd")
    def test_detect_from_nvidia_smi(self, mock_run_cmd):
        """Detects Jetson Orin from nvidia-smi GPU name."""
        # Patch Path.read_text to raise OSError
        with patch("pathlib.Path.read_text", side_effect=OSError()):
            mock_run_cmd.return_value = (0, "NVIDIA Jetson Orin (PG)", "")
            result = detect_jetson_orin()
            assert result["is_jetson_orin"] is True


# ---------------------------------------------------------------------------
# Binary verification tests
# ---------------------------------------------------------------------------


class TestBinaryVerification:
    """Test binary architecture verification."""

    def test_verify_binary_not_found(self):
        """Returns error info for nonexistent binary."""
        result = verify_binary_architecture("/nonexistent/binary")
        assert result.valid is False
        assert result.is_arm64 is False
        assert result.error is not None

    @patch("src.jetson.arm64_deploy_verifier._run_cmd")
    def test_verify_binary_arm64(self, mock_run_cmd):
        """Verifies ARM64 binary correctly."""
        mock_run_cmd.side_effect = [
            (0, "ELF 64-bit LSB executable, aarch64", ""),  # file output
            (0, "Machine: AArch64", ""),  # readelf -h output
            (1, "", ""),  # readelf -p .nv_fatbin (not found, OK)
        ]

        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".so", delete=False) as f:
            f.write(b"\x7fELF" + b"\x00" * 100)
            tmp_path = f.name

        try:
            result = verify_binary_architecture(tmp_path)
            assert result.is_arm64 is True
            assert result.architecture == "aarch64"
        finally:
            os.unlink(tmp_path)

    @patch("src.jetson.arm64_deploy_verifier._run_cmd")
    def test_verify_binary_x86(self, mock_run_cmd):
        """Detects x86_64 binary correctly."""
        mock_run_cmd.side_effect = [
            (0, "ELF 64-bit LSB executable, x86-64", ""),
            (0, "Machine: Advanced Micro Devices X86-64", ""),
            (1, "", ""),  # readelf -p .nv_fatbin (not found, OK)
        ]

        import tempfile, os
        with tempfile.NamedTemporaryFile(suffix=".so", delete=False) as f:
            f.write(b"\x7fELF" + b"\x00" * 100)
            tmp_path = f.name

        try:
            result = verify_binary_architecture(tmp_path)
            assert result.is_arm64 is False
            assert result.architecture == "x86_64"
        finally:
            os.unlink(tmp_path)

    def test_compute_file_sha256(self, tmp_path):
        """SHA-256 checksum computation."""
        file_path = tmp_path / "test.bin"
        file_path.write_bytes(b"test data")
        sha = compute_file_sha256(file_path)
        assert len(sha) == 64

    def test_binary_info_to_dict(self):
        """BinaryInfo.to_dict produces correct structure."""
        info = BinaryInfo(
            path="/test.so",
            architecture="aarch64",
            is_arm64=True,
            is_executable=True,
            file_size=1024,
            sha256="abc123def456",
            valid=True,
        )
        d = info.to_dict()
        assert d["path"] == "/test.so"
        assert d["is_arm64"] is True
        assert d["valid"] is True


# ---------------------------------------------------------------------------
# Engine compatibility tests
# ---------------------------------------------------------------------------


class TestEngineCompatibility:
    """Test TensorRT engine compatibility checks."""

    def test_verify_engine_not_found(self):
        """Returns error for nonexistent engine."""
        result = verify_engine_compatibility("/nonexistent.engine")
        assert result.loadable is False
        assert result.error is not None

    @patch("src.jetson.arm64_deploy_verifier._is_tensorrt_available", return_value=False)
    def test_verify_engine_no_tensorrt(self, mock_avail, tmp_path):
        """Returns error when TensorRT unavailable."""
        engine_path = tmp_path / "test.engine"
        engine_path.write_bytes(b"\x00" * 100)
        result = verify_engine_compatibility(engine_path)
        assert result.loadable is False
        assert "TensorRT" in (result.error or "")

    def test_engine_compatibility_to_dict(self):
        """EngineCompatibility.to_dict produces correct structure."""
        eng = EngineCompatibility(
            engine_path="/test.engine",
            loadable=True,
            compatible_arch=True,
            precision_modes=["INT8", "FP16"],
            num_layers=50,
        )
        d = eng.to_dict()
        assert d["loadable"] is True
        assert d["compatible_arch"] is True
        assert d["num_layers"] == 50


# ---------------------------------------------------------------------------
# Package integrity tests
# ---------------------------------------------------------------------------


class TestPackageIntegrity:
    """Test deploy package integrity verification."""

    def test_verify_package_not_found(self):
        """Returns error for nonexistent package."""
        result = verify_package_integrity("/nonexistent.tar.gz")
        assert result.sha256_verified is False
        assert result.error is not None

    def test_verify_package_no_checksum_file(self, tmp_path):
        """Package verification without checksum file."""
        pkg = tmp_path / "test.tar.gz"
        pkg.write_bytes(b"\x00" * 100)
        result = verify_package_integrity(pkg)
        assert result.total_size_bytes == 100
        assert result.file_count == 0

    def test_verify_package_with_checksum(self, tmp_path):
        """Package verification with matching SHA256."""
        pkg = tmp_path / "test.tar.gz"
        pkg.write_bytes(b"\x00" * 100)

        sha_file = tmp_path / "test.tar.gz.sha256"
        expected_sha = compute_file_sha256(pkg)
        sha_file.write_text(f"{expected_sha}  {pkg.name}\n")

        result = verify_package_integrity(pkg, sha_file)
        assert result.sha256_verified is True

    def test_verify_package_with_wrong_checksum(self, tmp_path):
        """Package verification with mismatched SHA256."""
        pkg = tmp_path / "test.tar.gz"
        pkg.write_bytes(b"\x00" * 100)

        sha_file = tmp_path / "test.tar.gz.sha256"
        sha_file.write_text("deadbeef  test.tar.gz\n")

        result = verify_package_integrity(pkg, sha_file)
        assert result.sha256_verified is False

    def test_package_integrity_to_dict(self):
        """PackageIntegrity.to_dict produces correct structure."""
        pkg = PackageIntegrity(
            package_path="/test.tar.gz",
            sha256_file="/test.tar.gz.sha256",
            sha256_verified=True,
            file_count=10,
            total_size_bytes=5000,
            manifest_valid=True,
        )
        d = pkg.to_dict()
        assert d["sha256_verified"] is True
        assert d["file_count"] == 10


# ---------------------------------------------------------------------------
# Full deployment verification tests
# ---------------------------------------------------------------------------


class TestDeployPackageVerification:
    """Test full deploy package verification."""

    @patch("src.jetson.arm64_deploy_verifier.detect_jetson_orin")
    @patch("src.jetson.arm64_deploy_verifier.verify_binary_architecture")
    def test_verify_deploy_package_no_binaries(
        self, mock_verify_bin, mock_detect, tmp_path
    ):
        """Verification with no binaries returns valid report."""
        mock_detect.return_value = {
            "is_jetson_orin": False,
            "device_model": "Unknown",
            "cuda_arch": None,
        }
        mock_verify_bin.return_value = BinaryInfo(
            path="/test.so",
            architecture="aarch64",
            is_arm64=True,
            is_executable=True,
            file_size=1024,
            sha256="abc",
            valid=True,
        )

        report = verify_deploy_package(deploy_dir=str(tmp_path))
        assert report.target_device == "Unknown"
        assert report.is_jetson_orin is False

    @patch("src.jetson.arm64_deploy_verifier.detect_jetson_orin")
    def test_verify_deploy_package_report(
        self, mock_detect, tmp_path
    ):
        """Full deploy verification produces complete report."""
        mock_detect.return_value = {
            "is_jetson_orin": True,
            "device_model": "NVIDIA Jetson Orin AGX",
            "cuda_arch": "87",
        }

        # Create a dummy .so file
        so_file = tmp_path / "libtest.so"
        so_file.write_bytes(b"\x7fELF" + b"\x00" * 100)

        report = verify_deploy_package(deploy_dir=str(tmp_path))
        assert report.is_jetson_orin is True
        assert report.cuda_arch == "87"
        assert report.cuda_arch_sm87 is True

    def test_arm64_deploy_report_to_dict(self):
        """ARM64DeployReport.to_dict produces correct structure."""
        report = ARM64DeployReport(
            target_device="Jetson Orin",
            cuda_arch="87",
            is_jetson_orin=True,
            all_binaries_arm64=True,
            all_binaries_valid=True,
            cuda_arch_sm87=True,
        )
        d = report.to_dict()
        assert d["is_jetson_orin"] is True
        assert d["cuda_arch_sm87"] is True
        assert d["all_binaries_arm64"] is True

    def test_arm64_deploy_report_save_json(self, tmp_path):
        """Report saves correctly to JSON."""
        report = ARM64DeployReport(
            target_device="Jetson Orin",
            cuda_arch="87",
            is_jetson_orin=True,
        )
        out_path = tmp_path / "deploy_report.json"
        report.save_json(out_path)
        assert out_path.exists()
        import json
        data = json.loads(out_path.read_text())
        assert data["target_device"] == "Jetson Orin"
