#!/usr/bin/env python3
"""
NSight Compute / NSight Systems Profiling for ARM64 sm_87 TensorRT Engines

Profiles TensorRT engines on Jetson Orin (sm_87) to analyze:
- GPU occupancy (achieved vs theoretical)
- Memory throughput (DRAM, L2 cache)
- Kernel selection (FP16 tensor cores, INT8 DP4A, etc.)
- Compute utilization
- Launch statistics

Run on Jetson Orin target (requires root for NSight):
    sudo python tests/test_nsight_profiling.py --engine fp16 --duration 30

Or via NSight CLI directly:
    ncu --target-processes all --metrics sm__throughput.avg.pct_of_peak_sustained_elapsed,dram__throughput.avg.pct_of_peak_sustained_elapsed python -c "..."
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Dict, List, Optional

import numpy as np

try:
    import pycuda.autoinit
    import pycuda.driver as cuda
    import tensorrt as trt

    HAS_DEPS = True
except ImportError:
    HAS_DEPS = False

TENSORRT_DIR = Path(
    os.environ.get("Q250_TENSORRT_DIR", "~/Q250-V3-Opti/tensorrt_models")
).expanduser()

ENGINE_CONFIGS = {
    "fp32": "audio_classifier_fp32.engine",
    "fp16": "audio_classifier_fp16.engine",
    "fp16_tf32": "audio_classifier_fp16_tf32.engine",
    "int8_entropy": "audio_classifier_int8_entropy.engine",
    "int8_percentile": "audio_classifier_int8_percentile.engine",
    "mixed_fp16_int8": "audio_classifier_mixed_fp16_int8.engine",
}

INPUT_SHAPE = (1, 1, 157, 40)

# NCU metrics for sm_87 (Ampere)
NCU_METRICS = [
    "sm__throughput.avg.pct_of_peak_sustained_elapsed",  # SM throughput
    "dram__throughput.avg.pct_of_peak_sustained_elapsed",  # DRAM throughput
    "l2_cache__throughput.avg.pct_of_peak_sustained_elapsed",  # L2 cache throughput
    "achieved_occupancy",  # Achieved occupancy
    "theoretical_occupancy",  # Theoretical occupancy
    "elapsed_cycles",  # Elapsed cycles
    "smsp__cycles_active.avg.pct_of_peak_sustained_elapsed",  # SM active cycles
    "smsp__inst_executed_pipe_tensor.avg.per_cycle_active",  # Tensor core utilization
    "smsp__inst_executed_pipe_lsu.avg.per_cycle_active",  # LSU utilization
    "smsp__inst_executed_pipe_alu.avg.per_cycle_active",  # ALU utilization
]

NSYS_METRICS = [
    "gpu-context-switch",
    "gpu-kernel",
    "gpu-memcpy",
    "gpu-memset",
    "cuda-api",
    "osrt-api",
]


def log_info(msg):
    print(f"[INFO] {msg}")


def log_ok(msg):
    print(f"[OK]   {msg}")


def log_warn(msg):
    print(f"[WARN] {msg}")


def log_err(msg):
    print(f"[ERR]  {msg}", file=sys.stderr)


def _get_engine_path(engine_name: str) -> Optional[Path]:
    path = TENSORRT_DIR / engine_name
    if path.exists():
        return path
    return None


def _load_engine(engine_path: Path):
    logger = trt.Logger(trt.Logger.WARNING)
    runtime = trt.Runtime(logger)
    with open(engine_path, "rb") as f:
        engine = runtime.deserialize_cuda_engine(f.read())
    return engine


def _run_inference_loop(engine_path: Path, duration_seconds: int, batch_size: int = 1):
    """Run inference loop for profiling."""
    engine = _load_engine(engine_path)
    context = engine.create_execution_context()

    input_binding = engine.get_binding_index("input")
    output_binding = engine.get_binding_index("output")

    input_shape = list(INPUT_SHAPE)
    input_shape[0] = batch_size
    test_input = np.random.randn(*input_shape).astype(np.float32)

    d_input = cuda.mem_alloc(test_input.nbytes)
    output_shape = list(engine.get_binding_shape(output_binding))
    output_shape[0] = batch_size
    d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

    # Warmup
    for _ in range(20):
        cuda.memcpy_htod(d_input, test_input)
        context.execute_v2([int(d_input), int(d_output)])
    cuda.Context.synchronize()

    # Timed loop
    start_time = time.time()
    iterations = 0
    while time.time() - start_time < duration_seconds:
        cuda.memcpy_htod(d_input, test_input)
        context.execute_v2([int(d_input), int(d_output)])
        cuda.Context.synchronize()
        iterations += 1

    elapsed = time.time() - start_time
    log_info(f"Ran {iterations} iterations in {elapsed:.1f}s ({iterations/elapsed:.1f} FPS)")
    return iterations, elapsed


def run_ncu_profiling(engine_key: str, duration: int = 30, output_dir: Path = None):
    """Run NSight Compute (NCU) profiling on a TensorRT engine."""
    engine_path = _get_engine_path(ENGINE_CONFIGS[engine_key])
    if engine_path is None:
        log_err(f"Engine not found: {engine_key}")
        return False

    if output_dir is None:
        output_dir = Path(f"ncu_results_{engine_key}")
    output_dir.mkdir(parents=True, exist_ok=True)

    log_info(f"Running NCU profiling on {engine_key} engine...")
    log_info(f"Engine: {engine_path}")

    # Build NCU command
    ncu_cmd = [
        "ncu",
        "--target-processes",
        "all",
        "--metrics",
        ",".join(NCU_METRICS),
        "--csv",
        "--log-file",
        str(output_dir / f"ncu_{engine_key}.log"),
        "--export",
        str(output_dir / f"ncu_{engine_key}"),
        "--force-overwrite",
        "python3",
        "-c",
        f"""
import numpy as np
import tensorrt as trt
import pycuda.driver as cuda
import pycuda.autoinit
import time

engine_path = Path("{engine_path}")
logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)
with open(engine_path, "rb") as f:
    engine = runtime.deserialize_cuda_engine(f.read())
context = engine.create_execution_context()

input_binding = engine.get_binding_index("input")
output_binding = engine.get_binding_index("output")

input_shape = [1, 1, 157, 40]
test_input = np.random.randn(*input_shape).astype(np.float32)

d_input = cuda.mem_alloc(test_input.nbytes)
output_shape = list(engine.get_binding_shape(output_binding))
output_shape[0] = 1
d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

# Warmup
for _ in range(20):
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
cuda.Context.synchronize()

# Profile loop
start = time.time()
while time.time() - start < {duration}:
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
cuda.Context.synchronize()
""",
    ]

    try:
        log_info(f"Running NCU (this may take {duration*2}s+)...")
        result = subprocess.run(ncu_cmd, capture_output=True, text=True, timeout=duration * 4)
        if result.returncode == 0:
            log_ok(f"NCU profiling completed for {engine_key}")
            log_info(f"Results in: {output_dir}")
            return True
        else:
            log_err(f"NCU failed: {result.stderr[:500]}")
            return False
    except subprocess.TimeoutExpired:
        log_err("NCU timed out")
        return False
    except Exception as e:
        log_err(f"NCU error: {e}")
        return False


def run_nsys_profiling(engine_key: str, duration: int = 30, output_dir: Path = None):
    """Run NSight Systems (NSYS) profiling on a TensorRT engine."""
    engine_path = _get_engine_path(ENGINE_CONFIGS[engine_key])
    if engine_path is None:
        log_err(f"Engine not found: {engine_key}")
        return False

    if output_dir is None:
        output_dir = Path(f"nsys_results_{engine_key}")
    output_dir.mkdir(parents=True, exist_ok=True)

    log_info(f"Running NSYS profiling on {engine_key} engine...")
    log_info(f"Engine: {engine_path}")

    nsys_cmd = [
        "nsys",
        "profile",
        "--target-processes",
        "all",
        "--trace",
        ",".join(NSYS_METRICS),
        "--duration",
        str(duration),
        "--output",
        str(output_dir / f"nsys_{engine_key}"),
        "--force-overwrite",
        "true",
        "python3",
        "-c",
        f"""
import numpy as np
import tensorrt as trt
import pycuda.driver as cuda
import pycuda.autoinit
import time

engine_path = Path("{engine_path}")
logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)
with open(engine_path, "rb") as f:
    engine = runtime.deserialize_cuda_engine(f.read())
context = engine.create_execution_context()

input_binding = engine.get_binding_index("input")
output_binding = engine.get_binding_index("output")

input_shape = [1, 1, 157, 40]
test_input = np.random.randn(*input_shape).astype(np.float32)

d_input = cuda.mem_alloc(test_input.nbytes)
output_shape = list(engine.get_binding_shape(output_binding))
output_shape[0] = 1
d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

# Warmup
for _ in range(20):
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
cuda.Context.synchronize()

# Profile loop
start = time.time()
while time.time() - start < {duration}:
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
cuda.Context.synchronize()
""",
    ]

    try:
        log_info(f"Running NSYS (this may take {duration+10}s+)...")
        result = subprocess.run(nsys_cmd, capture_output=True, text=True, timeout=duration * 2 + 30)
        if result.returncode == 0:
            log_ok(f"NSYS profiling completed for {engine_key}")
            log_info(f"Results in: {output_dir}")
            return True
        else:
            log_err(f"NSYS failed: {result.stderr[:500]}")
            return False
    except subprocess.TimeoutExpired:
        log_err("NSYS timed out")
        return False
    except Exception as e:
        log_err(f"NSYS error: {e}")
        return False


def analyze_ncu_results(engine_key: str, ncu_dir: Path) -> Dict:
    """Analyze NCU CSV output for key metrics."""
    csv_files = list(ncu_dir.glob(f"ncu_{engine_key}*.csv"))
    if not csv_files:
        log_warn(f"No NCU CSV files found for {engine_key}")
        return {}

    # Parse the main metrics CSV
    import csv

    results = {}
    for csv_file in csv_files:
        with open(csv_file, "r") as f:
            reader = csv.DictReader(f)
            for row in reader:
                metric_name = row.get("Metric Name", "")
                metric_value = row.get("Metric Value", "")
                if metric_name in NCU_METRICS:
                    results[metric_name] = metric_value

    return results


def generate_profiling_report(engine_keys: List[str], output_dir: Path):
    """Generate consolidated profiling report."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "profiling_report.md"
    lines = []
    lines.append("# NSight Profiling Report - ARM64 sm_87 TensorRT Engines")
    lines.append("")
    lines.append(f"**Generated:** {time.strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append(f"**Target:** Jetson Orin (sm_87)")
    lines.append("")

    for engine_key in engine_keys:
        lines.append(f"## {engine_key.upper()} Engine")
        lines.append("")

        ncu_dir = Path(f"ncu_results_{engine_key}")
        if ncu_dir.exists():
            ncu_results = analyze_ncu_results(engine_key, ncu_dir)
            if ncu_results:
                lines.append("### NCU Metrics")
                lines.append("")
                lines.append("| Metric | Value |")
                lines.append("|--------|-------|")
                for metric, value in ncu_results.items():
                    lines.append(f"| {metric} | {value} |")
                lines.append("")

        nsys_dir = Path(f"nsys_results_{engine_key}")
        if nsys_dir.exists():
            qdrep_files = list(nsys_dir.glob("*.qdrep"))
            if qdrep_files:
                lines.append("### NSYS Traces")
                lines.append("")
                for qdrep in qdrep_files:
                    lines.append(f"- {qdrep.name} (open with `nsys-ui {qdrep}`)")
                lines.append("")

    with open(report_path, "w") as f:
        f.write("\n".join(lines))

    log_ok(f"Profiling report generated: {report_path}")
    return report_path


def main():
    parser = argparse.ArgumentParser(
        description="NSight Compute/Systems profiling for ARM64 sm_87 TensorRT engines"
    )
    parser.add_argument(
        "--engine",
        "-e",
        choices=list(ENGINE_CONFIGS.keys()) + ["all"],
        default="all",
        help="Engine to profile (default: all)",
    )
    parser.add_argument(
        "--duration", "-d", type=int, default=30, help="Profiling duration in seconds (default: 30)"
    )
    parser.add_argument(
        "--tool",
        "-t",
        choices=["ncu", "nsys", "both"],
        default="both",
        help="Profiling tool to use (default: both)",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=Path,
        default=None,
        help="Output directory (default: per-engine directories)",
    )
    parser.add_argument(
        "--report-only", action="store_true", help="Only generate report from existing results"
    )

    args = parser.parse_args()

    if args.report_only:
        engines = [args.engine] if args.engine != "all" else list(ENGINE_CONFIGS.keys())
        output_dir = args.output_dir or Path("profiling_report")
        generate_profiling_report(engines, output_dir)
        return 0

    if not HAS_DEPS:
        log_err("TensorRT/pycuda not available")
        return 1

    engines = [args.engine] if args.engine != "all" else list(ENGINE_CONFIGS.keys())

    if args.report_only:
        output_dir = args.output_dir or Path("profiling_report")
        generate_profiling_report(engines, output_dir)
        return 0

    # Check for NCU/NSYS availability
    if args.tool in ("ncu", "both"):
        if subprocess.run(["which", "ncu"], capture_output=True).returncode != 0:
            log_err("ncu (NSight Compute) not found. Install NSight Compute.")
            return 1

    if args.tool in ("nsys", "both"):
        if subprocess.run(["which", "nsys"], capture_output=True).returncode != 0:
            log_err("nsys (NSight Systems) not found. Install NSight Systems.")
            return 1

    # Check root for NSYS
    if args.tool in ("nsys", "both") and os.geteuid() != 0:
        log_err("NSYS requires root privileges. Run with sudo.")
        return 1

    # Run profiling for each engine
    success_count = 0
    for engine_key in engines:
        log_info(f"\n{'='*60}")
        log_info(f"Profiling {engine_key}")
        log_info(f"{'='*60}")

        engine_path = _get_engine_path(ENGINE_CONFIGS[engine_key])
        if engine_path is None:
            log_warn(f"Engine {engine_key} not found, skipping")
            continue

        if args.tool in ("ncu", "both"):
            if run_ncu_profiling(engine_key, args.duration, args.output_dir):
                success_count += 1

        if args.tool in ("nsys", "both"):
            if run_nsys_profiling(engine_key, args.duration, args.output_dir):
                success_count += 1

    # Generate report
    output_dir = args.output_dir or Path("profiling_report")
    generate_profiling_report(engines, output_dir)

    log_info(f"\n{'='*60}")
    log_info(f"Profiling complete: {success_count}/{len(engines)*2} runs successful")
    log_info(f"Report: {output_dir}/profiling_report.md")

    return 0 if success_count > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
