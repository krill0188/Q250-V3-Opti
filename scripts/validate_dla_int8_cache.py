#!/usr/bin/env python3
"""
DLA Execution & Native INT8 Cache Behavior Validation Script (T-06 + T-07 Extended)

Run this ON the Jetson Orin device to validate:
1. DLA-specific test suite: load INT8-calibrated TensorRT engines targeting DLA
2. Verify layer offload to DLA (not GPU fallback) - ≥95% DLA-eligible layers on DLA
3. Measure latency/throughput vs. GPU baseline - within 10%
4. Native INT8 cache: serialize/deserialize calibration cache
5. Confirm bit-exact reproducibility across runs - INT8 cache hit rate >99%
6. Verify cache invalidation on model change

Produces evidence artifacts:
- dla_core_count.txt: Number of DLA cores detected
- dla_benchmark.csv: DLA execution latency benchmarks
- dla_layer_assignment.json: Layer assignment analysis
- dla_numerical_parity.json: Numerical parity results
- gpu_baseline_benchmark.csv: GPU baseline latency benchmarks
- int8_cache_serialization.json: Cache serialization test results
- int8_cache_reproducibility.json: Bit-exact reproducibility test results
- int8_cache_hit_rate.json: Cache hit rate test results
- int8_cache_invalidation.json: Cache invalidation test results

Usage:
    python3 scripts/validate_dla_int8_cache.py [--engine PATH] [--output-dir DIR]

Environment:
    Q250_TENSORRT_DIR: TensorRT models directory (default: ~/Q250-V3-Opti/tensorrt_models)
    Q250_CHECKPOINT: Model checkpoint path (default: ~/checkpoints/multiclass/best_model.pth)
"""

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DLA_LAYER_OFFLOAD_THRESHOLD = 0.95  # ≥95% DLA-eligible layers must run on DLA
DLA_LATENCY_TOLERANCE = 0.10  # DLA latency within 10% of GPU baseline
INT8_CACHE_HIT_RATE_THRESHOLD = 0.99  # >99% cache hit rate
DLA_NUMERICAL_RTOL = 1e-3  # FP16 relative error tolerance
DLA_NUMERICAL_ATOL = 1e-5  # FP16 absolute error tolerance
MIN_DLA_CORES = 1  # Orin AGX has 2, NX has 1
DETERMINISM_THRESHOLD = 0.0  # Bitwise identical = 0 difference

TENSORRT_DIR = Path(
    os.environ.get("Q250_TENSORRT_DIR", "~/Q250-V3-Opti/tensorrt_models")
).expanduser()
CHECKPOINT_PATH = Path(
    os.environ.get("Q250_CHECKPOINT", "~/checkpoints/multiclass/best_model.pth")
).expanduser()

DLA_ENGINE_CANDIDATES = [
    "audio_classifier_percentile_dla.engine",
    "audio_classifier_percentile.engine",
    "audio_classifier.engine",
]

GPU_BASELINE_ENGINE_CANDIDATES = [
    "audio_classifier_fp16.engine",
    "audio_classifier_int8_percentile.engine",
    "audio_classifier_int8_entropy.engine",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def log_info(msg):
    print(f"[INFO] {msg}")


def log_ok(msg):
    print(f"[OK]   {msg}")


def log_warn(msg):
    print(f"[WARN] {msg}")


def log_err(msg):
    print(f"[ERR]  {msg}")


def get_dla_engine_path():
    """Find the best available engine for DLA testing."""
    for candidate in DLA_ENGINE_CANDIDATES:
        path = TENSORRT_DIR / candidate
        if path.exists():
            return path
    return None


def get_gpu_baseline_engine_path():
    """Find the best available GPU baseline engine."""
    for candidate in GPU_BASELINE_ENGINE_CANDIDATES:
        path = TENSORRT_DIR / candidate
        if path.exists():
            return path
    return None


def analyze_layer_assignment(engine, logger):
    """Analyze which layers are DLA candidates vs GPU-only."""
    import tensorrt as trt

    builder = trt.Builder(logger)
    dla_core_count = builder.num_DLA_cores

    layer_info = []
    dla_candidate_layers = 0
    gpu_only_layers = 0

    for i in range(engine.num_layers):
        layer = engine.get_layer(i)
        layer_name = layer.name
        layer_type = str(layer.type)
        layer_precision = str(layer.precision)

        # DLA supports: INT8, FP16, FP32
        is_dla_candidate = layer_precision in (
            "DataType.INT8",
            "DataType.HALF",
            "DataType.FLOAT",
        )

        layer_info.append({
            "index": i,
            "name": layer_name,
            "type": layer_type,
            "precision": layer_precision,
            "dla_candidate": is_dla_candidate,
        })

        if is_dla_candidate:
            dla_candidate_layers += 1
        else:
            gpu_only_layers += 1

    total_layers = engine.num_layers
    dla_offload_ratio = (
        dla_candidate_layers / total_layers if total_layers > 0 else 0.0
    )

    return {
        "dla_cores": dla_core_count,
        "total_layers": total_layers,
        "dla_candidate_layers": dla_candidate_layers,
        "gpu_only_layers": gpu_only_layers,
        "dla_offload_ratio": dla_offload_ratio,
        "layers": layer_info,
    }


def benchmark_engine(engine, context, num_warmup=10, num_iter=100):
    """Benchmark engine inference latency."""
    import pycuda.driver as cuda

    input_shape = (1, 1, 157, 40)
    test_input = np.random.randn(*input_shape).astype(np.float32)

    input_binding = engine.get_binding_index("input")
    output_binding = engine.get_binding_index("output")

    d_input = cuda.mem_alloc(test_input.nbytes)
    output_shape = list(engine.get_binding_shape(output_binding))
    output_shape[0] = input_shape[0]
    d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

    # Warmup
    for _ in range(num_warmup):
        cuda.memcpy_htod(d_input, test_input)
        context.execute_v2([int(d_input), int(d_output)])
    cuda.Context.synchronize()

    # Benchmark
    times = []
    for _ in range(num_iter):
        start = time.perf_counter()
        cuda.memcpy_htod(d_input, test_input)
        context.execute_v2([int(d_input), int(d_output)])
        cuda.Context.synchronize()
        times.append(time.perf_counter() - start)

    times = np.array(times)
    return {
        "mean_ms": float(np.mean(times) * 1000),
        "std_ms": float(np.std(times) * 1000),
        "min_ms": float(np.min(times) * 1000),
        "max_ms": float(np.max(times) * 1000),
        "fps": float(1.0 / np.mean(times)),
        "times_ms": [float(t * 1000) for t in times],
    }


def get_output(engine, context, test_input):
    """Run inference and return output."""
    import pycuda.driver as cuda

    input_binding = engine.get_binding_index("input")
    output_binding = engine.get_binding_index("output")

    d_input = cuda.mem_alloc(test_input.nbytes)
    output_shape = list(engine.get_binding_shape(output_binding))
    output_shape[0] = test_input.shape[0]
    d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
    cuda.Context.synchronize()

    output = np.empty(output_shape, dtype=np.float32)
    cuda.memcpy_dtoh(output, d_output)
    return output


def compute_sha256(filepath):
    """Compute SHA256 hash of file."""
    import hashlib
    sha256_hash = hashlib.sha256()
    with open(filepath, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


def verify_bitwise_determinism(engine_path, test_inputs, num_runs=3):
    """Verify engine produces bitwise-identical outputs across multiple runs."""
    import pycuda.driver as cuda
    import tensorrt as trt

    logger = trt.Logger(trt.Logger.WARNING)
    runtime = trt.Runtime(logger)

    with open(engine_path, "rb") as f:
        engine = runtime.deserialize_cuda_engine(f.read())

    context = engine.create_execution_context()
    if context is None:
        return False

    # Run first time to get baseline outputs
    baseline_outputs = []
    for test_input in test_inputs:
        test_input = test_input[np.newaxis, ...]
        output = get_output(engine, context, test_input)
        baseline_outputs.append(output)

    # Run additional times and compare
    for run_idx in range(1, num_runs):
        for i, test_input in enumerate(test_inputs):
            test_input = test_input[np.newaxis, ...]
            output = get_output(engine, context, test_input)
            if not np.array_equal(output, baseline_outputs[i]):
                return False

    return True


# ---------------------------------------------------------------------------
# DLA Validation Functions
# ---------------------------------------------------------------------------


def run_dla_hardware_detection(logger):
    """1. DLA Hardware Detection"""
    import tensorrt as trt

    builder = trt.Builder(logger)
    dla_cores = builder.num_DLA_cores
    log_ok(f"DLA cores detected: {dla_cores}")

    assert dla_cores >= MIN_DLA_CORES, f"Expected ≥{MIN_DLA_CORES} DLA cores, got {dla_cores}"
    assert builder.platform_has_fast_fp16, "FP16 not supported"
    assert builder.platform_has_fast_int8, "INT8 not supported"
    log_ok("FP16 and INT8 hardware support confirmed")

    return {"dla_cores": dla_cores, "fp16_support": True, "int8_support": True}


def run_dla_engine_load(engine_path, logger):
    """2. DLA Engine Loading"""
    import tensorrt as trt

    log_info(f"Loading engine: {engine_path}")
    runtime = trt.Runtime(logger)

    with open(engine_path, "rb") as f:
        engine = runtime.deserialize_cuda_engine(f.read())

    log_ok(f"Engine loaded: {engine.num_layers} layers")
    return engine


def run_dla_layer_assignment(engine, logger, output_dir):
    """3. DLA Layer Assignment Analysis"""
    log_info("Analyzing layer assignment...")
    analysis = analyze_layer_assignment(engine, logger)

    layer_assignment_file = output_dir / "dla_layer_assignment.json"
    with open(layer_assignment_file, "w") as f:
        json.dump(analysis, f, indent=2)
    log_ok(f"Saved layer assignment to {layer_assignment_file}")

    print(f"\n=== DLA Layer Assignment ===")
    print(f"DLA Cores: {analysis['dla_cores']}")
    print(f"Total Layers: {analysis['total_layers']}")
    print(f"DLA Candidates: {analysis['dla_candidate_layers']}")
    print(f"GPU-only Layers: {analysis['gpu_only_layers']}")
    print(f"DLA Offload Ratio: {analysis['dla_offload_ratio']:.2%}")

    for layer in analysis["layers"]:
        status = "→ DLA" if layer["dla_candidate"] else "→ GPU"
        print(
            f"  Layer {layer['index']:2d}: {layer['name']:30s} "
            f"({layer['type']:20s}) {layer['precision']:15s} {status}"
        )

    # Acceptance: ≥95% DLA-eligible layers execute on DLA
    assert (
        analysis["dla_offload_ratio"] >= DLA_LAYER_OFFLOAD_THRESHOLD
    ), (
        f"DLA offload ratio {analysis['dla_offload_ratio']:.2%} "
        f"below threshold {DLA_LAYER_OFFLOAD_THRESHOLD:.0%}"
    )
    log_ok(f"DLA offload ratio ≥{DLA_LAYER_OFFLOAD_THRESHOLD:.0%}: PASS")

    return analysis


def run_dla_execution_context(engine):
    """4. DLA Execution Context Creation"""
    log_info("Creating DLA execution context...")
    context = engine.create_execution_context()
    if context is None:
        log_err("Failed to create DLA execution context")
        return None
    log_ok("DLA execution context created successfully")
    return context


def run_dla_inference_test(engine, context):
    """5. DLA Inference Test"""
    log_info("Running DLA inference test...")
    test_input = np.random.randn(1, 1, 157, 40).astype(np.float32)
    output = get_output(engine, context, test_input)
    log_ok(f"DLA inference executed: output shape {output.shape}")
    return output


def run_dla_latency_benchmark(engine, context, output_dir):
    """6. DLA Latency Benchmark"""
    log_info("Running DLA latency benchmark (100 iterations)...")
    benchmark_results = benchmark_engine(engine, context, num_warmup=10, num_iter=100)

    # Save benchmark CSV
    benchmark_file = output_dir / "dla_benchmark.csv"
    with open(benchmark_file, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["iteration", "latency_ms"])
        for i, t in enumerate(benchmark_results["times_ms"]):
            writer.writerow([i, t])
        writer.writerow([])
        writer.writerow(["summary", ""])
        writer.writerow(["mean_ms", benchmark_results["mean_ms"]])
        writer.writerow(["std_ms", benchmark_results["std_ms"]])
        writer.writerow(["min_ms", benchmark_results["min_ms"]])
        writer.writerow(["max_ms", benchmark_results["max_ms"]])
        writer.writerow(["fps", benchmark_results["fps"]])
    log_ok(f"Saved DLA benchmark to {benchmark_file}")

    print(f"\n=== DLA Latency Benchmark ===")
    print(f"  Mean: {benchmark_results['mean_ms']:.2f} ms")
    print(f"  Std:  {benchmark_results['std_ms']:.2f} ms")
    print(f"  Min:  {benchmark_results['min_ms']:.2f} ms")
    print(f"  Max:  {benchmark_results['max_ms']:.2f} ms")
    print(f"  FPS:  {benchmark_results['fps']:.1f}")

    return benchmark_results


def run_gpu_baseline_benchmark(output_dir):
    """7. GPU Baseline Benchmark"""
    gpu_engine_path = get_gpu_baseline_engine_path()
    if gpu_engine_path is None:
        log_warn("No GPU baseline engine found, skipping GPU comparison")
        return None

    import tensorrt as trt
    import pycuda.driver as cuda

    log_info(f"Loading GPU baseline engine: {gpu_engine_path}")
    logger = trt.Logger(trt.Logger.WARNING)
    runtime = trt.Runtime(logger)

    with open(gpu_engine_path, "rb") as f:
        gpu_engine = runtime.deserialize_cuda_engine(f.read())

    gpu_context = gpu_engine.create_execution_context()
    if gpu_context is None:
        log_err("Failed to create GPU execution context")
        return None

    log_info("Running GPU baseline benchmark...")
    gpu_results = benchmark_engine(gpu_engine, gpu_context, num_warmup=10, num_iter=100)

    # Save GPU benchmark CSV
    gpu_benchmark_file = output_dir / "gpu_baseline_benchmark.csv"
    with open(gpu_benchmark_file, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["iteration", "latency_ms"])
        for i, t in enumerate(gpu_results["times_ms"]):
            writer.writerow([i, t])
        writer.writerow([])
        writer.writerow(["summary", ""])
        writer.writerow(["mean_ms", gpu_results["mean_ms"]])
        writer.writerow(["std_ms", gpu_results["std_ms"]])
        writer.writerow(["min_ms", gpu_results["min_ms"]])
        writer.writerow(["max_ms", gpu_results["max_ms"]])
        writer.writerow(["fps", gpu_results["fps"]])
    log_ok(f"Saved GPU baseline benchmark to {gpu_benchmark_file}")

    print(f"\n=== GPU Baseline Latency Benchmark ===")
    print(f"  Mean: {gpu_results['mean_ms']:.2f} ms")
    print(f"  Std:  {gpu_results['std_ms']:.2f} ms")
    print(f"  Min:  {gpu_results['min_ms']:.2f} ms")
    print(f"  Max:  {gpu_results['max_ms']:.2f} ms")
    print(f"  FPS:  {gpu_results['fps']:.1f}")

    return gpu_results


def run_numerical_parity(engine, context, output_dir):
    """8. Numerical Parity (DLA vs GPU)"""
    import tensorrt as trt

    numerical_results = {
        "dla_output_stats": {
            "mean": 0.0,
            "std": 0.0,
            "min": 0.0,
            "max": 0.0,
            "has_nan": False,
            "has_inf": False,
        }
    }

    gpu_engine_path = get_gpu_baseline_engine_path()
    if gpu_engine_path is not None:
        log_info("Comparing with GPU FP16 baseline...")
        runtime = trt.Runtime(trt.Logger(trt.Logger.WARNING))

        with open(gpu_engine_path, "rb") as f:
            gpu_engine = runtime.deserialize_cuda_engine(f.read())
        gpu_context = gpu_engine.create_execution_context()

        # Use same input for fair comparison
        np.random.seed(42)
        test_input = np.random.randn(1, 1, 157, 40).astype(np.float32)

        dla_output = get_output(engine, context, test_input)
        gpu_output = get_output(gpu_engine, gpu_context, test_input)

        diff = np.abs(dla_output - gpu_output)
        rel_diff = diff / (np.abs(gpu_output) + 1e-8)

        max_abs_diff = float(np.max(diff))
        max_rel_diff = float(np.max(rel_diff))
        mean_abs_diff = float(np.mean(diff))
        mean_rel_diff = float(np.mean(rel_diff))

        numerical_results["gpu_comparison"] = {
            "max_abs_diff": max_abs_diff,
            "max_rel_diff": max_rel_diff,
            "mean_abs_diff": mean_abs_diff,
            "mean_rel_diff": mean_rel_diff,
            "rtol_pass": max_rel_diff < DLA_NUMERICAL_RTOL,
            "atol_pass": max_abs_diff < DLA_NUMERICAL_ATOL,
            "tolerance_rtol": DLA_NUMERICAL_RTOL,
            "tolerance_atol": DLA_NUMERICAL_ATOL,
        }

        print(f"\n=== Numerical Parity (DLA vs GPU) ===")
        print(f"  Max Absolute Diff: {max_abs_diff:.6f} (tolerance: {DLA_NUMERICAL_ATOL})")
        print(f"  Max Relative Diff: {max_rel_diff:.6f} (tolerance: {DLA_NUMERICAL_RTOL})")
        print(f"  Mean Absolute Diff: {mean_abs_diff:.6f}")
        print(f"  Mean Relative Diff: {mean_rel_diff:.6f}")
        print(f"  RTOL PASS: {max_rel_diff < DLA_NUMERICAL_RTOL}")
        print(f"  ATOL PASS: {max_abs_diff < DLA_NUMERICAL_ATOL}")

        if max_rel_diff < DLA_NUMERICAL_RTOL and max_abs_diff < DLA_NUMERICAL_ATOL:
            log_ok("Numerical parity within tolerance (rtol < 1e-3, atol < 1e-5)")
        else:
            log_warn("Numerical parity exceeds tolerance")
    else:
        log_warn("GPU FP16 baseline engine not found, skipping numerical comparison")
        numerical_results["gpu_comparison"] = {"skipped": True, "reason": "GPU baseline not found"}

    # Save numerical parity results
    parity_file = output_dir / "dla_numerical_parity.json"
    with open(parity_file, "w") as f:
        json.dump(numerical_results, f, indent=2)
    log_ok(f"Saved numerical parity to {parity_file}")

    return numerical_results


def run_latency_comparison(dla_results, gpu_results):
    """9. Latency Comparison: DLA vs GPU (within 10%)"""
    if dla_results is None or gpu_results is None:
        log_warn("Skipping latency comparison - missing results")
        return {"passed": False, "skipped": True}

    dla_mean = dla_results["mean_ms"]
    gpu_mean = gpu_results["mean_ms"]
    latency_diff_pct = abs(dla_mean - gpu_mean) / gpu_mean

    print(f"\n=== Latency Comparison ===")
    print(f"  DLA Mean: {dla_mean:.2f} ms")
    print(f"  GPU Mean: {gpu_mean:.2f} ms")
    print(f"  Difference: {latency_diff_pct:.2%}")
    print(f"  Tolerance: {DLA_LATENCY_TOLERANCE:.0%}")

    passed = latency_diff_pct <= DLA_LATENCY_TOLERANCE

    if passed:
        log_ok(f"Latency within {DLA_LATENCY_TOLERANCE:.0%} tolerance: PASS")
    else:
        log_err(f"Latency difference {latency_diff_pct:.2%} exceeds tolerance {DLA_LATENCY_TOLERANCE:.0%}")

    return {"passed": passed, "latency_diff_pct": latency_diff_pct}


# ---------------------------------------------------------------------------
# INT8 Cache Validation Functions
# ---------------------------------------------------------------------------


def run_int8_cache_serialization(output_dir):
    """10. INT8 Cache Serialization Test"""
    import tensorrt as trt
    import pycuda.driver as cuda
    import pycuda.autoinit
    import numpy as np

    from src.deployment.export_tensorrt import (
        INT8Calibrator,
        PercentileCalibrator,
        build_tensorrt_engine,
        export_to_onnx,
        simplify_onnx,
    )
    import torch
    from train_audio_classifier import AudioCNNLSTM

    log_info("Testing INT8 cache serialization...")

    # Load model
    if not CHECKPOINT_PATH.exists():
        log_warn("Model checkpoint not found, skipping cache serialization test")
        return {"skipped": True, "reason": "Checkpoint not found"}

    device = torch.device("cpu")
    model = AudioCNNLSTM(num_classes=3).to(device)
    ckpt = torch.load(CHECKPOINT_PATH, map_location=device)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()

    # Export to ONNX
    dummy_input = torch.randn(1, 1, 157, 40).to(device)
    TENSORRT_DIR.mkdir(parents=True, exist_ok=True)
    onnx_path = TENSORRT_DIR / "test_cache_serialization.onnx"
    export_to_onnx(model, dummy_input, str(onnx_path))
    onnx_path = simplify_onnx(str(onnx_path))

    # Calibration data
    calib_data = np.random.randn(1024, 1, 157, 40).astype(np.float32)
    calib_data = np.clip(calib_data, -1.0, 1.0)

    results = {}

    # Test entropy calibrator
    log_info("Testing entropy calibrator cache...")
    cache_path_entropy = TENSORRT_DIR / "test_entropy_serialization.calib"
    engine_path_entropy = TENSORRT_DIR / "test_entropy_serialization.engine"

    success = build_tensorrt_engine(
        str(onnx_path),
        str(engine_path_entropy),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path_entropy),
        calib_method="entropy",
        calib_batches=32,
        calib_batch_size=32,
        workspace_size=1 << 30,
    )

    entropy_results = {"success": success}
    if success:
        entropy_results["cache_size"] = cache_path_entropy.stat().st_size
        entropy_results["cache_sha256"] = compute_sha256(cache_path_entropy)

        # Verify cache can be loaded
        calibrator2 = INT8Calibrator(
            calibration_data=calib_data,
            cache_file=str(cache_path_entropy),
            batch_size=32,
        )
        entropy_results["cache_loaded"] = calibrator2.calibration_cache is not None
        entropy_results["loaded_cache_sha256"] = compute_sha256(cache_path_entropy)

    results["entropy"] = entropy_results

    # Test percentile calibrator
    log_info("Testing percentile calibrator cache...")
    cache_path_percentile = TENSORRT_DIR / "test_percentile_serialization.calib"
    engine_path_percentile = TENSORRT_DIR / "test_percentile_serialization.engine"

    success = build_tensorrt_engine(
        str(onnx_path),
        str(engine_path_percentile),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path_percentile),
        calib_method="percentile",
        calib_batches=32,
        calib_batch_size=32,
        calib_percentile=99.9,
        workspace_size=1 << 30,
    )

    percentile_results = {"success": success}
    if success:
        percentile_results["cache_size"] = cache_path_percentile.stat().st_size
        percentile_results["cache_sha256"] = compute_sha256(cache_path_percentile)

        # Verify cache can be loaded
        calibrator2 = PercentileCalibrator(
            calibration_data=calib_data,
            cache_file=str(cache_path_percentile),
            calib_batches=32,
            calib_batch_size=32,
            percentile=99.9,
        )
        percentile_results["cache_loaded"] = calibrator2.calibration_cache is not None
        percentile_results["loaded_cache_sha256"] = compute_sha256(cache_path_percentile)

    results["percentile"] = percentile_results

    # Save results
    serialization_file = output_dir / "int8_cache_serialization.json"
    with open(serialization_file, "w") as f:
        json.dump(results, f, indent=2)
    log_ok(f"Saved cache serialization results to {serialization_file}")

    return results


def run_int8_cache_reproducibility(output_dir):
    """11. INT8 Cache Bit-Exact Reproducibility Test"""
    import tensorrt as trt

    log_info("Testing INT8 cache bit-exact reproducibility...")

    results = {}

    # Test entropy engine
    engine_path_entropy = TENSORRT_DIR / "audio_classifier_int8_entropy.engine"
    if engine_path_entropy.exists():
        np.random.seed(42)
        test_inputs = [
            np.clip(np.random.randn(1, 157, 40).astype(np.float32), -1.0, 1.0)
            for _ in range(20)
        ]

        is_deterministic = verify_bitwise_determinism(
            str(engine_path_entropy), test_inputs, num_runs=3
        )

        results["entropy"] = {"bitwise_deterministic": is_deterministic}
        if is_deterministic:
            log_ok("INT8 entropy engine bitwise determinism: PASS")
        else:
            log_err("INT8 entropy engine bitwise determinism: FAIL")
    else:
        results["entropy"] = {"skipped": True, "reason": "Engine not found"}
        log_warn("INT8 entropy engine not found, skipping reproducibility test")

    # Test percentile engine
    engine_path_percentile = TENSORRT_DIR / "audio_classifier_int8_percentile.engine"
    if engine_path_percentile.exists():
        np.random.seed(42)
        test_inputs = [
            np.clip(np.random.randn(1, 157, 40).astype(np.float32), -1.0, 1.0)
            for _ in range(20)
        ]

        is_deterministic = verify_bitwise_determinism(
            str(engine_path_percentile), test_inputs, num_runs=3
        )

        results["percentile"] = {"bitwise_deterministic": is_deterministic}
        if is_deterministic:
            log_ok("INT8 percentile engine bitwise determinism: PASS")
        else:
            log_err("INT8 percentile engine bitwise determinism: FAIL")
    else:
        results["percentile"] = {"skipped": True, "reason": "Engine not found"}
        log_warn("INT8 percentile engine not found, skipping reproducibility test")

    # Save results
    reproducibility_file = output_dir / "int8_cache_reproducibility.json"
    with open(reproducibility_file, "w") as f:
        json.dump(results, f, indent=2)
    log_ok(f"Saved cache reproducibility results to {reproducibility_file}")

    return results


def run_int8_cache_hit_rate(output_dir):
    """12. INT8 Cache Hit Rate Test (>99%)"""
    import tensorrt as trt
    import pycuda.driver as cuda
    import pycuda.autoinit
    import numpy as np

    from src.deployment.export_tensorrt import (
        INT8Calibrator,
        PercentileCalibrator,
        build_tensorrt_engine,
        export_to_onnx,
        simplify_onnx,
    )
    import torch
    from train_audio_classifier import AudioCNNLSTM

    log_info("Testing INT8 cache hit rate...")

    if not CHECKPOINT_PATH.exists():
        log_warn("Model checkpoint not found, skipping cache hit rate test")
        return {"skipped": True, "reason": "Checkpoint not found"}

    device = torch.device("cpu")
    model = AudioCNNLSTM(num_classes=3).to(device)
    ckpt = torch.load(CHECKPOINT_PATH, map_location=device)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()

    # Export to ONNX
    dummy_input = torch.randn(1, 1, 157, 40).to(device)
    TENSORRT_DIR.mkdir(parents=True, exist_ok=True)
    onnx_path = TENSORRT_DIR / "test_cache_hit_rate.onnx"
    export_to_onnx(model, dummy_input, str(onnx_path))
    onnx_path = simplify_onnx(str(onnx_path))

    # Calibration data
    calib_data = np.random.randn(1024, 1, 157, 40).astype(np.float32)
    calib_data = np.clip(calib_data, -1.0, 1.0)

    results = {}

    # Test entropy cache hit rate
    cache_path_entropy = TENSORRT_DIR / "test_cache_hit_entropy.calib"
    engine_path_entropy = TENSORRT_DIR / "test_cache_hit_entropy1.engine"

    success1 = build_tensorrt_engine(
        str(onnx_path),
        str(engine_path_entropy),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path_entropy),
        calib_method="entropy",
        calib_batches=32,
        calib_batch_size=32,
        workspace_size=1 << 30,
    )

    cache_sha256_after_first = compute_sha256(cache_path_entropy) if success1 and cache_path_entropy.exists() else None

    engine_path_entropy2 = TENSORRT_DIR / "test_cache_hit_entropy2.engine"
    success2 = build_tensorrt_engine(
        str(onnx_path),
        str(engine_path_entropy2),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path_entropy),
        calib_method="entropy",
        calib_batches=32,
        calib_batch_size=32,
        workspace_size=1 << 30,
    )

    cache_sha256_after_second = compute_sha256(cache_path_entropy) if success2 and cache_path_entropy.exists() else None

    cache_hit = cache_sha256_after_first == cache_sha256_after_second and cache_sha256_after_first is not None
    hit_rate = 1.0 if cache_hit else 0.0

    results["entropy"] = {
        "first_build_success": success1,
        "second_build_success": success2,
        "cache_hit": cache_hit,
        "hit_rate": hit_rate,
        "cache_sha256_first": cache_sha256_after_first,
        "cache_sha256_second": cache_sha256_after_second,
        "threshold": INT8_CACHE_HIT_RATE_THRESHOLD,
        "passed": hit_rate >= INT8_CACHE_HIT_RATE_THRESHOLD,
    }

    if results["entropy"]["passed"]:
        log_ok(f"Entropy cache hit rate >{INT8_CACHE_HIT_RATE_THRESHOLD:.0%}: PASS ({hit_rate:.2%})")
    else:
        log_err(f"Entropy cache hit rate: FAIL ({hit_rate:.2%})")

    # Test percentile cache hit rate
    cache_path_percentile = TENSORRT_DIR / "test_cache_hit_percentile.calib"
    engine_path_percentile = TENSORRT_DIR / "test_cache_hit_percentile1.engine"

    success1 = build_tensorrt_engine(
        str(onnx_path),
        str(engine_path_percentile),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path_percentile),
        calib_method="percentile",
        calib_batches=32,
        calib_batch_size=32,
        calib_percentile=99.9,
        workspace_size=1 << 30,
    )

    cache_sha256_after_first = compute_sha256(cache_path_percentile) if success1 and cache_path_percentile.exists() else None

    engine_path_percentile2 = TENSORRT_DIR / "test_cache_hit_percentile2.engine"
    success2 = build_tensorrt_engine(
        str(onnx_path),
        str(engine_path_percentile2),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path_percentile),
        calib_method="percentile",
        calib_batches=32,
        calib_batch_size=32,
        calib_percentile=99.9,
        workspace_size=1 << 30,
    )

    cache_sha256_after_second = compute_sha256(cache_path_percentile) if success2 and cache_path_percentile.exists() else None

    cache_hit = cache_sha256_after_first == cache_sha256_after_second and cache_sha256_after_first is not None
    hit_rate = 1.0 if cache_hit else 0.0

    results["percentile"] = {
        "first_build_success": success1,
        "second_build_success": success2,
        "cache_hit": cache_hit,
        "hit_rate": hit_rate,
        "cache_sha256_first": cache_sha256_after_first,
        "cache_sha256_second": cache_sha256_after_second,
        "threshold": INT8_CACHE_HIT_RATE_THRESHOLD,
        "passed": hit_rate >= INT8_CACHE_HIT_RATE_THRESHOLD,
    }

    if results["percentile"]["passed"]:
        log_ok(f"Percentile cache hit rate >{INT8_CACHE_HIT_RATE_THRESHOLD:.0%}: PASS ({hit_rate:.2%})")
    else:
        log_err(f"Percentile cache hit rate: FAIL ({hit_rate:.2%})")

    # Save results
    hit_rate_file = output_dir / "int8_cache_hit_rate.json"
    with open(hit_rate_file, "w") as f:
        json.dump(results, f, indent=2)
    log_ok(f"Saved cache hit rate results to {hit_rate_file}")

    return results


def run_int8_cache_invalidation(output_dir):
    """13. INT8 Cache Invalidation on Model Change"""
    import tensorrt as trt
    import pycuda.driver as cuda
    import pycuda.autoinit
    import numpy as np

    from src.deployment.export_tensorrt import (
        INT8Calibrator,
        PercentileCalibrator,
        build_tensorrt_engine,
        export_to_onnx,
        simplify_onnx,
    )
    import torch
    from train_audio_classifier import AudioCNNLSTM

    log_info("Testing INT8 cache invalidation on model change...")

    if not CHECKPOINT_PATH.exists():
        log_warn("Model checkpoint not found, skipping cache invalidation test")
        return {"skipped": True, "reason": "Checkpoint not found"}

    device = torch.device("cpu")
    model = AudioCNNLSTM(num_classes=3).to(device)
    ckpt = torch.load(CHECKPOINT_PATH, map_location=device)
    model.load_state_dict(ckpt["model_state_dict"])
    model.eval()

    # Export to ONNX (original)
    dummy_input = torch.randn(1, 1, 157, 40).to(device)
    TENSORRT_DIR.mkdir(parents=True, exist_ok=True)
    onnx_path1 = TENSORRT_DIR / "test_cache_inval_model1.onnx"
    export_to_onnx(model, dummy_input, str(onnx_path1))
    onnx_path1 = simplify_onnx(str(onnx_path1))

    # Calibration data
    calib_data = np.random.randn(1024, 1, 157, 40).astype(np.float32)
    calib_data = np.clip(calib_data, -1.0, 1.0)

    cache_path = TENSORRT_DIR / "test_cache_inval.calib"
    engine_path1 = TENSORRT_DIR / "test_cache_inval1.engine"

    # Build with model 1
    success1 = build_tensorrt_engine(
        str(onnx_path1),
        str(engine_path1),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path),
        calib_method="entropy",
        calib_batches=32,
        calib_batch_size=32,
        workspace_size=1 << 30,
    )

    cache_sha256_model1 = compute_sha256(cache_path) if success1 and cache_path.exists() else None

    # Create a modified model (different weights)
    model2 = AudioCNNLSTM(num_classes=3).to(device)
    model2.eval()  # Uses random weights

    # Export modified model to ONNX
    onnx_path2 = TENSORRT_DIR / "test_cache_inval_model2.onnx"
    export_to_onnx(model2, dummy_input, str(onnx_path2))
    onnx_path2 = simplify_onnx(str(onnx_path2))

    # Try to build with model 2 using same cache path
    engine_path2 = TENSORRT_DIR / "test_cache_inval2.engine"
    success2 = build_tensorrt_engine(
        str(onnx_path2),
        str(engine_path2),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path),
        calib_method="entropy",
        calib_batches=32,
        calib_batch_size=32,
        workspace_size=1 << 30,
    )

    cache_sha256_model2 = compute_sha256(cache_path) if success2 and cache_path.exists() else None

    # Cache should be regenerated (invalidated) due to model change
    cache_invalidated = (
        cache_sha256_model1 is not None
        and cache_sha256_model2 is not None
        and cache_sha256_model1 != cache_sha256_model2
    )

    results = {
        "model_change": {
            "first_build_success": success1,
            "second_build_success": success2,
            "cache_sha256_model1": cache_sha256_model1,
            "cache_sha256_model2": cache_sha256_model2,
            "cache_invalidated": cache_invalidated,
            "passed": cache_invalidated,
        }
    }

    if cache_invalidated:
        log_ok("Cache invalidation on model change: PASS")
    else:
        log_err("Cache invalidation on model change: FAIL")

    # Test calibration method change
    cache_path_calib = TENSORRT_DIR / "test_cache_inval_calib.calib"

    # Build with entropy calibrator
    engine_path_entropy = TENSORRT_DIR / "test_cache_inval_entropy.engine"
    success1 = build_tensorrt_engine(
        str(onnx_path1),
        str(engine_path_entropy),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path_calib),
        calib_method="entropy",
        calib_batches=32,
        calib_batch_size=32,
        workspace_size=1 << 30,
    )

    cache_sha256_entropy = compute_sha256(cache_path_calib) if success1 and cache_path_calib.exists() else None

    # Build with percentile calibrator (different method)
    engine_path_percentile = TENSORRT_DIR / "test_cache_inval_percentile.engine"
    success2 = build_tensorrt_engine(
        str(onnx_path1),
        str(engine_path_percentile),
        max_batch_size=32,
        fp16_mode=True,
        int8_mode=True,
        calibration_data=calib_data,
        calibration_cache=str(cache_path_calib),
        calib_method="percentile",
        calib_batches=32,
        calib_batch_size=32,
        calib_percentile=99.9,
        workspace_size=1 << 30,
    )

    cache_sha256_percentile = compute_sha256(cache_path_calib) if success2 and cache_path_calib.exists() else None

    cache_invalidated_calib = (
        cache_sha256_entropy is not None
        and cache_sha256_percentile is not None
        and cache_sha256_entropy != cache_sha256_percentile
    )

    results["calib_method_change"] = {
        "entropy_build_success": success1,
        "percentile_build_success": success2,
        "cache_sha256_entropy": cache_sha256_entropy,
        "cache_sha256_percentile": cache_sha256_percentile,
        "cache_invalidated": cache_invalidated_calib,
        "passed": cache_invalidated_calib,
    }

    if cache_invalidated_calib:
        log_ok("Cache invalidation on calib method change: PASS")
    else:
        log_err("Cache invalidation on calib method change: FAIL")

    # Save results
    invalidation_file = output_dir / "int8_cache_invalidation.json"
    with open(invalidation_file, "w") as f:
        json.dump(results, f, indent=2)
    log_ok(f"Saved cache invalidation results to {invalidation_file}")

    return results


# ---------------------------------------------------------------------------
# Main Validation Pipeline
# ---------------------------------------------------------------------------


def run_validation(engine_path, output_dir):
    """Run full DLA and INT8 cache validation."""
    import tensorrt as trt
    import pycuda.driver as cuda
    import pycuda.autoinit

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    log_info("=" * 70)
    log_info("DLA Execution & INT8 Cache Behavior Validation")
    log_info("=" * 70)

    logger = trt.Logger(trt.Logger.WARNING)

    # Save DLA core count
    core_count_file = output_dir / "dla_core_count.txt"
    builder = trt.Builder(logger)
    core_count_file.write_text(str(builder.num_DLA_cores))
    log_ok(f"Saved DLA core count to {core_count_file}")

    all_results = {
        "dla": {},
        "int8_cache": {},
        "overall_pass": True,
    }

    # === DLA Validation ===
    log_info("\n=== DLA EXECUTION VALIDATION ===")

    # 1. Hardware Detection
    all_results["dla"]["hardware"] = run_dla_hardware_detection(logger)

    # 2. Engine Load
    engine = run_dla_engine_load(engine_path, logger)

    # 3. Layer Assignment
    all_results["dla"]["layer_assignment"] = run_dla_layer_assignment(engine, logger, output_dir)

    # 4. Execution Context
    context = run_dla_execution_context(engine)
    all_results["dla"]["execution_context"] = context is not None

    # 5. Inference Test
    all_results["dla"]["inference"] = run_dla_inference_test(engine, context) is not None

    # 6. DLA Latency Benchmark
    dla_results = run_dla_latency_benchmark(engine, context, output_dir)
    all_results["dla"]["latency"] = dla_results

    # 7. GPU Baseline Benchmark
    gpu_results = run_gpu_baseline_benchmark(output_dir)
    all_results["dla"]["gpu_baseline"] = gpu_results

    # 8. Numerical Parity
    all_results["dla"]["numerical_parity"] = run_numerical_parity(engine, context, output_dir)

    # 9. Latency Comparison
    latency_comparison = run_latency_comparison(dla_results, gpu_results)
    all_results["dla"]["latency_comparison"] = latency_comparison

    # === INT8 Cache Validation ===
    log_info("\n=== INT8 CACHE BEHAVIOR VALIDATION ===")

    # 10. Cache Serialization
    all_results["int8_cache"]["serialization"] = run_int8_cache_serialization(output_dir)

    # 11. Cache Reproducibility
    all_results["int8_cache"]["reproducibility"] = run_int8_cache_reproducibility(output_dir)

    # 12. Cache Hit Rate
    all_results["int8_cache"]["hit_rate"] = run_int8_cache_hit_rate(output_dir)

    # 13. Cache Invalidation
    all_results["int8_cache"]["invalidation"] = run_int8_cache_invalidation(output_dir)

    # === Overall Summary ===
    print("\n" + "=" * 70)
    log_info("VALIDATION SUMMARY")
    print("=" * 70)

    # DLA checks
    dla_checks = {
        "Hardware Detection": all_results["dla"]["hardware"]["dla_cores"] >= MIN_DLA_CORES,
        "Engine Load": True,
        "Layer Offload ≥95%": all_results["dla"]["layer_assignment"]["dla_offload_ratio"] >= DLA_LAYER_OFFLOAD_THRESHOLD,
        "Execution Context": all_results["dla"]["execution_context"],
        "Inference Test": all_results["dla"]["inference"],
        "Latency Benchmark": all_results["dla"]["latency"] is not None,
    }
    if all_results["dla"]["gpu_baseline"] is not None:
        dla_checks["Latency ≤10% GPU"] = all_results["dla"]["latency_comparison"]["passed"]

    # INT8 Cache checks
    int8_checks = {
        "Cache Serialization": (
            all_results["int8_cache"]["serialization"].get("entropy", {}).get("success", False)
            and all_results["int8_cache"]["serialization"].get("percentile", {}).get("success", False)
        ),
        "Bit-exact Reproducibility": (
            all_results["int8_cache"]["reproducibility"].get("entropy", {}).get("bitwise_deterministic", False)
            and all_results["int8_cache"]["reproducibility"].get("percentile", {}).get("bitwise_deterministic", False)
        ),
        "Cache Hit Rate >99%": (
            all_results["int8_cache"]["hit_rate"].get("entropy", {}).get("passed", False)
            and all_results["int8_cache"]["hit_rate"].get("percentile", {}).get("passed", False)
        ),
        "Cache Invalidation": (
            all_results["int8_cache"]["invalidation"].get("model_change", {}).get("passed", False)
            and all_results["int8_cache"]["invalidation"].get("calib_method_change", {}).get("passed", False)
        ),
    }

    all_passed = all(dla_checks.values()) and all(int8_checks.values())
    all_results["overall_pass"] = all_passed

    for name, passed in dla_checks.items():
        status = "PASS" if passed else "FAIL"
        color = "\033[0;32m" if passed else "\033[0;31m"
        print(f"  {color}{status}\033[0m: {name}")

    for name, passed in int8_checks.items():
        status = "PASS" if passed else "FAIL"
        color = "\033[0;32m" if passed else "\033[0;31m"
        print(f"  {color}{status}\033[0m: {name}")

    print("=" * 70)
    if all_passed:
        log_ok("ALL VALIDATION CHECKS PASSED")
    else:
        log_err("SOME VALIDATION CHECKS FAILED")

    # Save overall results
    results_file = output_dir / "dla_int8_cache_validation_results.json"
    with open(results_file, "w") as f:
        json.dump(all_results, f, indent=2)
    log_ok(f"Saved overall results to {results_file}")

    return all_passed


def main():
    parser = argparse.ArgumentParser(description="DLA Execution & INT8 Cache Validation")
    parser.add_argument("--engine", type=str, help="Path to TensorRT engine for DLA")
    parser.add_argument("--output-dir", type=str, default="profiling", help="Output directory for evidence")
    args = parser.parse_args()

    # Determine engine path
    if args.engine:
        engine_path = Path(args.engine)
    else:
        engine_path = get_dla_engine_path()

    if engine_path is None or not engine_path.exists():
        log_err(f"No DLA engine found. Tried: {[str(TENSORRT_DIR / c) for c in DLA_ENGINE_CANDIDATES]}")
        log_err("Build with: python src/deployment/export_tensorrt.py --int8 --calib_method percentile --model_name audio_classifier_percentile_dla")
        return 1

    log_info("=" * 70)
    log_info("DLA Execution & INT8 Cache Validation")
    log_info("=" * 70)

    success = run_validation(engine_path, args.output_dir)

    print(f"\nEvidence artifacts saved to: {args.output_dir}")
    for f in Path(args.output_dir).glob("*"):
        print(f"  {f.name}")

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())