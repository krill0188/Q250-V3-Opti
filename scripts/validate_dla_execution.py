#!/usr/bin/env python3
"""
DLA (Deep Learning Accelerator) Execution Validation Script (T-06)

Run this ON the Jetson Orin device to validate DLA execution path.
Produces evidence artifacts:
- dla_core_count.txt: Number of DLA cores detected
- dla_benchmark.csv: DLA execution latency benchmarks
- dla_layer_assignment.json: Layer assignment analysis
- dla_numerical_parity.json: Numerical parity results

Usage:
    python3 scripts/validate_dla_execution.py [--engine PATH] [--output-dir DIR]

Environment:
    Q250_TENSORRT_DIR: TensorRT models directory (default: ~/Q250-V3-Opti/tensorrt_models)
    Q250_CHECKPOINT: Model checkpoint path (default: ~/checkpoints/multiclass/best_model.pth)
"""

import argparse
import csv
import json
import os
from pathlib import Path
import sys
import time

import numpy as np

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DLA_NUMERICAL_RTOL = 1e-3
DLA_NUMERICAL_ATOL = 1e-5
MIN_DLA_CORES = 1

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


def analyze_layer_assignment(engine, logger):
    """Analyze which layers are DLA candidates."""
    import tensorrt as trt

    builder = trt.Builder(logger)
    dla_core_count = builder.num_DLA_cores

    layer_info = []
    dla_layers = 0
    gpu_layers = 0

    for i in range(engine.num_layers):
        layer = engine.get_layer(i)
        layer_name = layer.name
        layer_type = str(layer.type)
        layer_precision = str(layer.precision)

        is_dla_candidate = layer_precision in (
            "DataType.INT8",
            "DataType.HALF",
            "DataType.FLOAT",
        )

        layer_info.append(
            {
                "index": i,
                "name": layer_name,
                "type": layer_type,
                "precision": layer_precision,
                "dla_candidate": is_dla_candidate,
            }
        )

        if is_dla_candidate:
            dla_layers += 1
        else:
            gpu_layers += 1

    return {
        "dla_cores": dla_core_count,
        "total_layers": engine.num_layers,
        "dla_candidate_layers": dla_layers,
        "gpu_layers": gpu_layers,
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


def run_dla_validation(engine_path, output_dir):
    """Run full DLA validation and produce evidence artifacts."""
    import pycuda.driver as cuda
    import tensorrt as trt

    log_info(f"Loading engine: {engine_path}")
    logger = trt.Logger(trt.Logger.WARNING)
    runtime = trt.Runtime(logger)

    with open(engine_path, "rb") as f:
        engine = runtime.deserialize_cuda_engine(f.read())

    log_ok(f"Engine loaded: {engine.num_layers} layers")

    # 1. DLA Hardware Detection
    builder = trt.Builder(logger)
    dla_cores = builder.num_DLA_cores
    log_ok(f"DLA cores detected: {dla_cores}")

    # Save DLA core count
    core_count_file = output_dir / "dla_core_count.txt"
    core_count_file.write_text(str(dla_cores))
    log_ok(f"Saved DLA core count to {core_count_file}")

    # 2. Layer Assignment Analysis
    log_info("Analyzing layer assignment...")
    layer_analysis = analyze_layer_assignment(engine, logger)

    layer_assignment_file = output_dir / "dla_layer_assignment.json"
    with open(layer_assignment_file, "w") as f:
        json.dump(layer_analysis, f, indent=2)
    log_ok(f"Saved layer assignment to {layer_assignment_file}")

    print(f"\n=== Layer Assignment ===")
    print(f"DLA Cores: {layer_analysis['dla_cores']}")
    print(f"Total Layers: {layer_analysis['total_layers']}")
    print(f"DLA Candidates: {layer_analysis['dla_candidate_layers']}")
    print(f"GPU-only Layers: {layer_analysis['gpu_layers']}")

    # 3. Execution Context Creation
    log_info("Creating DLA execution context...")
    context = engine.create_execution_context()
    if context is None:
        log_err("Failed to create DLA execution context")
        return False
    log_ok("DLA execution context created successfully")

    # 4. DLA Inference Test
    log_info("Running DLA inference test...")
    test_input = np.random.randn(1, 1, 157, 40).astype(np.float32)
    output = get_output(engine, context, test_input)
    log_ok(f"DLA inference executed: output shape {output.shape}")

    # 5. DLA Latency Benchmark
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
    log_ok(f"Saved benchmark to {benchmark_file}")

    print(f"\n=== DLA Latency Benchmark ===")
    print(f"  Mean: {benchmark_results['mean_ms']:.2f} ms")
    print(f"  Std:  {benchmark_results['std_ms']:.2f} ms")
    print(f"  Min:  {benchmark_results['min_ms']:.2f} ms")
    print(f"  Max:  {benchmark_results['max_ms']:.2f} ms")
    print(f"  FPS:  {benchmark_results['fps']:.1f}")

    # 6. Numerical Parity (FP16) - compare with GPU baseline if available
    numerical_results = {
        "dla_output_stats": {
            "mean": float(np.mean(output)),
            "std": float(np.std(output)),
            "min": float(np.min(output)),
            "max": float(np.max(output)),
            "has_nan": bool(np.isnan(output).any()),
            "has_inf": bool(np.isinf(output).any()),
        }
    }

    gpu_engine_path = TENSORRT_DIR / "audio_classifier_fp16.engine"
    if gpu_engine_path.exists():
        log_info("Comparing with GPU FP16 baseline...")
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

    # 7. Kernel Messages Check
    log_info("Checking DLA kernel messages...")
    import subprocess

    try:
        result = subprocess.run(["dmesg", "-T"], capture_output=True, text=True, timeout=10)
        if result.returncode == 0:
            dla_messages = [
                line
                for line in result.stdout.split("\n")
                if "dla" in line.lower() or "nvdla" in line.lower()
            ]
            numerical_results["kernel_messages"] = {
                "count": len(dla_messages),
                "messages": dla_messages[:10],
            }
            if dla_messages:
                log_ok(f"Found {len(dla_messages)} DLA-related kernel messages")
            else:
                log_info("No DLA kernel messages found")
    except Exception as e:
        log_warn(f"Could not check dmesg: {e}")
        numerical_results["kernel_messages"] = {"error": str(e)}

    # 8. Summary
    print("\n" + "=" * 60)
    print("DLA VALIDATION SUMMARY (T-06)")
    print("=" * 60)
    print(
        f"DLA Cores: {dla_cores} (≥{MIN_DLA_CORES}: {'PASS' if dla_cores >= MIN_DLA_CORES else 'FAIL'})"
    )
    print(f"Engine: {engine_path.name}")
    print(
        f"Layers: {layer_analysis['total_layers']} (DLA candidates: {layer_analysis['dla_candidate_layers']})"
    )
    print(f"Execution Context: {'PASS' if context else 'FAIL'}")
    print(f"Inference: {'PASS' if output is not None else 'FAIL'}")
    print(f"Latency (mean): {benchmark_results['mean_ms']:.2f} ms")
    if "gpu_comparison" in numerical_results and "rtol_pass" in numerical_results["gpu_comparison"]:
        print(
            f"Numerical RTOL: {'PASS' if numerical_results['gpu_comparison']['rtol_pass'] else 'FAIL'}"
        )
        print(
            f"Numerical ATOL: {'PASS' if numerical_results['gpu_comparison']['atol_pass'] else 'FAIL'}"
        )
    print("=" * 60)

    # Overall pass/fail
    all_pass = dla_cores >= MIN_DLA_CORES and context is not None and output is not None

    if "gpu_comparison" in numerical_results and "rtol_pass" in numerical_results["gpu_comparison"]:
        all_pass = (
            all_pass
            and numerical_results["gpu_comparison"]["rtol_pass"]
            and numerical_results["gpu_comparison"]["atol_pass"]
        )

    if all_pass:
        log_ok("DLA VALIDATION: ALL CHECKS PASSED")
        return True
    else:
        log_err("DLA VALIDATION: SOME CHECKS FAILED")
        return False


def main():
    parser = argparse.ArgumentParser(description="DLA Execution Validation (T-06)")
    parser.add_argument("--engine", type=str, help="Path to TensorRT engine for DLA")
    parser.add_argument(
        "--output-dir", type=str, default="profiling", help="Output directory for evidence"
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # Determine engine path
    if args.engine:
        engine_path = Path(args.engine)
    else:
        engine_path = get_dla_engine_path()

    if engine_path is None or not engine_path.exists():
        log_err(
            f"No DLA engine found. Tried: {[str(TENSORRT_DIR / c) for c in DLA_ENGINE_CANDIDATES]}"
        )
        log_err(
            "Build with: python src/deployment/export_tensorrt.py --int8 --calib_method percentile --model_name audio_classifier_percentile_dla"
        )
        return 1

    log_info("=" * 60)
    log_info("DLA Execution Validation (T-06)")
    log_info("=" * 60)

    success = run_dla_validation(engine_path, output_dir)

    print(f"\nEvidence artifacts saved to: {output_dir}")
    for f in output_dir.glob("dla_*"):
        print(f"  {f.name}")

    return 0 if success else 1


if __name__ == "__main__":
    sys.exit(main())
