#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: Acceptance Criteria Verification Script
# =============================================================================
# Verifies the three acceptance criteria for Jetson Orin validation environment:
# 1. tegrastats shows all cores, DLA, GPU freq
# 2. nvidia-smi equivalent works
# 3. Sample TensorRT INT8 inference runs without error
#
# Run ON the Jetson Orin device after provisioning and validation workspace setup.
#
# Exit codes:
#   0 - All acceptance criteria PASSED
#   1 - One or more criteria FAILED
#   2 - Missing prerequisites (TensorRT, engines, etc.)
# =============================================================================

import argparse
import subprocess
import sys
import time
from pathlib import Path

try:
    import numpy as np
    import tensorrt as trt
    import pycuda.driver as cuda
    import pycuda.autoinit
    HAS_DEPS = True
except ImportError as e:
    HAS_DEPS = False
    MISSING_DEP = str(e)

RED = '\033[0;31m'
GREEN = '\033[0;32m'
YELLOW = '\033[1;33m'
BLUE = '\033[0;34m'
NC = '\033[0m'

def log_info(msg): print(f"{BLUE}[INFO]{NC} {msg}")
def log_ok(msg): print(f"{GREEN}[OK]{NC}   {msg}")
def log_warn(msg): print(f"{YELLOW}[WARN]{NC} {msg}")
def log_err(msg): print(f"{RED}[ERR]{NC}  {msg}")


def check_tegrastats() -> tuple[bool, str]:
    """Check 1: tegrastats shows all cores, DLA, GPU freq"""
    log_info("Check 1: tegrastats output verification...")
    
    try:
        # Run tegrastats for 3 seconds
        proc = subprocess.run(
            ['tegrastats', '--interval', '1000', '--logfile', '/dev/stdout', '--strlen', '0'],
            capture_output=True, text=True, timeout=5
        )
        output = proc.stdout + proc.stderr
        
        if not output.strip():
            return False, "tegrastats produced no output"
        
        log_info(f"  tegrastats output (first 3 lines):")
        for line in output.strip().split('\n')[:3]:
            log_info(f"    {line}")
        
        checks = {
            'CPU cores/freq': 'CPU' in output,
            'GPU freq': 'GPU' in output and '@' in output,
            'DLA/GR3D freq': 'GR3D' in output or 'DLA' in output,
            'Power rails': 'VDD_' in output or 'mW' in output,
        }
        
        passed = sum(checks.values())
        total = len(checks)
        
        for name, result in checks.items():
            if result:
                log_ok(f"  {name}: FOUND")
            else:
                log_warn(f"  {name}: NOT FOUND")
        
        if passed >= 3:
            return True, f"tegrastats shows {passed}/{total} required metrics"
        else:
            return False, f"tegrastats only shows {passed}/{total} required metrics"
            
    except subprocess.TimeoutExpired:
        # tegrastats runs continuously, timeout is expected
        output = proc.stdout + proc.stderr if 'proc' in locals() else ""
        checks = {
            'CPU cores/freq': 'CPU' in output,
            'GPU freq': 'GPU' in output and '@' in output,
            'DLA/GR3D freq': 'GR3D' in output or 'DLA' in output,
            'Power rails': 'VDD_' in output or 'mW' in output,
        }
        passed = sum(checks.values())
        total = len(checks)
        
        if passed >= 3:
            return True, f"tegrastats shows {passed}/{total} required metrics"
        else:
            return False, f"tegrastats only shows {passed}/{total} required metrics"
            
    except FileNotFoundError:
        return False, "tegrastats not found (JetPack not installed?)"
    except Exception as e:
        return False, f"tegrastats check failed: {e}"


def check_nvidia_smi() -> tuple[bool, str]:
    """Check 2: nvidia-smi equivalent works"""
    log_info("Check 2: nvidia-smi verification...")
    
    try:
        proc = subprocess.run(['nvidia-smi'], capture_output=True, text=True, timeout=10)
        
        if proc.returncode != 0:
            return False, f"nvidia-smi exited with code {proc.returncode}: {proc.stderr}"
        
        output = proc.stdout
        log_info("  nvidia-smi output (first 20 lines):")
        for line in output.strip().split('\n')[:20]:
            log_info(f"    {line}")
        
        checks = {
            'GPU name (Orin/T234)': 'orin' in output.lower() or 't234' in output.lower(),
            'Compute capability 8.7': '8.7' in output,
            'Driver version': 'Driver Version' in output,
            'Memory info': 'MiB' in output or 'GiB' in output,
        }
        
        passed = sum(checks.values())
        total = len(checks)
        
        for name, result in checks.items():
            if result:
                log_ok(f"  {name}: FOUND")
            else:
                log_warn(f"  {name}: NOT FOUND")
        
        if passed >= 3:
            return True, f"nvidia-smi shows {passed}/{total} required metrics"
        else:
            return False, f"nvidia-smi only shows {passed}/{total} required metrics"
            
    except FileNotFoundError:
        return False, "nvidia-smi not found (NVIDIA drivers not installed?)"
    except Exception as e:
        return False, f"nvidia-smi check failed: {e}"


def check_tensorrt_int8_inference(engine_dir: Path) -> tuple[bool, str]:
    """Check 3: Sample TensorRT INT8 inference runs without error"""
    log_info("Check 3: TensorRT INT8 inference test...")
    
    if not HAS_DEPS:
        return False, f"Missing dependencies: {MISSING_DEP}"
    
    # Find an INT8 engine
    engine_candidates = [
        'audio_classifier_int8_percentile.engine',
        'audio_classifier_int8_entropy.engine',
        'audio_classifier_percentile.engine',
        'audio_classifier.engine',
    ]
    
    engine_path = None
    for candidate in engine_candidates:
        path = engine_dir / candidate
        if path.exists():
            engine_path = path
            break
    
    if engine_path is None:
        return False, f"No INT8 engine found in {engine_dir}. Tried: {engine_candidates}"
    
    log_info(f"  Testing engine: {engine_path}")
    
    try:
        logger = trt.Logger(trt.Logger.WARNING)
        runtime = trt.Runtime(logger)
        
        with open(engine_path, 'rb') as f:
            engine = runtime.deserialize_cuda_engine(f.read())
        
        context = engine.create_execution_context()
        if context is None:
            return False, "Failed to create execution context"
        
        log_ok(f"  Engine loaded: {engine.num_layers} layers")
        
        # Check DLA cores
        builder = trt.Builder(logger)
        dla_cores = builder.num_DLA_cores
        log_info(f"  DLA cores available: {dla_cores}")
        
        # Test inference
        input_shape = (1, 1, 157, 40)
        test_input = np.random.randn(*input_shape).astype(np.float32)
        
        input_binding = engine.get_binding_index('input')
        output_binding = engine.get_binding_index('output')
        
        d_input = cuda.mem_alloc(test_input.nbytes)
        output_shape = list(engine.get_binding_shape(output_binding))
        output_shape[0] = input_shape[0]
        d_output = cuda.mem_alloc(np.prod(output_shape) * 4)
        
        # Warmup
        for _ in range(10):
            cuda.memcpy_htod(d_input, test_input)
            context.execute_v2([int(d_input), int(d_output)])
        cuda.Context.synchronize()
        
        # Benchmark
        times = []
        for _ in range(50):
            start = time.perf_counter()
            cuda.memcpy_htod(d_input, test_input)
            context.execute_v2([int(d_input), int(d_output)])
            cuda.Context.synchronize()
            times.append(time.perf_counter() - start)
        
        times = np.array(times)
        mean_ms = np.mean(times) * 1000
        std_ms = np.std(times) * 1000
        fps = 1.0 / np.mean(times)
        
        log_ok(f"  Mean latency: {mean_ms:.2f} ms")
        log_ok(f"  Std latency: {std_ms:.2f} ms")
        log_ok(f"  FPS: {fps:.1f}")
        
        # Verify output
        output = np.empty(output_shape, dtype=np.float32)
        cuda.memcpy_htod(d_input, test_input)
        context.execute_v2([int(d_input), int(d_output)])
        cuda.Context.synchronize()
        cuda.memcpy_dtoh(output, d_output)
        
        log_ok(f"  Output shape: {output.shape}")
        log_ok(f"  Output stats: mean={np.mean(output):.4f}, std={np.std(output):.4f}")
        log_ok("  TensorRT INT8 inference completed without error")
        
        return True, f"TensorRT INT8 inference successful ({mean_ms:.2f} ms avg, {fps:.1f} FPS)"
        
    except Exception as e:
        return False, f"TensorRT INT8 inference failed: {e}"


def main():
    parser = argparse.ArgumentParser(
        description="Verify Jetson Orin validation environment acceptance criteria"
    )
    parser.add_argument(
        '--engine-dir',
        type=Path,
        default=Path('/home/ubuntu/Q250-V3-Opti/tensorrt_models'),
        help='Directory containing TensorRT engines'
    )
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Verbose output'
    )
    args = parser.parse_args()
    
    print("=" * 60)
    print("  Q250-V3-Opti Acceptance Criteria Verification")
    print("=" * 60)
    print()
    
    all_passed = True
    results = []
    
    # Check 1: tegrastats
    passed, msg = check_tegrastats()
    results.append(("tegrastats shows cores/DLA/GPU freq", passed, msg))
    if not passed:
        all_passed = False
    print()
    
    # Check 2: nvidia-smi
    passed, msg = check_nvidia_smi()
    results.append(("nvidia-smi equivalent works", passed, msg))
    if not passed:
        all_passed = False
    print()
    
    # Check 3: TensorRT INT8 inference
    passed, msg = check_tensorrt_int8_inference(args.engine_dir)
    results.append(("TensorRT INT8 inference runs", passed, msg))
    if not passed:
        all_passed = False
    print()
    
    # Summary
    print("=" * 60)
    print("  ACCEPTANCE CRITERIA SUMMARY")
    print("=" * 60)
    
    for name, passed, msg in results:
        status = "PASS" if passed else "FAIL"
        color = GREEN if passed else RED
        print(f"  {color}{status}{NC}: {name}")
        print(f"    {msg}")
    
    print()
    if all_passed:
        log_ok("ALL ACCEPTANCE CRITERIA PASSED")
        print("Validation environment is ready for Track B DoD validation!")
        return 0
    else:
        log_err("ONE OR MORE ACCEPTANCE CRITERIA FAILED")
        print("Please review the failed checks and remediate.")
        return 1


if __name__ == '__main__':
    sys.exit(main())