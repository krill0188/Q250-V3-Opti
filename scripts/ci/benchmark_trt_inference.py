#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: CI helper — TensorRT inference benchmark
# Benchmarks TensorRT engine inference latency and throughput.
# Track B Gate B5: End-to-End System Integration Validation
# =============================================================================
import argparse
import sys
import time
import numpy as np
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def benchmark_engine(
    engine_path: str,
    input_shape: tuple = (1, 1, 157, 40),
    num_warmup: int = 10,
    num_iter: int = 100,
    batch_size: int = 1,
) -> dict:
    """
    Benchmark TensorRT engine inference.
    
    Returns dict with timing statistics.
    """
    try:
        import tensorrt as trt
        import pycuda.driver as cuda
        import pycuda.autoinit  # noqa: F401
    except ImportError as e:
        raise RuntimeError(f"Required modules not available: {e}")

    TRT_LOGGER = trt.Logger(trt.Logger.WARNING)
    runtime = trt.Runtime(TRT_LOGGER)

    with open(engine_path, "rb") as f:
        engine = runtime.deserialize_cuda_engine(f.read())

    context = engine.create_execution_context()
    if context is None:
        raise RuntimeError(f"Failed to create execution context for {engine_path}")

    # Adjust input shape for batch size
    input_shape = list(input_shape)
    input_shape[0] = batch_size
    input_shape = tuple(input_shape)

    # Prepare test input
    np.random.seed(42)
    test_input = np.random.randn(*input_shape).astype(np.float32)

    # Get binding indices
    input_binding = engine.get_binding_index("input")
    output_binding = engine.get_binding_index("output")

    # Allocate device memory
    d_input = cuda.mem_alloc(test_input.nbytes)
    output_shape = list(engine.get_binding_shape(output_binding))
    output_shape[0] = batch_size
    d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

    # Warmup
    for _ in range(num_warmup):
        cuda.memcpy_htod(d_input, test_input)
        bindings = [int(d_input), int(d_output)]
        context.execute_v2(bindings)
        cuda.Context.synchronize()

    # Benchmark
    times = []
    for _ in range(num_iter):
        start = time.perf_counter()
        cuda.memcpy_htod(d_input, test_input)
        context.execute_v2([int(d_input), int(d_output)])
        cuda.Context.synchronize()
        elapsed = time.perf_counter() - start
        times.append(elapsed)

    times = np.array(times) * 1000  # Convert to ms

    results = {
        "engine_path": engine_path,
        "input_shape": input_shape,
        "batch_size": batch_size,
        "num_warmup": num_warmup,
        "num_iter": num_iter,
        "mean_ms": float(np.mean(times)),
        "std_ms": float(np.std(times)),
        "min_ms": float(np.min(times)),
        "max_ms": float(np.max(times)),
        "p50_ms": float(np.percentile(times, 50)),
        "p95_ms": float(np.percentile(times, 95)),
        "p99_ms": float(np.percentile(times, 99)),
        "fps": float(batch_size / np.mean(times) * 1000),
        "throughput_samples_per_sec": float(batch_size / np.mean(times) * 1000),
    }

    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark TensorRT engine inference performance"
    )
    parser.add_argument("--engine", required=True, help="Path to TensorRT engine file")
    parser.add_argument("--iterations", type=int, default=100, help="Number of benchmark iterations (default: 100)")
    parser.add_argument("--warmup", type=int, default=10, help="Number of warmup iterations (default: 10)")
    parser.add_argument("--batch-size", type=int, default=1, help="Batch size for inference (default: 1)")
    parser.add_argument("--input-shape", type=str, default="1,1,157,40", 
                        help="Input shape as comma-separated (default: 1,1,157,40)")
    parser.add_argument("--output", help="Output JSON file for results")
    args = parser.parse_args()

    engine_path = Path(args.engine)
    if not engine_path.exists():
        print(f"[FAIL] Engine not found: {engine_path}")
        return 1

    try:
        input_shape = tuple(map(int, args.input_shape.split(",")))
    except ValueError:
        print(f"[FAIL] Invalid input shape: {args.input_shape}")
        return 1

    print(f"[INFO] Benchmarking engine: {engine_path}")
    print(f"  Input shape: {input_shape}")
    print(f"  Batch size: {args.batch_size}")
    print(f"  Warmup: {args.warmup}, Iterations: {args.iterations}")

    try:
        results = benchmark_engine(
            str(engine_path),
            input_shape=input_shape,
            num_warmup=args.warmup,
            num_iter=args.iterations,
            batch_size=args.batch_size,
        )
    except Exception as e:
        print(f"[FAIL] Benchmark failed: {e}")
        return 1

    # Print results
    print(f"\n[INFO] Benchmark Results:")
    print(f"  Mean latency: {results['mean_ms']:.2f} ms")
    print(f"  Std latency:  {results['std_ms']:.2f} ms")
    print(f"  Min latency:  {results['min_ms']:.2f} ms")
    print(f"  Max latency:  {results['max_ms']:.2f} ms")
    print(f"  P50 latency:  {results['p50_ms']:.2f} ms")
    print(f"  P95 latency:  {results['p95_ms']:.2f} ms")
    print(f"  P99 latency:  {results['p99_ms']:.2f} ms")
    print(f"  Throughput:   {results['throughput_samples_per_sec']:.1f} samples/sec")
    print(f"  FPS:          {results['fps']:.1f}")

    # Save JSON if requested
    if args.output:
        import json
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            json.dump(results, f, indent=2)
        print(f"\n[OK] Results saved to: {output_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())

