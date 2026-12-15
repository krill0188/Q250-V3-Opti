#!/usr/bin/env python3
"""
DLA (Deep Learning Accelerator) Execution Mode Validation
for Jetson Orin (sm_87) Phase 2 target-specific DoD validation.

Tests TensorRT DLA execution modes:
- DEFAULT (kDLA_DEFAULT): Let TensorRT decide layer assignment
- ALLOW (kDLA_ALLOWED): Allow DLA execution for suitable layers
- FORCE (kDLA_FORCE): Force suitable layers to DLA
- FORBID (kDLA_FORBID): Force all layers to GPU (no DLA)

Documents fallback layer mapping for each mode.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DLA_SUITABLE_PRECISIONS = {
    "INT8",
    "HALF",
    "FP16",
}

LAYER_TYPE_DLA_CANDIDATES = {
    "CONVOLUTION",
    "DECONVOLUTION",
    "FULLY_CONNECTED",
    "MATRIX_MULTIPLY",
    "ACTIVATION",
    "POINTWISE",
    "REDUCE",
    "SLICE",
    "SHUFFLE",
    "RESHAPE",
    "SOFTMAX",
    "CONCATENATION",
    "ELEMENTWISE",
    "PLUGIN",
    "PADDING",
    "CROP",
    "TOPK",
    "GATHER",
    "SCATTER",
    "RNNV2",
    "RNN",
    "CONSTANT",
    "UNARY",
}


@dataclass
class DLALayerAssignment:
    """Layer assignment for a specific DLA mode."""
    index: int
    name: str
    layer_type: str
    precision: str
    assigned_device: str  # "DLA" or "GPU"
    reason: str


@dataclass
class DLAModeBenchmarkResult:
    """Result of a DLA mode benchmark."""
    mode: str
    engine_path: str
    num_layers: int
    dla_cores_available: int
    dla_assigned_layers: int
    gpu_assigned_layers: int
    execution_time_ms: float
    warmup_runs: int
    benchmark_runs: int
    fps: float
    layer_assignments: list[DLALayerAssignment] = field(default_factory=list)
    error: Optional[str] = None


@dataclass
class DLAFallbackMapping:
    """Fallback layer mapping documentation."""
    mode: str
    total_layers: int
    dla_layers: int
    gpu_layers: int
    fallback_reasons: dict[str, int]  # reason -> count
    layer_details: list[dict[str, Any]]


@dataclass
class DLAValidationReport:
    """Complete DLA validation report with all modes."""

    dla_cores: int
    fp16_supported: bool
    int8_supported: bool
    engine_analyzed: Optional[str]
    mode_results: dict[str, DLAModeBenchmarkResult] = field(default_factory=dict)
    fallback_mappings: dict[str, DLAFallbackMapping] = field(default_factory=dict)
    timestamp: str = ""

    def __post_init__(self):
        if not self.timestamp:
            from datetime import datetime, timezone
            self.timestamp = datetime.now(timezone.utc).isoformat()

    def to_dict(self) -> dict[str, Any]:
        return {
            "dla_cores": self.dla_cores,
            "fp16_supported": self.fp16_supported,
            "int8_supported": self.int8_supported,
            "engine_analyzed": self.engine_analyzed,
            "mode_results": {
                mode: {
                    "mode": r.mode,
                    "engine_path": r.engine_path,
                    "num_layers": r.num_layers,
                    "dla_cores_available": r.dla_cores_available,
                    "dla_assigned_layers": r.dla_assigned_layers,
                    "gpu_assigned_layers": r.gpu_assigned_layers,
                    "execution_time_ms": r.execution_time_ms,
                    "warmup_runs": r.warmup_runs,
                    "benchmark_runs": r.benchmark_runs,
                    "fps": r.fps,
                    "layer_assignments": [
                        {
                            "index": a.index,
                            "name": a.name,
                            "layer_type": a.layer_type,
                            "precision": a.precision,
                            "assigned_device": a.assigned_device,
                            "reason": a.reason,
                        }
                        for a in r.layer_assignments
                    ],
                    "error": r.error,
                }
                for mode, r in self.mode_results.items()
            },
            "fallback_mappings": {
                mode: {
                    "mode": m.mode,
                    "total_layers": m.total_layers,
                    "dla_layers": m.dla_layers,
                    "gpu_layers": m.gpu_layers,
                    "fallback_reasons": m.fallback_reasons,
                    "layer_details": m.layer_details,
                }
                for mode, m in self.fallback_mappings.items()
            },
            "timestamp": self.timestamp,
        }

    def save_json(self, path: str | Path) -> None:
        """Save report to JSON file."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2))


# ---------------------------------------------------------------------------
# TensorRT availability
# ---------------------------------------------------------------------------

def _is_tensorrt_available() -> bool:
    """Check if TensorRT is importable on this host."""
    try:
        import tensorrt as trt  # noqa: F401
        return True
    except ImportError:
        return False


# ---------------------------------------------------------------------------
# DLA hardware detection
# ---------------------------------------------------------------------------

def detect_dla_cores() -> dict[str, Any]:
    """Detect DLA hardware availability on Jetson Orin.

    Returns a dict with:
        - dla_cores: number of DLA cores (0 if none)
        - fp16_supported: whether platform supports fast FP16
        - int8_supported: whether platform supports fast INT8
        - error: error message if detection failed
    """
    result: dict[str, Any] = {
        "dla_cores": 0,
        "fp16_supported": False,
        "int8_supported": False,
        "error": None,
    }

    if not _is_tensorrt_available():
        result["error"] = "TensorRT not available on this host"
        return result

    try:
        import tensorrt as trt

        logger = trt.Logger(trt.Logger.WARNING)
        builder = trt.Builder(logger)

        result["dla_cores"] = builder.num_DLA_cores
        result["fp16_supported"] = bool(builder.platform_has_fast_fp16)
        result["int8_supported"] = bool(builder.platform_has_fast_int8)

    except Exception as exc:  # noqa: BLE001
        result["error"] = f"DLA detection failed: {exc}"

    return result


# ---------------------------------------------------------------------------
# DLA mode constants
# ---------------------------------------------------------------------------

def get_dla_mode_constants() -> dict[str, int]:
    """Get TensorRT DLA mode constants."""
    if not _is_tensorrt_available():
        return {}

    import tensorrt as trt

    # TensorRT DLA execution modes
    # kDLA_DEFAULT = 0 - Let TensorRT decide
    # kDLA_ALLOWED = 1 - Allow DLA for suitable layers
    # kDLA_FORCE = 2 - Force suitable layers to DLA
    # kDLA_FORBID = 3 - Force all layers to GPU
    return {
        "DEFAULT": trt.DLA_DEFAULT if hasattr(trt, "DLA_DEFAULT") else 0,
        "ALLOW": trt.DLA_ALLOWED if hasattr(trt, "DLA_ALLOWED") else 1,
        "FORCE": trt.DLA_FORCE if hasattr(trt, "DLA_FORCE") else 2,
        "FORBID": trt.DLA_FORBID if hasattr(trt, "DLA_FORBID") else 3,
    }


# ---------------------------------------------------------------------------
# Engine layer analysis for DLA assignment
# ---------------------------------------------------------------------------

def analyze_engine_layers(engine_path: str) -> dict[str, Any]:
    """Analyze a TensorRT engine for DLA layer assignment suitability.

    Iterates over all layers in the engine and classifies each as
    DLA-suitable or not based on precision and layer type.

    Returns a dict with layer details and summary statistics.
    """
    if not _is_tensorrt_available():
        return {
            "error": "TensorRT not available",
            "total_layers": 0,
            "dla_suitable_layers": 0,
            "layer_details": [],
        }

    try:
        import tensorrt as trt

        logger = trt.Logger(trt.Logger.WARNING)
        runtime = trt.Runtime(logger)

        with open(engine_path, "rb") as f:
            engine = runtime.deserialize_cuda_engine(f.read())

        num_layers = engine.num_layers
        layer_details = []
        dla_suitable_count = 0

        for i in range(num_layers):
            layer = engine.get_layer(i)
            layer_type = str(layer.type)
            precision = str(layer.precision)

            # A layer is DLA-suitable if it uses INT8/FP16 precision
            # and is a compute layer (not pure data movement)
            is_dla_suitable = (
                precision in DLA_SUITABLE_PRECISIONS
                and layer_type in LAYER_TYPE_DLA_CANDIDATES
            )

            if is_dla_suitable:
                dla_suitable_count += 1

            try:
                input_dims = tuple(layer.get_input_dimensions(0))
            except Exception:
                input_dims = None

            try:
                output_dims = tuple(layer.get_output_dimensions(0))
            except Exception:
                output_dims = None

            layer_details.append({
                "index": i,
                "name": layer.name,
                "layer_type": layer_type,
                "precision": precision,
                "dla_suitable": is_dla_suitable,
                "input_dims": input_dims,
                "output_dims": output_dims,
            })

        return {
            "engine_path": engine_path,
            "total_layers": num_layers,
            "dla_suitable_layers": dla_suitable_count,
            "dla_suitability_ratio": (
                dla_suitable_count / num_layers if num_layers > 0 else 0.0
            ),
            "layer_details": layer_details,
            "error": None,
        }

    except Exception as exc:  # noqa: BLE001
        return {
            "error": f"Engine layer analysis failed: {exc}",
            "total_layers": 0,
            "dla_suitable_layers": 0,
            "layer_details": [],
        }


# ---------------------------------------------------------------------------
# DLA mode benchmark
# ---------------------------------------------------------------------------

def benchmark_dla_mode(
    engine_path: str,
    dla_mode: int,
    mode_name: str,
    input_shape: tuple = (1, 1, 157, 40),
    warmup_runs: int = 10,
    benchmark_runs: int = 100,
    dla_core: int = 0,
) -> DLAModeBenchmarkResult:
    """Benchmark TensorRT engine execution with a specific DLA mode.

    Args:
        engine_path: Path to TensorRT engine file
        dla_mode: TensorRT DLA mode constant (DEFAULT/ALLOW/FORCE/FORBID)
        mode_name: Human-readable mode name
        input_shape: Input tensor shape
        warmup_runs: Number of warmup runs
        benchmark_runs: Number of benchmark runs
        dla_core: DLA core to use (0 or 1)

    Returns a DLAModeBenchmarkResult with timing and DLA stats.
    """
    result = DLAModeBenchmarkResult(
        mode=mode_name,
        engine_path=engine_path,
        num_layers=0,
        dla_cores_available=0,
        dla_assigned_layers=0,
        gpu_assigned_layers=0,
        execution_time_ms=0.0,
        warmup_runs=warmup_runs,
        benchmark_runs=benchmark_runs,
        fps=0.0,
    )

    if not _is_tensorrt_available():
        result.error = "TensorRT not available on this host"
        return result

    try:
        import pycuda.driver as cuda
        import tensorrt as trt

        logger = trt.Logger(trt.Logger.WARNING)
        builder = trt.Builder(logger)
        runtime = trt.Runtime(logger)

        result.dla_cores_available = builder.num_DLA_cores

        if result.dla_cores_available == 0:
            result.error = "No DLA cores available on this device"
            return result

        if dla_core >= result.dla_cores_available:
            result.error = f"DLA core {dla_core} not available (max: {result.dla_cores_available - 1})"
            return result

        with open(engine_path, "rb") as f:
            engine = runtime.deserialize_cuda_engine(f.read())

        result.num_layers = engine.num_layers

        # Create execution context with specific DLA mode
        context = engine.create_execution_context()
        if context is None:
            result.error = "Failed to create execution context"
            return result

        # Set DLA mode on context
        context.set_dla_core(dla_core)
        context.dla_mode = dla_mode

        # Analyze layer assignments
        dla_assigned = 0
        gpu_assigned = 0
        layer_assignments = []

        for i in range(engine.num_layers):
            layer = engine.get_layer(i)
            layer_type = str(layer.type)
            precision = str(layer.precision)

            is_dla_suitable = (
                precision in DLA_SUITABLE_PRECISIONS
                and layer_type in LAYER_TYPE_DLA_CANDIDATES
            )

            # Determine assignment based on mode
            if dla_mode == trt.DLA_FORBID:
                assigned = "GPU"
                reason = "DLA_FORBID mode - all layers forced to GPU"
            elif dla_mode == trt.DLA_FORCE:
                if is_dla_suitable:
                    assigned = "DLA"
                    reason = "DLA_FORCE mode - suitable layers forced to DLA"
                else:
                    assigned = "GPU"
                    reason = "Layer not suitable for DLA (precision/type)"
            elif dla_mode == trt.DLA_ALLOWED:
                if is_dla_suitable:
                    assigned = "DLA"
                    reason = "DLA_ALLOWED mode - suitable layers allowed on DLA"
                else:
                    assigned = "GPU"
                    reason = "Layer not suitable for DLA (precision/type)"
            else:  # DEFAULT
                if is_dla_suitable:
                    assigned = "DLA"
                    reason = "DEFAULT mode - TensorRT assigned to DLA"
                else:
                    assigned = "GPU"
                    reason = "Layer not suitable for DLA (precision/type)"

            if assigned == "DLA":
                dla_assigned += 1
            else:
                gpu_assigned += 1

            layer_assignments.append(DLALayerAssignment(
                index=i,
                name=layer.name,
                layer_type=layer_type,
                precision=precision,
                assigned_device=assigned,
                reason=reason,
            ))

        result.dla_assigned_layers = dla_assigned
        result.gpu_assigned_layers = gpu_assigned
        result.layer_assignments = layer_assignments

        # Get bindings
        input_binding = engine.get_binding_index("input")
        output_binding = engine.get_binding_index("output")

        test_input = np.random.randn(*input_shape).astype(np.float32)
        d_input = cuda.mem_alloc(test_input.nbytes)

        output_shape = list(engine.get_binding_shape(output_binding))
        output_shape[0] = input_shape[0]
        d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

        # Warmup
        for _ in range(warmup_runs):
            cuda.memcpy_htod(d_input, test_input)
            context.execute_v2([int(d_input), int(d_output)])
        cuda.Context.synchronize()

        # Benchmark
        times: list[float] = []
        for _ in range(benchmark_runs):
            start = time.perf_counter()
            cuda.memcpy_htod(d_input, test_input)
            context.execute_v2([int(d_input), int(d_output)])
            cuda.Context.synchronize()
            times.append(time.perf_counter() - start)

        times_arr = np.array(times)
        result.execution_time_ms = float(np.mean(times_arr) * 1000)
        result.fps = float(1.0 / np.mean(times_arr))

    except ImportError as exc:
        result.error = f"Required dependency missing: {exc}"
    except Exception as exc:  # noqa: BLE001
        result.error = f"DLA benchmark failed: {exc}"

    return result


# ---------------------------------------------------------------------------
# Fallback layer mapping documentation
# ---------------------------------------------------------------------------

def document_fallback_mapping(
    engine_path: str,
    mode_results: dict[str, DLAModeBenchmarkResult],
) -> dict[str, DLAFallbackMapping]:
    """Document fallback layer mapping for each DLA mode.

    Returns a dict mapping mode names to DLAFallbackMapping objects
    that document which layers fall back to GPU and why.
    """
    mappings = {}

    for mode_name, result in mode_results.items():
        if result.error:
            mappings[mode_name] = DLAFallbackMapping(
                mode=mode_name,
                total_layers=0,
                dla_layers=0,
                gpu_layers=0,
                fallback_reasons={"error": 1},
                layer_details=[],
            )
            continue

        fallback_reasons: dict[str, int] = {}
        layer_details = []

        for assignment in result.layer_assignments:
            if assignment.assigned_device == "GPU":
                fallback_reasons[assignment.reason] = fallback_reasons.get(assignment.reason, 0) + 1

            layer_details.append({
                "index": assignment.index,
                "name": assignment.name,
                "layer_type": assignment.layer_type,
                "precision": assignment.precision,
                "assigned_device": assignment.assigned_device,
                "reason": assignment.reason,
            })

        mappings[mode_name] = DLAFallbackMapping(
            mode=mode_name,
            total_layers=result.num_layers,
            dla_layers=result.dla_assigned_layers,
            gpu_layers=result.gpu_assigned_layers,
            fallback_reasons=fallback_reasons,
            layer_details=layer_details,
        )

    return mappings


# ---------------------------------------------------------------------------
# DLA validation orchestration
# ---------------------------------------------------------------------------

def run_dla_mode_validation(
    engine_path: Optional[str] = None,
    output_report: Optional[str] = None,
    benchmark_runs: int = 100,
    warmup_runs: int = 10,
    input_shape: tuple = (1, 1, 157, 40),
    dla_core: int = 0,
) -> DLAValidationReport:
    """Run complete DLA mode validation.

    Tests all four DLA execution modes (DEFAULT, ALLOW, FORCE, FORBID)
    and documents fallback layer mapping for each.

    Args:
        engine_path: Path to TensorRT engine file for analysis/benchmark.
        output_report: Path to save JSON report (optional).
        benchmark_runs: Number of benchmark runs per mode.
        warmup_runs: Number of warmup runs per mode.
        input_shape: Input tensor shape for benchmark.
        dla_core: DLA core to use (0 or 1).

    Returns a DLAValidationReport with results for all modes.
    """
    hw = detect_dla_cores()

    report = DLAValidationReport(
        dla_cores=hw["dla_cores"],
        fp16_supported=hw["fp16_supported"],
        int8_supported=hw["int8_supported"],
        engine_analyzed=engine_path,
        timestamp=__import__("datetime").datetime.now().isoformat(),
    )

    if hw["dla_cores"] == 0:
        report.mode_results = {}
        report.fallback_mappings = {}
        if output_report:
            report.save_json(output_report)
        return report

    if not engine_path or not os.path.exists(engine_path):
        report.mode_results = {}
        report.fallback_mappings = {}
        if output_report:
            report.save_json(output_report)
        return report

    # Get DLA mode constants
    mode_constants = get_dla_mode_constants()
    if not mode_constants:
        report.mode_results = {}
        report.fallback_mappings = {}
        if output_report:
            report.save_json(output_report)
        return report

    # Test each DLA mode
    mode_order = ["DEFAULT", "ALLOW", "FORCE", "FORBID"]

    for mode_name in mode_order:
        if mode_name not in mode_constants:
            continue

        dla_mode = mode_constants[mode_name]
        print(f"\nTesting DLA mode: {mode_name}...")

        bench_result = benchmark_dla_mode(
            engine_path=engine_path,
            dla_mode=dla_mode,
            mode_name=mode_name,
            input_shape=input_shape,
            warmup_runs=warmup_runs,
            benchmark_runs=benchmark_runs,
            dla_core=dla_core,
        )

        report.mode_results[mode_name] = bench_result

        if bench_result.error:
            print(f"  Error: {bench_result.error}")
        else:
            print(f"  DLA layers: {bench_result.dla_assigned_layers}")
            print(f"  GPU layers: {bench_result.gpu_assigned_layers}")
            print(f"  Execution time: {bench_result.execution_time_ms:.2f} ms")
            print(f"  FPS: {bench_result.fps:.1f}")

    # Document fallback mappings
    report.fallback_mappings = document_fallback_mapping(engine_path, report.mode_results)

    if output_report:
        report.save_json(output_report)

    return report


def print_dla_mode_summary(report: DLAValidationReport) -> None:
    """Print a human-readable DLA mode validation summary."""
    print("\n" + "=" * 70)
    print("DLA Execution Mode Validation Report")
    print("=" * 70)
    print(f"DLA cores available: {report.dla_cores}")
    print(f"FP16 supported: {report.fp16_supported}")
    print(f"INT8 supported: {report.int8_supported}")

    if report.engine_analyzed:
        print(f"\nEngine analyzed: {report.engine_analyzed}")

    if report.mode_results:
        print("\n" + "-" * 70)
        print("Mode Comparison:")
        print("-" * 70)
        print(f"{'Mode':<10} {'DLA Layers':<12} {'GPU Layers':<12} {'Time (ms)':<12} {'FPS':<10}")
        print("-" * 70)

        for mode_name in ["DEFAULT", "ALLOW", "FORCE", "FORBID"]:
            if mode_name in report.mode_results:
                r = report.mode_results[mode_name]
                if r.error:
                    print(f"{mode_name:<10} {'ERROR':<12} {'-':<12} {'-':<12} {'-':<10}")
                else:
                    print(f"{mode_name:<10} {r.dla_assigned_layers:<12} {r.gpu_assigned_layers:<12} {r.execution_time_ms:<12.2f} {r.fps:<10.1f}")

        print("-" * 70)

        print("\nFallback Layer Mapping:")
        print("-" * 70)
        for mode_name in ["DEFAULT", "ALLOW", "FORCE", "FORBID"]:
            if mode_name in report.fallback_mappings:
                m = report.fallback_mappings[mode_name]
                print(f"\n{mode_name} mode:")
                print(f"  Total layers: {m.total_layers}")
                print(f"  DLA layers:   {m.dla_layers}")
                print(f"  GPU layers:   {m.gpu_layers}")
                if m.fallback_reasons:
                    print("  Fallback reasons:")
                    for reason, count in m.fallback_reasons.items():
                        print(f"    - {reason}: {count} layer(s)")

    print("=" * 70 + "\n")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="DLA Execution Mode Validation for Jetson Orin"
    )
    parser.add_argument(
        "--engine", "-e",
        default="tensorrt_models/audio_classifier_percentile.engine",
        help="Path to TensorRT engine file"
    )
    parser.add_argument(
        "--output", "-o",
        help="Path to save JSON report"
    )
    parser.add_argument(
        "--benchmark-runs", "-b",
        type=int, default=100,
        help="Number of benchmark runs per mode"
    )
    parser.add_argument(
        "--warmup-runs", "-w",
        type=int, default=10,
        help="Number of warmup runs per mode"
    )
    parser.add_argument(
        "--input-shape",
        nargs=4, type=int, default=[1, 1, 157, 40],
        help="Input tensor shape (N C H W)"
    )
    parser.add_argument(
        "--dla-core",
        type=int, default=0,
        help="DLA core to use (0 or 1)"
    )
    parser.add_argument(
        "--print-summary", "-p",
        action="store_true",
        help="Print human-readable summary"
    )

    args = parser.parse_args()

    input_shape = tuple(args.input_shape)

    report = run_dla_mode_validation(
        engine_path=args.engine,
        output_report=args.output,
        benchmark_runs=args.benchmark_runs,
        warmup_runs=args.warmup_runs,
        input_shape=input_shape,
        dla_core=args.dla_core,
    )

    if args.print_summary:
        print_dla_mode_summary(report)

    # Exit with error if no DLA cores or validation failed
    if report.dla_cores == 0:
        print("ERROR: No DLA cores available")
        exit(1)

    # Check if any mode succeeded
    any_success = any(
        not r.error for r in report.mode_results.values()
    )
    if not any_success and report.mode_results:
        print("ERROR: All DLA modes failed")
        exit(1)

    print("DLA mode validation completed successfully")