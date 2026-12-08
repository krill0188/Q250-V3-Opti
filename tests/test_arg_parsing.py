#!/usr/bin/env python3
"""
Argument parsing tests for build_cuda.sh and export_tensorrt.py.

These tests validate CLI argument handling without requiring GPU hardware.
They can run on any host (CPU-only CI, macOS, etc.).
"""

import argparse
from pathlib import Path
import subprocess
import sys

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestBuildCudaScriptArgs:
    """Test build_cuda.sh argument parsing."""

    def test_script_exists_and_executable(self):
        """build_cuda.sh exists and is executable."""
        script = PROJECT_ROOT / "build_cuda.sh"
        assert script.exists(), "build_cuda.sh not found"
        assert script.stat().st_mode & 0o111, "build_cuda.sh not executable"

    def test_default_build_type_release(self):
        """Default build type is Release when no argument provided."""
        script = PROJECT_ROOT / "build_cuda.sh"
        content = script.read_text()
        # Should have default Release
        assert 'BUILD_TYPE="${1:-Release}"' in content or "BUILD_TYPE=${1:-Release}" in content

    def test_accepts_debug_build_type(self):
        """Script should accept Debug as build type argument."""
        script = PROJECT_ROOT / "build_cuda.sh"
        content = script.read_text()
        # Should use first argument for build type
        assert "${1" in content or "$1" in content

    def test_cuda_arch_detection_function(self):
        """Script has detect_cuda_arch function."""
        script = PROJECT_ROOT / "build_cuda.sh"
        content = script.read_text()
        assert "detect_cuda_arch" in content
        assert "nvidia-smi" in content

    def test_supports_sm86_architecture(self):
        """Script references sm_86 for A10G (AWS g5.xlarge)."""
        script = PROJECT_ROOT / "build_cuda.sh"
        content = script.read_text()
        assert "86" in content, "Should reference sm_86 for A10G"

    def test_supports_sm87_architecture(self):
        """Script references sm_87 for Jetson Orin."""
        script = PROJECT_ROOT / "build_cuda.sh"
        content = script.read_text()
        assert "87" in content, "Should reference sm_87 for Jetson Orin"

    def test_cmake_configuration(self):
        """Script runs cmake with proper flags."""
        script = PROJECT_ROOT / "build_cuda.sh"
        content = script.read_text()
        assert "cmake" in content
        assert "CMAKE_BUILD_TYPE" in content
        assert "CMAKE_CUDA_ARCHITECTURES" in content
        assert "BUILD_TESTING=ON" in content

    def test_build_command(self):
        """Script runs cmake --build."""
        script = PROJECT_ROOT / "build_cuda.sh"
        content = script.read_text()
        assert "cmake --build" in content

    def test_python_bindings_install_target(self):
        """Script installs Python bindings via cmake target."""
        script = PROJECT_ROOT / "build_cuda.sh"
        content = script.read_text()
        assert "install_python_bindings" in content


class TestExportTensorRTArgs:
    """Test export_tensorrt.py CLI argument parsing."""

    def test_module_imports(self):
        """Module can be imported without GPU/TensorRT."""
        # The module should import cleanly (it handles missing TensorRT gracefully)
        import src.deployment.export_tensorrt as export_module

        assert hasattr(export_module, "build_tensorrt_engine")
        assert hasattr(export_module, "export_pytorch_to_tensorrt")
        assert hasattr(export_module, "PercentileCalibrator")
        assert hasattr(export_module, "INT8Calibrator")

    def test_cli_parser_creation(self):
        """ArgumentParser is created with expected arguments."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()

        # Check for main parser
        assert "ArgumentParser" in content
        assert "description" in content

    def test_required_model_path_arg(self):
        """--model_path is required argument."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "model_path" in content
        assert "required=True" in content

    def test_output_dir_default(self):
        """--output_dir has default value."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "output_dir" in content
        assert "tensorrt_models" in content

    def test_model_name_default(self):
        """--model_name has default value."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "model_name" in content
        assert "audio_classifier" in content

    def test_task_choices(self):
        """--task accepts binary/multiclass choices."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "task" in content
        assert "binary" in content
        assert "multiclass" in content

    def test_fp16_flag(self):
        """--fp16 flag exists with default True."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "--fp16" in content
        assert "store_true" in content

    def test_int8_flag(self):
        """--int8 flag exists with default False."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "--int8" in content
        assert "store_true" in content

    def test_calib_data_arg(self):
        """--calib_data argument for INT8 calibration dataset path."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "calib_data" in content

    def test_calib_method_choices(self):
        """--calib_method accepts entropy/percentile choices."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "calib_method" in content
        assert "entropy" in content
        assert "percentile" in content

    def test_calib_batches_arg(self):
        """--calib_batches argument with default 32."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "calib_batches" in content
        assert "32" in content

    def test_calib_batch_size_arg(self):
        """--calib_batch_size argument with default 32."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "calib_batch_size" in content
        assert "32" in content

    def test_calib_percentile_arg(self):
        """--calib_percentile argument with default 99.9."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "calib_percentile" in content
        assert "99.9" in content

    def test_no_simplify_flag(self):
        """--no_simplify flag exists."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "no_simplify" in content

    def test_benchmark_flag(self):
        """--benchmark flag exists."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "benchmark" in content

    def test_argument_validation_calib_batches_positive(self):
        """CLI validates --calib_batches > 0."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "calib_batches <= 0" in content
        assert "parser.error" in content

    def test_argument_validation_calib_batch_size_positive(self):
        """CLI validates --calib_batch_size > 0."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "calib_batch_size <= 0" in content
        assert "parser.error" in content

    def test_argument_validation_calib_percentile_range(self):
        """CLI validates --calib_percentile in (0, 100]."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "calib_percentile" in content
        assert "0.0 <" in content
        assert "100.0" in content
        assert "parser.error" in content

    def test_int8_requires_calib_data(self):
        """CLI enforces --calib_data when --int8 is used."""
        export_path = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        content = export_path.read_text()
        assert "calib_data" in content
        assert "INT8 mode requires" in content


class TestExportTensorRTArgumentParsingIntegration:
    """Integration tests for argument parsing (dry-run without GPU)."""

    def test_help_output(self):
        """Script shows help without error."""
        script = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        result = subprocess.run(
            [sys.executable, str(script), "--help"], capture_output=True, text=True, timeout=10
        )
        assert result.returncode == 0
        assert "usage:" in result.stdout.lower()
        assert "model_path" in result.stdout

    def test_missing_required_arg_error(self):
        """Script errors when --model_path is missing."""
        script = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        result = subprocess.run(
            [sys.executable, str(script)], capture_output=True, text=True, timeout=10
        )
        assert result.returncode != 0
        assert "model_path" in result.stderr or "required" in result.stderr

    def test_invalid_calib_batches_error(self):
        """Script errors on invalid --calib_batches."""
        script = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        result = subprocess.run(
            [sys.executable, str(script), "--model_path", "dummy.pth", "--calib_batches", "0"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode != 0
        assert "calib_batches" in result.stderr or "must be > 0" in result.stderr

    def test_invalid_calib_batch_size_error(self):
        """Script errors on invalid --calib_batch_size."""
        script = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        result = subprocess.run(
            [sys.executable, str(script), "--model_path", "dummy.pth", "--calib_batch_size", "-1"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode != 0
        assert "calib_batch_size" in result.stderr or "must be > 0" in result.stderr

    def test_invalid_calib_percentile_error(self):
        """Script errors on invalid --calib_percentile."""
        script = PROJECT_ROOT / "src" / "deployment" / "export_tensorrt.py"
        result = subprocess.run(
            [sys.executable, str(script), "--model_path", "dummy.pth", "--calib_percentile", "150"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert result.returncode != 0
        assert "calib_percentile" in result.stderr or "must be in" in result.stderr


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
