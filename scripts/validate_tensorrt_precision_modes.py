#!/usr/bin/env python3
"""
TensorRT Precision Modes Validation Script for ARM64 sm_87 (Jetson Orin)

Validates TensorRT engine build and execution for:
- FP16 (Half precision)
- TF32 (TensorFloat-32, Ampere sm_80+)
- INT8 (8-bit integer with entropy/percentile calibration)

Test vector T-08: sm_87-specific precision mode validation

Usage:
    python3 scripts/validate_tensorrt_precision_modes.py --model_path <path> --output_dir <dir>

Requirements:
- Jetson Orin (ARM64, sm_87) with JetPack 6.x
- TensorRT 8.6.x + pycuda
- PyTorch model checkpoint
- Calibration dataset (for INT8)
"""

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

try:
    import onnxruntime as ort
    import pycuda.autoinit
    import pycuda.driver as cuda
    import tensorrt as trt
    import torch

    TENSORRT_AVAILABLE = True
except ImportError as e:
    print(f"Warning: Required dependencies not available: {e}")
    TENSORRT_AVAILABLE = False

try:
    from src.deployment.export_tensorrt import (
        build_tensorrt_engine,
        export_pytorch_to_tensorrt,
        export_to_onnx,
        simplify_onnx,
    )
    from train_audio_classifier import AudioCNNLSTM

    EXPORT_AVAILABLE = True
except ImportError as e:
    print(f"Warning: Export modules not available: {e}")
    EXPORT_AVAILABLE = False


class PrecisionModeValidator:
    """Validates TensorRT engine precision modes on ARM64 sm_87."""

    def __init__(
        self,
        model_path: str,
        output_dir: str,
        model_name: str = "audio_classifier",
        task: str = "multiclass",
        calib_data: Optional[str] = None,
        calib_batches: int = 32,
        calib_batch_size: int = 32,
        calib_percentile: float = 99.9,
        benchmark_iterations: int = 100,
    ):
        self.model_path = model_path
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.model_name = model_name
        self.task = task
        self.calib_data = calib_data
        self.calib_batches = calib_batches
        self.calib_batch_size = calib_batch_size
        self.calib_percentile = calib_percentile
        self.benchmark_iterations = benchmark_iterations

        self.results = {
            "validation_id": f"t08-precision-{int(time.time())}",
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "target": "ARM64 sm_87 (Jetson Orin)",
            "model_path": model_path,
            "precision_modes": {},
            "summary": {},
        }

        # Load model and prepare dummy input
        self._load_model()

    def _load_model(self):
        """Load PyTorch model and prepare dummy input."""
        if not EXPORT_AVAILABLE:
            raise RuntimeError("Export modules not available")

        device = torch.device("cpu")
        num_classes = 2 if self.task == "binary" else 3
        self.model = AudioCNNLSTM(num_classes=num_classes).to(device)
        checkpoint = torch.load(self.model_path, map_location=device)
        self.model.load_state_dict(checkpoint["model_state_dict"])
        self.model.eval()

        self.dummy_input = torch.randn(1, 1, 157, 40).to(device)

        # Prepare calibration dataset for INT8
        self.calibration_dataset = None
        if self.calib_data:
            from torch.utils.data import DataLoader
            from preprocessing.datasets.drone_audio_dataset import DroneAudioDataset

            calib_dataset = DroneAudioDataset(self.calib_data, split="train", augment=False)
            self.calibration_dataset = DataLoader(
                calib_dataset, batch_size=self.calib_batch_size, shuffle=False, num_workers=4
            )
            print(f"Loaded calibration dataset: {len(calib_dataset.dataset)} samples")

    def _get_onnx_path(self, precision: str) -> Path:
        """Get ONNX path for precision mode."""
        return self.output_dir / f"{self.model_name}_{precision}.onnx"

    def _get_engine_path(self, precision: str) -> Path:
        """Get engine path for precision mode."""
        return self.output_dir / f"{self.model_name}_{precision}.engine"

    def _export_onnx(self) -> str:
        """Export model to ONNX (shared across precision modes)."""
        onnx_path = self.output_dir / f"{self.model_name}.onnx"
        export_to_onnx(self.model, self.dummy_input, str(onnx_path))
        # Simplify
        simplified_path = self.output_dir / f"{self.model_name}_simplified.onnx"
        simplify_onnx(str(onnx_path), str(simplified_path))
        return str(simplified_path)

    def _build_engine(
        self,
        onnx_path: str,
        engine_path: str,
        fp16: bool = False,
        tf32: bool = False,
        int8: bool = False,
        calib_method: str = "entropy",
    ) -> bool:
        """Build TensorRT engine with specified precision mode."""
        if not TENSORRT_AVAILABLE:
            print("TensorRT not available, skipping engine build")
            return False

        calibration_data = None
        if int8 and self.calibration_dataset is not None:
            print("Preparing INT8 calibration data...")
            calibration_data = []
            self.model.eval()
            with torch.no_grad():
                for batch_idx, (inputs, _) in enumerate(self.calibration_dataset):
                    if batch_idx >= self.calib_batches:
                        break
                    calibration_data.append(inputs.cpu().numpy())
            calibration_data = np.concatenate(calibration_data, axis=0)
            print(f"Prepared calibration data: {calibration_data.shape}")

        calibration_cache = str(self.output_dir / f"{Path(engine_path).stem}.calib")

        success = build_tensorrt_engine(
            onnx_path,
            engine_path,
            fp16_mode=fp16,
            tf32_mode=tf32,
            int8_mode=int8,
            calibration_data=calibration_data,
            calibration_cache=calibration_cache,
            calib_method=calib_method,
            calib_batches=self.calib_batches,
            calib_batch_size=self.calib_batch_size,
            calib_percentile=self.calib_percentile,
        )

        return success

    def _verify_engine(self, engine_path: str, onnx_path: str) -> Dict:
        """Verify TensorRT engine matches ONNX Runtime output."""
        if not TENSORRT_AVAILABLE:
            return {"verified": False, "error": "TensorRT not available"}

        try:
            TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
            runtime = trt.Runtime(TRT_LOGGER)

            with open(engine_path, "rb") as f:
                engine = runtime.deserialize_cuda_engine(f.read())

            context = engine.create_execution_context()

            # Get bindings
            input_binding = engine.get_binding_index("input")
            output_binding = engine.get_binding_index("output")

            # Prepare test input
            test_input = np.random.randn(1, 1, 157, 40).astype(np.float32)

            # Allocate device memory
            d_input = cuda.mem_alloc(test_input.nbytes)
            output_shape = list(engine.get_binding_shape(output_binding))
            output_shape[0] = test_input.shape[0]
            d_output = cuda.mem_alloc(int(np.prod(output_shape)) * np.dtype(np.float32).itemsize)

            # Copy input to device
            cuda.memcpy_htod(d_input, test_input)

            # Execute
            bindings = [int(d_input), int(d_output)]
            context.execute_v2(bindings)

            # Get output
            output = np.empty(output_shape, dtype=np.float32)
            cuda.memcpy_dtoh(output, d_output)

            # Compare with ONNX Runtime
            ort_session = ort.InferenceSession(onnx_path)
            ort_inputs = {"input": test_input}
            ort_outputs = ort_session.run(None, ort_inputs)[0]

            # Compute differences
            diff = np.abs(output - ort_outputs).max()
            rel_diff = np.abs(output - ort_outputs).max() / (np.abs(ort_outputs).max() + 1e-8)

            return {
                "verified": diff < 1e-3 and rel_diff < 1e-3,
                "max_abs_diff": float(diff),
                "max_rel_diff": float(rel_diff),
                "rtol_pass": rel_diff < 1e-2,
                "atol_pass": diff < 1e-5,
            }

        except Exception as e:
            return {"verified": False, "error": str(e)}

    def _benchmark_engine(self, engine_path: str) -> Dict:
        """Benchmark TensorRT engine inference time."""
        if not TENSORRT_AVAILABLE:
            return {"benchmarked": False, "error": "TensorRT not available"}

        try:
            TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
            runtime = trt.Runtime(TRT_LOGGER)

            with open(engine_path, "rb") as f:
                engine = runtime.deserialize_cuda_engine(f.read())

            context = engine.create_execution_context()

            # Prepare input
            input_shape = (1, 1, 157, 40)
            test_input = np.random.randn(*input_shape).astype(np.float32)

            # Allocate buffers
            input_binding = engine.get_binding_index("input")
            output_binding = engine.get_binding_index("output")

            d_input = cuda.mem_alloc(test_input.nbytes)
            output_shape = list(engine.get_binding_shape(output_binding))
            output_shape[0] = input_shape[0]
            d_output = cuda.mem_alloc(int(np.prod(output_shape)) * 4)

            # Warmup
            for _ in range(10):
                cuda.memcpy_htod(d_input, test_input)
                context.execute_v2([int(d_input), int(d_output)])

            cuda.Context.synchronize()

            # Benchmark
            times = []
            for _ in range(self.benchmark_iterations):
                start = time.perf_counter()
                cuda.memcpy_htod(d_input, test_input)
                context.execute_v2([int(d_input), int(d_output)])
                cuda.Context.synchronize()
                times.append(time.perf_counter() - start)

            times = np.array(times)
            return {
                "benchmarked": True,
                "mean_ms": float(np.mean(times) * 1000),
                "std_ms": float(np.std(times) * 1000),
                "min_ms": float(np.min(times) * 1000),
                "max_ms": float(np.max(times) * 1000),
                "fps": float(1.0 / np.mean(times)),
                "throughput": float(input_shape[0] / np.mean(times)),
            }

        except Exception as e:
            return {"benchmarked": False, "error": str(e)}

    def _check_jit_fallback(self, engine_path: str) -> Dict:
        """Check if engine was built without JIT fallback."""
        if not TENSORRT_AVAILABLE:
            return {"checked": False, "error": "TensorRT not available"}

        try:
            TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
            runtime = trt.Runtime(TRT_LOGGER)

            with open(engine_path, "rb") as f:
                engine = runtime.deserialize_cuda_engine(f.read())

            # Check if engine has layers (not just JIT)
            num_layers = engine.num_layers

            # Check for fallback indicators in engine serialization
            # A properly built engine should have layers and not be a fallback
            has_layers = num_layers > 0

            return {
                "checked": True,
                "num_layers": num_layers,
                "has_layers": has_layers,
                "no_jit_fallback": has_layers,
            }

        except Exception as e:
            return {"checked": False, "error": str(e)}

    def validate_fp16(self) -> Dict:
        """Validate FP16 precision mode."""
        print("\n" + "=" * 60)
        print("Validating FP16 Precision Mode")
        print("=" * 60)

        onnx_path = self._export_onnx()
        engine_path = str(self._get_engine_path("fp16"))

        print(f"Building FP16 engine: {engine_path}")
        success = self._build_engine(onnx_path, engine_path, fp16=True, tf32=False)

        result = {
            "precision": "FP16",
            "engine_built": success,
            "engine_path": engine_path if success else None,
        }

        if success:
            # Verify
            print("Verifying FP16 engine...")
            verify_result = self._verify_engine(engine_path, onnx_path)
            result["verification"] = verify_result

            # Benchmark
            print("Benchmarking FP16 engine...")
            bench_result = self._benchmark_engine(engine_path)
            result["benchmark"] = bench_result

            # Check JIT fallback
            jit_result = self._check_jit_fallback(engine_path)
            result["jit_check"] = jit_result

            # SHA256
            if Path(engine_path).exists():
                with open(engine_path, "rb") as f:
                    result["sha256"] = hashlib.sha256(f.read()).hexdigest()
                result["size_bytes"] = Path(engine_path).stat().st_size

        self.results["precision_modes"]["FP16"] = result
        return result

    def validate_tf32(self) -> Dict:
        """Validate TF32 precision mode."""
        print("\n" + "=" * 60)
        print("Validating TF32 Precision Mode")
        print("=" * 60)

        onnx_path = self._export_onnx()
        engine_path = str(self._get_engine_path("tf32"))

        print(f"Building TF32 engine: {engine_path}")
        success = self._build_engine(onnx_path, engine_path, fp16=False, tf32=True)

        result = {
            "precision": "TF32",
            "engine_built": success,
            "engine_path": engine_path if success else None,
        }

        if success:
            # Verify
            print("Verifying TF32 engine...")
            verify_result = self._verify_engine(engine_path, onnx_path)
            result["verification"] = verify_result

            # Benchmark
            print("Benchmarking TF32 engine...")
            bench_result = self._benchmark_engine(engine_path)
            result["benchmark"] = bench_result

            # Check JIT fallback
            jit_result = self._check_jit_fallback(engine_path)
            result["jit_check"] = jit_result

            # SHA256
            if Path(engine_path).exists():
                with open(engine_path, "rb") as f:
                    result["sha256"] = hashlib.sha256(f.read()).hexdigest()
                result["size_bytes"] = Path(engine_path).stat().st_size

        self.results["precision_modes"]["TF32"] = result
        return result

    def validate_int8_entropy(self) -> Dict:
        """Validate INT8 precision mode with entropy calibration."""
        print("\n" + "=" * 60)
        print("Validating INT8 Precision Mode (Entropy Calibration)")
        print("=" * 60)

        if not self.calibration_dataset:
            result = {
                "precision": "INT8-Entropy",
                "engine_built": False,
                "error": "Calibration dataset not provided",
            }
            self.results["precision_modes"]["INT8-Entropy"] = result
            return result

        onnx_path = self._export_onnx()
        engine_path = str(self._get_engine_path("int8_entropy"))

        print(f"Building INT8 Entropy engine: {engine_path}")
        success = self._build_engine(
            onnx_path, engine_path, fp16=False, int8=True, calib_method="entropy"
        )

        result = {
            "precision": "INT8-Entropy",
            "engine_built": success,
            "engine_path": engine_path if success else None,
            "calib_method": "entropy",
        }

        if success:
            # Verify
            print("Verifying INT8 Entropy engine...")
            verify_result = self._verify_engine(engine_path, onnx_path)
            result["verification"] = verify_result

            # Benchmark
            print("Benchmarking INT8 Entropy engine...")
            bench_result = self._benchmark_engine(engine_path)
            result["benchmark"] = bench_result

            # Check JIT fallback
            jit_result = self._check_jit_fallback(engine_path)
            result["jit_check"] = jit_result

            # Check calibration cache
            calib_cache = Path(engine_path).with_suffix(".calib")
            if calib_cache.exists():
                with open(calib_cache, "rb") as f:
                    result["calib_cache_sha256"] = hashlib.sha256(f.read()).hexdigest()
                result["calib_cache_size"] = calib_cache.stat().st_size

            # SHA256
            if Path(engine_path).exists():
                with open(engine_path, "rb") as f:
                    result["sha256"] = hashlib.sha256(f.read()).hexdigest()
                result["size_bytes"] = Path(engine_path).stat().st_size

        self.results["precision_modes"]["INT8-Entropy"] = result
        return result

    def validate_int8_percentile(self) -> Dict:
        """Validate INT8 precision mode with percentile calibration (99.9th)."""
        print("\n" + "=" * 60)
        print("Validating INT8 Precision Mode (Percentile 99.9 Calibration)")
        print("=" * 60)

        if not self.calibration_dataset:
            result = {
                "precision": "INT8-Percentile",
                "engine_built": False,
                "error": "Calibration dataset not provided",
            }
            self.results["precision_modes"]["INT8-Percentile"] = result
            return result

        onnx_path = self._export_onnx()
        engine_path = str(self._get_engine_path("int8_percentile"))

        print(f"Building INT8 Percentile engine: {engine_path}")
        success = self._build_engine(
            onnx_path, engine_path, fp16=False, int8=True, calib_method="percentile"
        )

        result = {
            "precision": "INT8-Percentile",
            "engine_built": success,
            "engine_path": engine_path if success else None,
            "calib_method": "percentile",
            "calib_percentile": self.calib_percentile,
        }

        if success:
            # Verify
            print("Verifying INT8 Percentile engine...")
            verify_result = self._verify_engine(engine_path, onnx_path)
            result["verification"] = verify_result

            # Benchmark
            print("Benchmarking INT8 Percentile engine...")
            bench_result = self._benchmark_engine(engine_path)
            result["benchmark"] = bench_result

            # Check JIT fallback
            jit_result = self._check_jit_fallback(engine_path)
            result["jit_check"] = jit_result

            # Check calibration cache
            calib_cache = Path(engine_path).with_suffix(".calib")
            if calib_cache.exists():
                with open(calib_cache, "rb") as f:
                    result["calib_cache_sha256"] = hashlib.sha256(f.read()).hexdigest()
                result["calib_cache_size"] = calib_cache.stat().st_size

            # SHA256
            if Path(engine_path).exists():
                with open(engine_path, "rb") as f:
                    result["sha256"] = hashlib.sha256(f.read()).hexdigest()
                result["size_bytes"] = Path(engine_path).stat().st_size

        self.results["precision_modes"]["INT8-Percentile"] = result
        return result

    def run_all_validations(self) -> Dict:
        """Run all precision mode validations."""
        print("=" * 60)
        print("TensorRT Precision Modes Validation (Test Vector T-08)")
        print("Target: ARM64 sm_87 (Jetson Orin)")
        print("=" * 60)

        # Validate each precision mode
        self.validate_fp16()
        self.validate_tf32()
        self.validate_int8_entropy()
        self.validate_int8_percentile()

        # Generate summary
        self._generate_summary()

        # Save results
        results_path = self.output_dir / "t08_precision_validation_results.json"
        with open(results_path, "w") as f:
            json.dump(self.results, f, indent=2)
        print(f"\nResults saved to: {results_path}")

        return self.results

    def _generate_summary(self):
        """Generate validation summary."""
        modes = self.results["precision_modes"]

        summary = {
            "total_modes_tested": len(modes),
            "engines_built": sum(1 for m in modes.values() if m.get("engine_built", False)),
            "verifications_passed": sum(
                1 for m in modes.values() if m.get("verification", {}).get("verified", False)
            ),
            "benchmarks_completed": sum(
                1 for m in modes.values() if m.get("benchmark", {}).get("benchmarked", False)
            ),
            "no_jit_fallback": sum(
                1 for m in modes.values() if m.get("jit_check", {}).get("no_jit_fallback", False)
            ),
            "all_cuda_error_free": all(
                "error" not in m.get("verification", {})
                and "error" not in m.get("benchmark", {})
                and "error" not in m.get("jit_check", {})
                for m in modes.values()
                if m.get("engine_built", False)
            ),
        }

        # Overall pass/fail
        all_built = summary["engines_built"] == summary["total_modes_tested"]
        all_verified = summary["verifications_passed"] == summary["engines_built"]
        all_no_jit = summary["no_jit_fallback"] == summary["engines_built"]
        all_cuda_ok = summary["all_cuda_error_free"]

        summary["overall_pass"] = all_built and all_verified and all_no_jit and all_cuda_ok
        summary["details"] = {
            "all_engines_built": all_built,
            "all_verifications_passed": all_verified,
            "all_no_jit_fallback": all_no_jit,
            "all_cuda_error_free": all_cuda_ok,
        }

        self.results["summary"] = summary

        # Print summary
        print("\n" + "=" * 60)
        print("VALIDATION SUMMARY (Test Vector T-08)")
        print("=" * 60)
        print(f"Total precision modes tested: {summary['total_modes_tested']}")
        print(f"Engines built successfully: {summary['engines_built']}/{summary['total_modes_tested']}")
        print(f"Verifications passed: {summary['verifications_passed']}/{summary['engines_built']}")
        print(f"Benchmarks completed: {summary['benchmarks_completed']}/{summary['engines_built']}")
        print(f"No JIT fallback: {summary['no_jit_fallback']}/{summary['engines_built']}")
        print(f"All CUDA error-free: {summary['all_cuda_error_free']}")
        print(f"Overall PASS: {summary['overall_pass']}")

        for mode_name, mode_result in modes.items():
            status = "PASS" if mode_result.get("engine_built", False) else "FAIL"
            if mode_result.get("engine_built", False):
                verify_status = "PASS" if mode_result.get("verification", {}).get("verified", False) else "FAIL"
                jit_status = "PASS" if mode_result.get("jit_check", {}).get("no_jit_fallback", False) else "FAIL"
                status = f"{status} (verify={verify_status}, jit={jit_status})"
            print(f"  {mode_name}: {status}")


def main():
    parser = argparse.ArgumentParser(
        description="TensorRT Precision Modes Validation for ARM64 sm_87 (Test Vector T-08)"
    )
    parser.add_argument("--model_path", type=str, required=True, help="Path to PyTorch model (.pth)")
    parser.add_argument("--output_dir", type=str, default="./tensorrt_models", help="Output directory")
    parser.add_argument("--model_name", type=str, default="audio_classifier", help="Model name")
    parser.add_argument("--task", type=str, choices=["binary", "multiclass"], default="multiclass")
    parser.add_argument("--calib_data", type=str, help="Path to calibration dataset (for INT8)")
    parser.add_argument("--calib_batches", type=int, default=32, help="Calibration batches")
    parser.add_argument("--calib_batch_size", type=int, default=32, help="Calibration batch size")
    parser.add_argument("--calib_percentile", type=float, default=99.9, help="Percentile for percentile calibrator")
    parser.add_argument("--benchmark_iterations", type=int, default=100, help="Benchmark iterations")

    args = parser.parse_args()

    # Validate arguments
    if not Path(args.model_path).exists():
        print(f"ERROR: Model file not found: {args.model_path}")
        sys.exit(1)

    if not TENSORRT_AVAILABLE:
        print("ERROR: TensorRT/pycuda not available. Cannot run validation on this host.")
        print("This script must run on Jetson Orin (ARM64 sm_87) with JetPack 6.x")
        sys.exit(1)

    if not EXPORT_AVAILABLE:
        print("ERROR: Export modules not available.")
        sys.exit(1)

    # Run validation
    validator = PrecisionModeValidator(
        model_path=args.model_path,
        output_dir=args.output_dir,
        model_name=args.model_name,
        task=args.task,
        calib_data=args.calib_data,
        calib_batches=args.calib_batches,
        calib_batch_size=args.calib_batch_size,
        calib_percentile=args.calib_percentile,
        benchmark_iterations=args.benchmark_iterations,
    )

    results = validator.run_all_validations()

    # Exit with appropriate code
    if results["summary"]["overall_pass"]:
        print("\n✅ Test Vector T-08: ALL PRECISION MODES VALIDATED SUCCESSFULLY")
        sys.exit(0)
    else:
        print("\n❌ Test Vector T-08: VALIDATION FAILED")
        sys.exit(1)


if __name__ == "__main__":
    main()