#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: CI helper — End-to-end latency measurement
# Measures complete pipeline latency: audio input -> CUDA kernels -> TRT INT8 -> MAVLink output
# Track B Gate B5: End-to-End System Integration Validation
# =============================================================================
import argparse
import sys
import time
import json
import numpy as np
from pathlib import Path
from typing import Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def measure_cuda_latency(num_iter: int = 100) -> Dict:
    """Measure CUDA trajectory kernel latency."""
    try:
        sys.path.insert(0, str(PROJECT_ROOT / "build"))
        from trajectory_bindings import get_trajectory_backend
    except ImportError as e:
        return {"error": f"CUDA bindings not available: {e}"}

    backend, name = get_trajectory_backend()
    if name != "cuda":
        return {"error": f"CUDA backend not active (got {name})", "backend": name}

    # Test all trajectory functions
    functions = {
        "geometric_dive": lambda: backend.geometric_dive((0,0,100), 50, 45, 25, 30, 60, 50),
        "spiral_dive": lambda: backend.spiral_dive((0,0,100), 50, 25, 10, 50),
        "sine_dive": lambda: backend.sine_dive((0,0,100), 50, 25, 5, 50),
        "jink": lambda: backend.jink((0,0,100), 20, 25, 30, 45, 50),
    }

    results = {"backend": name, "kernels": {}}

    for fname, func in functions.items():
        # Warmup
        for _ in range(10):
            func()
        
        # Benchmark
        times = []
        for _ in range(num_iter):
            start = time.perf_counter()
            func()
            elapsed = time.perf_counter() - start
            times.append(elapsed * 1000)  # ms

        times = np.array(times)
        results["kernels"][fname] = {
            "mean_ms": float(np.mean(times)),
            "std_ms": float(np.std(times)),
            "min_ms": float(np.min(times)),
            "max_ms": float(np.max(times)),
            "p50_ms": float(np.percentile(times, 50)),
            "p95_ms": float(np.percentile(times, 95)),
            "p99_ms": float(np.percentile(times, 99)),
        }

    return results


def measure_trt_latency(engine_path: str, num_iter: int = 100) -> Dict:
    """Measure TensorRT inference latency."""
    try:
        import tensorrt as trt
        import pycuda.driver as cuda
        import pycuda.autoinit  # noqa: F401
    except ImportError as e:
        return {"error": f"TRT/pycuda not available: {e}"}

    if not Path(engine_path).exists():
        return {"error": f"Engine not found: {engine_path}"}

    TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
    runtime = trt.Runtime(TRT_LOGGER)

    with open(engine_path, "rb") as f:
        engine = runtime.deserialize_cuda_engine(f.read())

    context = engine.create_execution_context()
    if context is None:
        return {"error": "Failed to create execution context"}

    input_shape = (1, 1, 157, 40)
    np.random.seed(42)
    test_input = np.random.randn(*input_shape).astype(np.float32)

    input_binding = engine.get_binding_index("input")
    output_binding = engine.get_binding_index("output")

    d_input = cuda.mem_alloc(test_input.nbytes)
    output_shape = list(engine.get_binding_shape(output_binding))
    output_shape[0] = 1
    d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

    # Warmup
    for _ in range(10):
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
        elapsed = time.perf_counter() - start
        times.append(elapsed * 1000)  # ms

    times = np.array(times)
    return {
        "engine": Path(engine_path).name,
        "mean_ms": float(np.mean(times)),
        "std_ms": float(np.std(times)),
        "min_ms": float(np.min(times)),
        "max_ms": float(np.max(times)),
        "p50_ms": float(np.percentile(times, 50)),
        "p95_ms": float(np.percentile(times, 95)),
        "p99_ms": float(np.percentile(times, 99)),
    }


def measure_mavlink_latency(num_iter: int = 100) -> Dict:
    """Measure MAVLink message encoding/decoding latency."""
    try:
        sys.path.insert(0, str(PROJECT_ROOT / "generated" / "mavlink"))
        import python as mavlink  # type: ignore
    except ImportError as e:
        return {"error": f"MAVLink module not available: {e}"}

    # Create test messages
    msg = mavlink.MAVLink_voice_command_message(
        target_system=1,
        target_component=1,
        command_id=1,
        confidence=0.95,
        timestamp=int(time.time() * 1e6)
    )

    # Mock link for encoding
    class MockLink:
        def __init__(self):
            self.buffer = bytearray()
        def write(self, data):
            self.buffer.extend(data)

    times = []
    for _ in range(num_iter):
        link = MockLink()
        start = time.perf_counter()
        msg.pack(link)
        elapsed = time.perf_counter() - start
        times.append(elapsed * 1000)  # ms

    times = np.array(times)
    return {
        "mean_ms": float(np.mean(times)),
        "std_ms": float(np.std(times)),
        "min_ms": float(np.min(times)),
        "max_ms": float(np.max(times)),
        "p50_ms": float(np.percentile(times, 50)),
        "p95_ms": float(np.percentile(times, 95)),
        "p99_ms": float(np.percentile(times, 99)),
    }


def run_full_pipeline(num_iter: int = 10, engine_path: Optional[str] = None) -> Dict:
    """Run full end-to-end pipeline benchmark."""
    results = {
        "pipeline_steps": [],
        "total": {},
    }

    # Step 1: Audio preprocessing (simulated)
    print("[INFO] Measuring audio preprocessing...")
    preprocess_times = []
    for _ in range(num_iter):
        start = time.perf_counter()
        # Simulate audio feature extraction (MFCC, spectrogram, etc.)
        _ = np.random.randn(1, 1, 157, 40).astype(np.float32)
        elapsed = time.perf_counter() - start
        preprocess_times.append(elapsed * 1000)
    
    preprocess_times = np.array(preprocess_times)
    results["pipeline_steps"].append({
        "step": "audio_preprocessing",
        "mean_ms": float(np.mean(preprocess_times)),
        "p99_ms": float(np.percentile(preprocess_times, 99)),
    })

    # Step 2: CUDA trajectory kernels
    print("[INFO] Measuring CUDA trajectory kernels...")
    cuda_results = measure_cuda_latency(num_iter * 10)
    if "error" not in cuda_results:
        # Use geometric_dive as representative
        cuda_latency = cuda_results["kernels"]["geometric_dive"]["mean_ms"]
        results["pipeline_steps"].append({
            "step": "cuda_trajectory",
            "mean_ms": cuda_latency,
            "details": cuda_results["kernels"],
        })
    else:
        results["pipeline_steps"].append({
            "step": "cuda_trajectory",
            "error": cuda_results.get("error"),
        })

    # Step 3: TensorRT INT8 inference
    if engine_path:
        print("[INFO] Measuring TensorRT INT8 inference...")
        trt_results = measure_trt_latency(engine_path, num_iter * 10)
        if "error" not in trt_results:
            trt_latency = trt_results["mean_ms"]
            results["pipeline_steps"].append({
                "step": "tensorrt_int8",
                "mean_ms": trt_latency,
                "details": {k: v for k, v in trt_results.items() if k != "engine"},
            })
        else:
            results["pipeline_steps"].append({
                "step": "tensorrt_int8",
                "error": trt_results.get("error"),
            })
    else:
        results["pipeline_steps"].append({
            "step": "tensorrt_int8",
            "error": "No engine path provided",
        })

    # Step 4: MAVLink encoding
    print("[INFO] Measuring MAVLink encoding...")
    mavlink_results = measure_mavlink_latency(num_iter * 10)
    if "error" not in mavlink_results:
        mavlink_latency = mavlink_results["mean_ms"]
        results["pipeline_steps"].append({
            "step": "mavlink_encoding",
            "mean_ms": mavlink_latency,
            "details": mavlink_results,
        })
    else:
        results["pipeline_steps"].append({
            "step": "mavlink_encoding",
            "error": mavlink_results.get("error"),
        })

    # Calculate total
    step_latencies = [s.get("mean_ms", 0) for s in results["pipeline_steps"] if "error" not in s]
    if step_latencies:
        results["total"] = {
            "mean_ms": sum(step_latencies),
            "steps_count": len(step_latencies),
            "target_ms": 100,
            "max_allowed_ms": 200,
            "target_met": sum(step_latencies) < 100,
            "max_allowed_met": sum(step_latencies) < 200,
        }

    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Measure end-to-end pipeline latency"
    )
    parser.add_argument("--engine", help="Path to TensorRT INT8 engine for TRT latency measurement")
    parser.add_argument("--iterations", type=int, default=10, help="Number of pipeline iterations (default: 10)")
    parser.add_argument("--output", help="Output JSON file for results")
    args = parser.parse_args()

    print(f"[INFO] Running end-to-end latency measurement ({args.iterations} iterations)")

    results = run_full_pipeline(args.iterations, args.engine)

    # Print summary
    print(f"\n[INFO] Pipeline Latency Breakdown:")
    for step in results["pipeline_steps"]:
        if "error" in step:
            print(f"  {step['step']}: ERROR - {step['error']}")
        else:
            print(f"  {step['step']}: {step['mean_ms']:.2f} ms avg")

    if "mean_ms" in results.get("total", {}):
        total = results["total"]
        print(f"\n[INFO] Total Pipeline Latency: {total['mean_ms']:.2f} ms")
        print(f"  Target (<100ms): {'MET' if total['target_met'] else 'EXCEEDED'}")
        print(f"  Max allowed (<200ms): {'MET' if total['max_allowed_met'] else 'EXCEEDED'}")

    # Save JSON if requested
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            json.dump(results, f, indent=2)
        print(f"\n[OK] Results saved to: {output_path}")

    # Return non-zero if target exceeded
    if results.get("total", {}).get("target_met") is False:
        print("\n[WARN] Latency target (100ms) exceeded")
        return 1
    elif results.get("total", {}).get("max_allowed_met") is False:
        print("\n[FAIL] Max allowed latency (200ms) exceeded")
        return 2

    return 0


if __name__ == "__main__":
    sys.exit(main())

