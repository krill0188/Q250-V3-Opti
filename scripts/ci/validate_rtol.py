#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: CI helper — rtol comparison between TensorRT engines
# Compares original engine vs regenerated engine for numerical equivalence.
# Track B Gate B2: Native INT8 Cache Regeneration + Numerical Validation
# =============================================================================
import argparse
import sys
from pathlib import Path
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

def load_engine_and_context(engine_path: str):
    """Load TensorRT engine and create execution context."""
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

    return engine, context


def run_inference(engine, context, input_data: np.ndarray) -> np.ndarray:
    """Run inference on TensorRT engine and return output."""
    import pycuda.driver as cuda

    # Get binding indices
    input_binding = engine.get_binding_index("input")
    output_binding = engine.get_binding_index("output")

    # Allocate device memory
    d_input = cuda.mem_alloc(input_data.nbytes)
    output_shape = list(engine.get_binding_shape(output_binding))
    output_shape[0] = input_data.shape[0]  # batch size
    d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

    # Copy input to device
    cuda.memcpy_htod(d_input, input_data)

    # Execute
    bindings = [int(d_input), int(d_output)]
    context.execute_v2(bindings)
    cuda.Context.synchronize()

    # Get output
    output = np.empty(output_shape, dtype=np.float32)
    cuda.memcpy_dtoh(output, d_output)

    return output


def compute_rtol(out1: np.ndarray, out2: np.ndarray) -> float:
    """Compute relative tolerance between two outputs."""
    # rtol = max(|out1 - out2| / (|out1| + eps))
    diff = np.abs(out1 - out2)
    denom = np.abs(out1) + 1e-8
    rtol = np.max(diff / denom)
    return float(rtol)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare two TensorRT engines for numerical equivalence (rtol)"
    )
    parser.add_argument("--engine1", required=True, help="Path to first engine (original)")
    parser.add_argument("--engine2", required=True, help="Path to second engine (regenerated)")
    parser.add_argument("--rtol-threshold", type=float, default=1e-2,
                        help="rtol threshold for PASS (default: 1e-2)")
    parser.add_argument("--iterations", type=int, default=10,
                        help="Number of inference runs to average (default: 10)")
    parser.add_argument("--input-shape", type=str, default="1,1,157,40",
                        help="Input shape as comma-separated (default: 1,1,157,40)")
    args = parser.parse_args()

    engine1_path = Path(args.engine1)
    engine2_path = Path(args.engine2)

    if not engine1_path.exists():
        print(f"[FAIL] Engine 1 not found: {engine1_path}")
        return 1
    if not engine2_path.exists():
        print(f"[FAIL] Engine 2 not found: {engine2_path}")
        return 1

    try:
        input_shape = tuple(map(int, args.input_shape.split(",")))
    except ValueError:
        print(f"[FAIL] Invalid input shape: {args.input_shape}")
        return 1

    print(f"[INFO] Loading engine 1: {engine1_path}")
    engine1, context1 = load_engine_and_context(str(engine1_path))
    print(f"  Layers: {engine1.num_layers}")

    print(f"[INFO] Loading engine 2: {engine2_path}")
    engine2, context2 = load_engine_and_context(str(engine2_path))
    print(f"  Layers: {engine2.num_layers}")

    # Verify layer count matches
    if engine1.num_layers != engine2.num_layers:
        print(f"[WARN] Layer count mismatch: {engine1.num_layers} vs {engine2.num_layers}")

    # Generate test input
    np.random.seed(42)  # Reproducible
    test_input = np.random.randn(*input_shape).astype(np.float32)

    print(f"[INFO] Running {args.iterations} inference iterations...")

    rtols = []
    for i in range(args.iterations):
        out1 = run_inference(engine1, context1, test_input)
        out2 = run_inference(engine2, context2, test_input)
        rtol = compute_rtol(out1, out2)
        rtols.append(rtol)
        if i < 3:  # Print first few
            print(f"  Iteration {i+1}: rtol = {rtol:.6f}")

    mean_rtol = np.mean(rtols)
    max_rtol = np.max(rtols)
    std_rtol = np.std(rtols)

    print(f"\n[INFO] rtol statistics:")
    print(f"  Mean: {mean_rtol:.6f}")
    print(f"  Max:  {max_rtol:.6f}")
    print(f"  Std:  {std_rtol:.6f}")
    print(f"  Threshold: {args.rtol_threshold:.6f}")

    # Also compute SHA256 hashes
    import hashlib
    hash1 = hashlib.sha256(engine1_path.read_bytes()).hexdigest()
    hash2 = hashlib.sha256(engine2_path.read_bytes()).hexdigest()
    print(f"\n[INFO] SHA256 hashes:")
    print(f"  Engine 1: {hash1}")
    print(f"  Engine 2: {hash2}")
    print(f"  Hash match: {hash1 == hash2}")

    # Final verdict
    if max_rtol < args.rtol_threshold:
        print(f"\n[PASS] Max rtol ({max_rtol:.6f}) < threshold ({args.rtol_threshold:.6f})")
        return 0
    else:
        print(f"\n[FAIL] Max rtol ({max_rtol:.6f}) >= threshold ({args.rtol_threshold:.6f})")
        return 1


if __name__ == "__main__":
    sys.exit(main())

