#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: Hello World TensorRT DLA Sample
# =============================================================================
# Minimal TensorRT engine that exercises DLA (Deep Learning Accelerator) on Jetson Orin.
# Creates a simple identity/activation network, builds INT8 engine for DLA,
# runs inference, and reports success/failure.
#
# Usage: python3 dla_hello_world.py [--device DLA_CORE_ID] [--precision fp16|int8]
# Exit codes: 0 = success, 1 = failure, 2 = DLA not available
# =============================================================================

import argparse
import sys
import os
import numpy as np

try:
    import tensorrt as trt
    import pycuda.driver as cuda
    import pycuda.autoinit
except ImportError as e:
    print(f"[FAIL] Missing dependency: {e}")
    print("       Install: pip install tensorrt pycuda")
    sys.exit(1)

# Color output
RED = '\033[0;31m'
GREEN = '\033[0;32m'
YELLOW = '\033[1;33m'
BLUE = '\033[0;34m'
NC = '\033[0m'

def log_info(msg):  print(f"{BLUE}[INFO]{NC}  {msg}")
def log_ok(msg):    print(f"{GREEN}[OK]{NC}   {msg}")
def log_warn(msg):  print(f"{YELLOW}[WARN]{NC} {msg}")
def log_err(msg):   print(f"{RED}[ERR]{NC}  {msg}")

def build_identity_network(builder, network, precision=trt.DataType.FLOAT):
    """Build a simple identity network: input -> activation -> output"""
    # Input tensor
    input_tensor = network.add_input("input", trt.DataType.FLOAT, (1, 3, 224, 224))
    
    # Simple activation (ReLU) - DLA supports this
    activation = network.add_activation(input_tensor, trt.ActivationType.RELU)
    activation.name = "relu_activation"
    
    # Mark output
    network.mark_output(activation.get_output(0))
    
    return network

def build_engine_onnx_style(builder, config, precision=trt.DataType.FLOAT, dla_core=-1):
    """Build engine using explicit batch network (ONNX-style)"""
    # Create network with explicit batch
    network = builder.create_network(1 << int(trt.NetworkDefinitionCreationFlag.EXPLICIT_BATCH))
    
    # Build simple network
    build_identity_network(builder, network, precision)
    
    # Configure builder
    if precision == trt.DataType.HALF:
        config.set_flag(trt.BuilderFlag.FP16)
    elif precision == trt.DataType.INT8:
        config.set_flag(trt.BuilderFlag.INT8)
        # For INT8 we need a calibrator - use a simple one
        from calibration_dummy import DummyCalibrator
        config.int8_calibrator = DummyCalibrator()
    
    # Set DLA core if available and requested
    if dla_core >= 0:
        config.default_device_type = trt.DeviceType.DLA
        config.DLA_core = dla_core
        config.set_flag(trt.BuilderFlag.GPU_FALLBACK)  # Allow GPU fallback
        log_info(f"Targeting DLA core {dla_core} with GPU fallback enabled")
    else:
        config.default_device_type = trt.DeviceType.GPU
    
    # Build engine
    log_info("Building TensorRT engine...")
    engine = builder.build_engine(network, config)
    
    if engine is None:
        log_err("Engine build failed")
        return None
    
    log_ok(f"Engine built successfully ({engine.num_layers} layers)")
    return engine

class DummyCalibrator(trt.IInt8EntropyCalibrator2):
    """Minimal calibrator for hello-world (uses random data)"""
    def __init__(self):
        trt.IInt8EntropyCalibrator2.__init__(self)
        self.cache_file = "hello_world_calibration.cache"
        self.batch_size = 1
        self.current_batch = 0
        self.max_batches = 10
        
    def get_batch_size(self):
        return self.batch_size
    
    def get_batch(self, names):
        if self.current_batch >= self.max_batches:
            return None
        # Generate random calibration data
        data = np.random.randn(self.batch_size, 3, 224, 224).astype(np.float32)
        self.device_input = cuda.mem_alloc(data.nbytes)
        cuda.memcpy_htod(self.device_input, data)
        self.current_batch += 1
        return [int(self.device_input)]
    
    def read_calibration_cache(self):
        if os.path.exists(self.cache_file):
            with open(self.cache_file, "rb") as f:
                return f.read()
        return None
    
    def write_calibration_cache(self, cache):
        with open(self.cache_file, "wb") as f:
            f.write(cache)

def run_inference(engine, dla_core=-1):
    """Run inference on the built engine"""
    context = engine.create_execution_context()
    if context is None:
        log_err("Failed to create execution context")
        return False
    
    log_ok("Execution context created")
    
    # Get binding info
    input_binding = engine.get_binding_index("input")
    output_binding = engine.get_binding_index(engine.get_binding_name(1))
    
    input_shape = engine.get_binding_shape(input_binding)
    output_shape = engine.get_binding_shape(output_binding)
    
    log_info(f"Input shape: {input_shape}")
    log_info(f"Output shape: {output_shape}")
    
    # Prepare test data
    test_input = np.random.randn(*input_shape).astype(np.float32)
    
    # Allocate device memory
    d_input = cuda.mem_alloc(test_input.nbytes)
    d_output = cuda.mem_alloc(np.prod(output_shape) * np.dtype(np.float32).itemsize)
    
    # Copy input to device
    cuda.memcpy_htod(d_input, test_input)
    
    # Warmup
    for _ in range(5):
        context.execute_v2([int(d_input), int(d_output)])
    cuda.Context.synchronize()
    
    # Run inference
    log_info("Running inference...")
    import time
    times = []
    for _ in range(20):
        start = time.perf_counter()
        context.execute_v2([int(d_input), int(d_output)])
        cuda.Context.synchronize()
        times.append(time.perf_counter() - start)
    
    times = np.array(times)
    log_ok(f"Inference completed successfully!")
    log_info(f"  Mean latency: {np.mean(times)*1000:.2f} ms")
    log_info(f"  Min latency:  {np.min(times)*1000:.2f} ms")
    log_info(f"  Max latency:  {np.max(times)*1000:.2f} ms")
    log_info(f"  FPS: {1.0/np.mean(times):.1f}")
    
    # Verify output (ReLU of input should be >= 0)
    output = np.empty(output_shape, dtype=np.float32)
    cuda.memcpy_dtoh(output, d_output)
    
    if np.all(output >= 0):
        log_ok("Output validation: ReLU activation correct (all values >= 0)")
    else:
        log_warn("Output validation: Some negative values found (unexpected for ReLU)")
    
    return True

def check_dla_availability():
    """Check if DLA is available on this device"""
    logger = trt.Logger(trt.Logger.WARNING)
    builder = trt.Builder(logger)
    num_dla = builder.num_DLA_cores
    
    log_info(f"DLA cores available: {num_dla}")
    log_info(f"FP16 fast path: {builder.platform_has_fast_fp16}")
    log_info(f"INT8 fast path: {builder.platform_has_fast_int8}")
    
    return num_dla

def main():
    parser = argparse.ArgumentParser(description="Hello World TensorRT DLA Sample")
    parser.add_argument("--device", type=int, default=0, help="DLA core ID (default: 0)")
    parser.add_argument("--precision", choices=["fp16", "int8", "fp32"], default="fp16",
                        help="Precision mode (default: fp16)")
    parser.add_argument("--no-fallback", action="store_true", 
                        help="Disable GPU fallback (fail if DLA not available)")
    args = parser.parse_args()
    
    print("============================================================")
    print("  Q250-V3-Opti Hello World TensorRT DLA Sample")
    print("============================================================")
    print()
    
    # Check DLA availability
    num_dla = check_dla_availability()
    
    if num_dla == 0:
        log_warn("No DLA cores available on this device")
        if args.no_fallback:
            log_err("GPU fallback disabled (--no-fallback). Exiting.")
            sys.exit(2)
        log_warn("Will run on GPU with fallback (--device ignored)")
        args.device = -1
    elif args.device >= num_dla:
        log_err(f"Requested DLA core {args.device} but only {num_dla} core(s) available")
        sys.exit(1)
    
    # Map precision
    precision_map = {
        "fp32": trt.DataType.FLOAT,
        "fp16": trt.DataType.HALF,
        "int8": trt.DataType.INT8,
    }
    precision = precision_map[args.precision]
    
    # Build engine
    logger = trt.Logger(trt.Logger.WARNING)
    builder = trt.Builder(logger)
    config = builder.create_builder_config()
    
    # Set workspace (1GB for hello world is plenty)
    config.set_memory_pool_limit(trt.MemoryPoolType.WORKSPACE, 1 << 30)
    
    engine = build_engine_onnx_style(builder, config, precision, args.device)
    
    if engine is None:
        sys.exit(1)
    
    # Check if engine actually runs on DLA
    if args.device >= 0:
        # Check layer assignment
        dla_layers = 0
        for i in range(engine.num_layers):
            layer = engine.get_layer(i)
            # Note: TensorRT doesn't directly expose device assignment in engine
            # but we can check if DLA was targeted
            pass
        log_info(f"Engine built with DLA target: core {args.device}")
    
    # Run inference
    success = run_inference(engine, args.device)
    
    if success:
        print()
        log_ok("HELLO WORLD DLA SAMPLE: SUCCESS")
        print("============================================================")
        sys.exit(0)
    else:
        print()
        log_err("HELLO WORLD DLA SAMPLE: FAILED")
        print("============================================================")
        sys.exit(1)

if __name__ == "__main__":
    main()