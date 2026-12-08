#!/usr/bin/env python3
"""
Q250-V3-Opti: Native INT8 Calibration Gate Validation
======================================================
Executes the native INT8 calibration pipeline for all target models on Jetson Orin.
Validates:
- Calibration accuracy (FP32/FP16 vs INT8 delta < 1%)
- Calibration time bounds
- Bitwise-deterministic outputs across runs
- Records calibration artifacts and metrics

Target Models:
- Binary Audio Classifier (checkpoints/binary/best_model.pth)
- Multiclass Audio Classifier (checkpoints/multiclass/best_model.pth)

Calibration Methods:
- Entropy (IInt8EntropyCalibrator2) - default
- Percentile 99.9th (IInt8MinMaxCalibrator)

Run on: Jetson Orin (sm_87, ARM64) with TensorRT
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple, Optional
import hashlib

import numpy as np

# Add project paths
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src" / "deployment"))
sys.path.insert(0, str(PROJECT_ROOT / "training_pipeline"))

try:
    import torch
    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False

try:
    import tensorrt as trt
    import pycuda.driver as cuda
    import pycuda.autoinit
    HAS_TENSORRT = True
except ImportError:
    HAS_TENSORRT = False
    print("WARNING: TensorRT not available. This script must run on Jetson Orin with TensorRT.")

try:
    import onnxruntime as ort
    HAS_ORT = True
except ImportError:
    HAS_ORT = False

# Conditional imports for TensorRT functions
if HAS_TENSORRT:
    from export_tensorrt import (
        export_to_onnx,
        simplify_onnx,
        build_tensorrt_engine,
        verify_tensorrt_engine,
        benchmark_tensorrt_engine,
        INT8Calibrator,
        PercentileCalibrator,
    )

# Lazy import for model
def _get_audio_cnn_lstm():
    if not HAS_TORCH:
        raise ImportError("PyTorch not available")
    from train_audio_classifier import AudioCNNLSTM
    return AudioCNNLSTM


# =============================================================================
# Configuration
# =============================================================================

MODEL_CONFIGS = {
    "binary": {
        "model_path": PROJECT_ROOT / "checkpoints" / "binary" / "best_model.pth",
        "num_classes": 2,
        "task": "binary",
        "model_name": "audio_classifier_binary",
    },
    "multiclass": {
        "model_path": PROJECT_ROOT / "checkpoints" / "multiclass" / "best_model.pth",
        "num_classes": 3,
        "task": "multiclass",
        "model_name": "audio_classifier_multiclass",
    },
}

CALIBRATION_CONFIG = {
    "calib_batches": 32,
    "calib_batch_size": 32,
    "calib_percentile": 99.9,
    "workspace_size": 1 << 30,  # 1GB
}

# Accuracy thresholds
RTOL_THRESHOLD = 1e-2   # 1% relative tolerance
ATOL_THRESHOLD = 1e-3   # 0.001 absolute tolerance
DETERMINISM_THRESHOLD = 0.0  # Bitwise identical = 0 difference

# Calibration time bounds (seconds)
CALIBRATION_TIME_BOUNDS = {
    "entropy": 300,    # 5 minutes max
    "percentile": 300, # 5 minutes max
}

# Test inputs for validation
NUM_VALIDATION_SAMPLES = 20
VALIDATION_SEED = 42


# =============================================================================
# Helper Functions
# =============================================================================

def load_model(config: Dict) -> torch.nn.Module:
    """Load PyTorch model from checkpoint."""
    AudioCNNLSTM = _get_audio_cnn_lstm()
    device = torch.device("cpu")
    model = AudioCNNLSTM(num_classes=config["num_classes"]).to(device)
    checkpoint = torch.load(config["model_path"], map_location=device)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()
    return model


def prepare_calibration_dataset(config: Dict) -> List[np.ndarray]:
    """
    Prepare calibration dataset from training data.
    Uses the calibration_data.npy if available, otherwise generates synthetic.
    """
    calibration_data_path = PROJECT_ROOT / "calibration_data" / "calibration_data.npy"
    
    if calibration_data_path.exists():
        print(f"Loading calibration data from {calibration_data_path}")
        data = np.load(calibration_data_path)
        # Ensure correct shape: (N, 1, 157, 40)
        if data.ndim == 3:
            data = data[:, np.newaxis, :, :]
        # Use required number of samples
        num_samples = CALIBRATION_CONFIG["calib_batches"] * CALIBRATION_CONFIG["calib_batch_size"]
        return data[:num_samples]
    else:
        print("Calibration data not found, generating synthetic data...")
        rng = np.random.RandomState(VALIDATION_SEED)
        num_samples = CALIBRATION_CONFIG["calib_batches"] * CALIBRATION_CONFIG["calib_batch_size"]
        data = rng.randn(num_samples, 1, 157, 40).astype(np.float32)
        return np.clip(data, -1.0, 1.0)


def generate_test_inputs(num_samples: int = NUM_VALIDATION_SAMPLES) -> List[np.ndarray]:
    """Generate deterministic test inputs for validation."""
    rng = np.random.RandomState(VALIDATION_SEED)
    inputs = rng.randn(num_samples, 1, 157, 40).astype(np.float32)
    return [np.clip(x, -1.0, 1.0) for x in inputs]


def run_inference(engine_path: str, test_input: np.ndarray) -> np.ndarray:
    """Run inference on TensorRT engine."""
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


def compute_sha256(filepath: Path) -> str:
    """Compute SHA256 hash of file."""
    sha256_hash = hashlib.sha256()
    with open(filepath, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


def compare_outputs(fp16_output: np.ndarray, int8_output: np.ndarray) -> Tuple[float, float]:
    """Compare FP16 and INT8 outputs, return (max_abs_diff, max_rel_diff)."""
    abs_diff = np.abs(fp16_output - int8_output).max()
    rel_diff = abs_diff / (np.abs(fp16_output).max() + 1e-8)
    return abs_diff, rel_diff


def verify_bitwise_determinism(engine_path: str, test_inputs: List[np.ndarray], num_runs: int = 3) -> bool:
    """Verify engine produces bitwise-identical outputs across multiple runs."""
    print(f"  Verifying bitwise determinism across {num_runs} runs...")
    
    # Run first time to get baseline outputs
    baseline_outputs = []
    for test_input in test_inputs:
        test_input = test_input[np.newaxis, ...]
        output = run_inference(engine_path, test_input)
        baseline_outputs.append(output)
    
    # Run additional times and compare
    for run_idx in range(1, num_runs):
        for i, test_input in enumerate(test_inputs):
            test_input = test_input[np.newaxis, ...]
            output = run_inference(engine_path, test_input)
            if not np.array_equal(output, baseline_outputs[i]):
                print(f"    FAIL: Run {run_idx+1}, sample {i} - outputs differ!")
                diff = np.abs(output - baseline_outputs[i]).max()
                print(f"      Max difference: {diff}")
                return False
    
    print(f"    PASS: All {num_runs} runs produced bitwise-identical outputs")
    return True


# =============================================================================
# Main Validation Pipeline
# =============================================================================

def validate_model(config: Dict, output_dir: Path, calibration_data: np.ndarray,
                   test_inputs: List[np.ndarray]) -> Dict:
    """
    Validate INT8 calibration for a single model.
    Returns validation results dictionary.
    """
    model_name = config["model_name"]
    results = {
        "model": model_name,
        "task": config["task"],
        "num_classes": config["num_classes"],
        "fp16_engine": None,
        "int8_entropy": {},
        "int8_percentile": {},
        "overall_pass": False,
    }
    
    print(f"\n{'='*60}")
    print(f"Validating: {model_name} ({config['task']}, {config['num_classes']} classes)")
    print(f"{'='*60}")
    
    # Paths
    onnx_path = output_dir / f"{model_name}.onnx"
    simplified_onnx = output_dir / f"{model_name}_simplified.onnx"
    fp16_engine = output_dir / f"{model_name}_fp16.engine"
    entropy_engine = output_dir / f"{model_name}_int8_entropy.engine"
    percentile_engine = output_dir / f"{model_name}_int8_percentile.engine"
    entropy_cache = output_dir / f"{model_name}_entropy.calib"
    percentile_cache = output_dir / f"{model_name}_percentile.calib"
    
    # Load model
    model = load_model(config)
    dummy_input = torch.randn(1, 1, 157, 40)
    
    # -------------------------------------------------------------------------
    # Step 1: Export to ONNX
    # -------------------------------------------------------------------------
    print(f"\n[1/6] Exporting to ONNX: {onnx_path}")
    export_to_onnx(model, dummy_input, str(onnx_path))
    simplify_onnx(str(onnx_path), str(simplified_onnx))
    print(f"  ONNX exported and simplified")
    
    # -------------------------------------------------------------------------
    # Step 2: Build FP16 Engine (baseline)
    # -------------------------------------------------------------------------
    print(f"\n[2/6] Building FP16 Engine (baseline): {fp16_engine}")
    start = time.time()
    success = build_tensorrt_engine(
        str(simplified_onnx),
        str(fp16_engine),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=False,
        workspace_size=CALIBRATION_CONFIG["workspace_size"],
    )
    fp16_build_time = time.time() - start
    
    if not success or not fp16_engine.exists():
        results["fp16_engine"] = {"status": "FAILED", "error": "FP16 engine build failed"}
        return results
    
    fp16_size = fp16_engine.stat().st_size
    fp16_sha256 = compute_sha256(fp16_engine)
    print(f"  FP16 engine built in {fp16_build_time:.1f}s ({fp16_size/1024/1024:.1f} MB)")
    print(f"  SHA256: {fp16_sha256}")
    
    results["fp16_engine"] = {
        "path": str(fp16_engine),
        "size_mb": fp16_size / 1024 / 1024,
        "sha256": fp16_sha256,
        "build_time_s": fp16_build_time,
        "status": "SUCCESS",
    }
    
    # -------------------------------------------------------------------------
    # Step 3: Build INT8 Engine (Entropy Calibration)
    # -------------------------------------------------------------------------
    print(f"\n[3/6] Building INT8 Engine (Entropy Calibration): {entropy_engine}")
    start = time.time()
    success = build_tensorrt_engine(
        str(simplified_onnx),
        str(entropy_engine),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calibration_data,
        calibration_cache=str(entropy_cache),
        calib_method="entropy",
        calib_batches=CALIBRATION_CONFIG["calib_batches"],
        calib_batch_size=CALIBRATION_CONFIG["calib_batch_size"],
        workspace_size=CALIBRATION_CONFIG["workspace_size"],
    )
    entropy_calib_time = time.time() - start
    
    if not success or not entropy_engine.exists():
        results["int8_entropy"] = {"status": "FAILED", "error": "Entropy INT8 engine build failed"}
    else:
        entropy_size = entropy_engine.stat().st_size
        entropy_sha256 = compute_sha256(entropy_engine)
        cache_size = entropy_cache.stat().st_size if entropy_cache.exists() else 0
        cache_sha256 = compute_sha256(entropy_cache) if entropy_cache.exists() else None
        print(f"  Entropy INT8 engine built in {entropy_calib_time:.1f}s ({entropy_size/1024/1024:.1f} MB)")
        print(f"  SHA256: {entropy_sha256}")
        print(f"  Cache: {cache_size} bytes, SHA256: {cache_sha256}")
        
        # Validate calibration time bound
        time_pass = entropy_calib_time < CALIBRATION_TIME_BOUNDS["entropy"]
        print(f"  Calibration time: {entropy_calib_time:.1f}s (bound: {CALIBRATION_TIME_BOUNDS['entropy']}s) - {'PASS' if time_pass else 'FAIL'}")
        
        results["int8_entropy"] = {
            "path": str(entropy_engine),
            "size_mb": entropy_size / 1024 / 1024,
            "sha256": entropy_sha256,
            "calibration_time_s": entropy_calib_time,
            "time_bound_pass": time_pass,
            "cache_path": str(entropy_cache),
            "cache_size_bytes": cache_size,
            "cache_sha256": cache_sha256,
            "status": "SUCCESS",
        }
    
    # -------------------------------------------------------------------------
    # Step 4: Build INT8 Engine (Percentile Calibration)
    # -------------------------------------------------------------------------
    print(f"\n[4/6] Building INT8 Engine (Percentile 99.9th Calibration): {percentile_engine}")
    start = time.time()
    success = build_tensorrt_engine(
        str(simplified_onnx),
        str(percentile_engine),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calibration_data,
        calibration_cache=str(percentile_cache),
        calib_method="percentile",
        calib_batches=CALIBRATION_CONFIG["calib_batches"],
        calib_batch_size=CALIBRATION_CONFIG["calib_batch_size"],
        calib_percentile=CALIBRATION_CONFIG["calib_percentile"],
        workspace_size=CALIBRATION_CONFIG["workspace_size"],
    )
    percentile_calib_time = time.time() - start
    
    if not success or not percentile_engine.exists():
        results["int8_percentile"] = {"status": "FAILED", "error": "Percentile INT8 engine build failed"}
    else:
        percentile_size = percentile_engine.stat().st_size
        percentile_sha256 = compute_sha256(percentile_engine)
        cache_size = percentile_cache.stat().st_size if percentile_cache.exists() else 0
        cache_sha256 = compute_sha256(percentile_cache) if percentile_cache.exists() else None
        print(f"  Percentile INT8 engine built in {percentile_calib_time:.1f}s ({percentile_size/1024/1024:.1f} MB)")
        print(f"  SHA256: {percentile_sha256}")
        print(f"  Cache: {cache_size} bytes, SHA256: {cache_sha256}")
        
        # Validate calibration time bound
        time_pass = percentile_calib_time < CALIBRATION_TIME_BOUNDS["percentile"]
        print(f"  Calibration time: {percentile_calib_time:.1f}s (bound: {CALIBRATION_TIME_BOUNDS['percentile']}s) - {'PASS' if time_pass else 'FAIL'}")
        
        results["int8_percentile"] = {
            "path": str(percentile_engine),
            "size_mb": percentile_size / 1024 / 1024,
            "sha256": percentile_sha256,
            "calibration_time_s": percentile_calib_time,
            "time_bound_pass": time_pass,
            "cache_path": str(percentile_cache),
            "cache_size_bytes": cache_size,
            "cache_sha256": cache_sha256,
            "status": "SUCCESS",
        }
    
    # -------------------------------------------------------------------------
    # Step 5: Validate Accuracy (FP16 vs INT8)
    # -------------------------------------------------------------------------
    print(f"\n[5/6] Validating Accuracy (FP16 vs INT8)...")
    
    accuracy_results = {}
    
    for calib_name, engine_path in [("entropy", entropy_engine), ("percentile", percentile_engine)]:
        if not engine_path.exists():
            accuracy_results[calib_name] = {"status": "SKIPPED", "reason": "Engine not built"}
            continue
        
        print(f"  Testing {calib_name} calibration...")
        max_abs_diff = 0.0
        max_rel_diff = 0.0
        sample_diffs = []
        
        for i, test_input in enumerate(test_inputs):
            test_input = test_input[np.newaxis, ...]
            fp16_out = run_inference(str(fp16_engine), test_input)
            int8_out = run_inference(str(engine_path), test_input)
            
            abs_diff, rel_diff = compare_outputs(fp16_out, int8_out)
            sample_diffs.append({"sample": i, "abs_diff": float(abs_diff), "rel_diff": float(rel_diff)})
            
            max_abs_diff = max(max_abs_diff, abs_diff)
            max_rel_diff = max(max_rel_diff, rel_diff)
            
            print(f"    Sample {i}: abs_diff={abs_diff:.6f}, rel_diff={rel_diff:.6f}")
        
        abs_pass = max_abs_diff < ATOL_THRESHOLD
        rel_pass = max_rel_diff < RTOL_THRESHOLD
        
        print(f"  Max absolute difference: {max_abs_diff:.6f} (threshold: {ATOL_THRESHOLD}) - {'PASS' if abs_pass else 'FAIL'}")
        print(f"  Max relative difference: {max_rel_diff:.6f} (threshold: {RTOL_THRESHOLD}) - {'PASS' if rel_pass else 'FAIL'}")
        
        accuracy_results[calib_name] = {
            "max_abs_diff": float(max_abs_diff),
            "max_rel_diff": float(max_rel_diff),
            "abs_threshold": ATOL_THRESHOLD,
            "rel_threshold": RTOL_THRESHOLD,
            "abs_pass": abs_pass,
            "rel_pass": rel_pass,
            "sample_diffs": sample_diffs,
            "status": "PASS" if (abs_pass and rel_pass) else "FAIL",
        }
    
    results["accuracy"] = accuracy_results
    
    # -------------------------------------------------------------------------
    # Step 6: Validate Bitwise Determinism
    # -------------------------------------------------------------------------
    print(f"\n[6/6] Validating Bitwise Determinism...")
    
    determinism_results = {}
    
    for calib_name, engine_path in [("entropy", entropy_engine), ("percentile", percentile_engine)]:
        if not engine_path.exists():
            determinism_results[calib_name] = {"status": "SKIPPED", "reason": "Engine not built"}
            continue
        
        det_pass = verify_bitwise_determinism(str(engine_path), test_inputs)
        determinism_results[calib_name] = {
            "pass": det_pass,
            "status": "PASS" if det_pass else "FAIL",
        }
    
    results["determinism"] = determinism_results
    
    # -------------------------------------------------------------------------
    # Overall Result
    # -------------------------------------------------------------------------
    all_passes = (
        results["fp16_engine"]["status"] == "SUCCESS" and
        results["int8_entropy"].get("status") == "SUCCESS" and
        results["int8_percentile"].get("status") == "SUCCESS" and
        results["int8_entropy"].get("time_bound_pass", False) and
        results["int8_percentile"].get("time_bound_pass", False) and
        all(r.get("status") == "PASS" for r in accuracy_results.values()) and
        all(r.get("pass", False) for r in determinism_results.values())
    )
    
    results["overall_pass"] = all_passes
    print(f"\n{'='*60}")
    print(f"Model {model_name}: {'PASS' if all_passes else 'FAIL'}")
    print(f"{'='*60}")
    
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Q250-V3-Opti Native INT8 Calibration Gate Validation"
    )
    parser.add_argument(
        "--output_dir",
        type=str,
        default=str(PROJECT_ROOT / "validation_results" / "int8_calibration_gate"),
        help="Output directory for engines and results",
    )
    parser.add_argument(
        "--models",
        nargs="+",
        choices=["binary", "multiclass", "all"],
        default=["all"],
        help="Models to validate",
    )
    parser.add_argument(
        "--skip_accuracy",
        action="store_true",
        help="Skip accuracy validation (FP16 vs INT8 comparison)",
    )
    parser.add_argument(
        "--skip_determinism",
        action="store_true",
        help="Skip bitwise determinism validation",
    )
    parser.add_argument(
        "--num_runs",
        type=int,
        default=3,
        help="Number of runs for determinism check",
    )
    
    args = parser.parse_args()
    
    if not HAS_TENSORRT:
        print("ERROR: TensorRT not available. This script must run on Jetson Orin with TensorRT.")
        sys.exit(1)
    
    if not HAS_TORCH:
        print("ERROR: PyTorch not available. Required for model loading.")
        sys.exit(1)
    
    # Verify GPU
    import pycuda.driver as cuda
    cuda.init()
    device = cuda.Device(0)
    print(f"GPU: {device.name()}")
    print(f"Compute Capability: {device.compute_capability()}")
    
    # Prepare output directory
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Prepare calibration data
    print("Preparing calibration data...")
    calibration_data = prepare_calibration_dataset(MODEL_CONFIGS["binary"])
    print(f"  Calibration data shape: {calibration_data.shape}")
    
    # Prepare test inputs
    print("Generating test inputs...")
    test_inputs = generate_test_inputs()
    print(f"  Test inputs: {len(test_inputs)} samples")
    
    # Select models
    models_to_validate = []
    if "all" in args.models:
        models_to_validate = ["binary", "multiclass"]
    else:
        models_to_validate = args.models
    
    # Run validation for each model
    all_results = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "host": os.uname().nodename,
        "gpu": device.name(),
        "compute_capability": device.compute_capability(),
        "config": {
            "calib_batches": CALIBRATION_CONFIG["calib_batches"],
            "calib_batch_size": CALIBRATION_CONFIG["calib_batch_size"],
            "calib_percentile": CALIBRATION_CONFIG["calib_percentile"],
            "rtol_threshold": RTOL_THRESHOLD,
            "atol_threshold": ATOL_THRESHOLD,
            "calibration_time_bounds": CALIBRATION_TIME_BOUNDS,
        },
        "models": {},
        "overall_pass": True,
    }
    
    for model_key in models_to_validate:
        config = MODEL_CONFIGS[model_key]
        model_results = validate_model(config, output_dir, calibration_data, test_inputs)
        all_results["models"][model_key] = model_results
        
        if not model_results["overall_pass"]:
            all_results["overall_pass"] = False
    
    # Save results
    results_file = output_dir / "int8_calibration_gate_results.json"
    with open(results_file, "w") as f:
        json.dump(all_results, f, indent=2)
    
    print(f"\n{'='*60}")
    print(f"INT8 CALIBRATION GATE VALIDATION COMPLETE")
    print(f"{'='*60}")
    print(f"Overall: {'PASS' if all_results['overall_pass'] else 'FAIL'}")
    print(f"Results saved to: {results_file}")
    
    # Print summary
    print("\nSummary:")
    for model_key, results in all_results["models"].items():
        status = "PASS" if results["overall_pass"] else "FAIL"
        print(f"  {model_key}: {status}")
        if "accuracy" in results:
            for calib, acc in results["accuracy"].items():
                print(f"    {calib}: abs={acc.get('max_abs_diff', 'N/A'):.6f}, rel={acc.get('max_rel_diff', 'N/A'):.6f}")
        if "determinism" in results:
            for calib, det in results["determinism"].items():
                print(f"    {calib} determinism: {'PASS' if det.get('pass') else 'FAIL'}")
    
    sys.exit(0 if all_results["overall_pass"] else 1)


if __name__ == "__main__":
    main()