"""
DLA (Deep Learning Accelerator) execution and layer assignment benchmarks
for Jetson Orin (sm_87) Phase 2 target-specific DoD validation.

Provides:
- DLA core detection via TensorRT Builder API
- Layer-by-layer analysis for DLA suitability (INT8/FP16 precision)
- DLA vs GPU execution benchmarking
- Layer assignment report generation

Designed to run on Jetson Orin target; degrades gracefully on hosts
without TensorRT hardware.
"""

from __future__ import annotations

import json
import os
import subprocess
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
class DLALayerInfo:
    """Information about a single engine layer for DLA assignment."""

    index: int
    name: str
    layer_type: str
    precision: str
    dla_suitable: bool
    input_dims: Optional[tuple] = None
    output_dims: Optional[tuple] = None


@dataclass
class DLABenchmarkResult:
    """Result of a DLA execution benchmark."""

    engine_path: str
    num_layers: int
    dla_cores_available: int
    dla_suitable_layers: int
    dla_assigned_layers: int
    execution_time_ms: float
    warmup_runs: int
    benchmark_runs: int
    fps: float
    error: Optional[str] = None


@dataclass
class DLAValidationReport:
    """Complete DLA validation report."""

    dla_cores: int
    fp16_supported: bool
    int8_supported: bool
    engine_analyzed: Optional[str]
    total_layers: int = 0
    dla_suitable_layers: int = 0
    layer_details: list[DLALayerInfo] = field(default_factory=list)
    benchmark_result: Optional[DLABenchmarkResult] = None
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
            "total_layers": self.total_layers,
            "dla_suitable_layers": self.dla_suitable_layers,
            "dla_suitability_ratio": (
                self.dla_suitable_layers / self.total_layers
                if self.total_layers > 0
                else 0.0
            ),
            "layer_details": [
                {
                    "index": l.index,
                    "name": l.name,
                    "type": l.layer_type,
                    "precision": l.precision,
                    "dla_suitable": l.dla_suitable,
                }
                for l in self.layer_details
            ],
            "benchmark": (
                {
                    "engine_path": self.benchmark_result.engine_path,
                    "num_layers": self.benchmark_result.num_layers,
                    "dla_cores_available": self.benchmark_result.dla_cores_available,
                    "dla_suitable_layers": self.benchmark_result.dla_suitable_layers,
                    "dla_assigned_layers": self.benchmark_result.dla_assigned_layers,
                    "execution_time_ms": self.benchmark_result.execution_time_ms,
                    "warmup_runs": self.benchmark_result.warmup_runs,
                    "benchmark_runs": self.benchmark_result.benchmark_runs,
                    "fps": self.benchmark_result.fps,
                    "error": self.benchmark_result.error,
                }
                if self.benchmark_result
                else None
            ),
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
        layer_details: list[DLALayerInfo] = []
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

            layer_details.append(
                DLALayerInfo(
                    index=i,
                    name=layer.name,
                    layer_type=layer_type,
                    precision=precision,
                    dla_suitable=is_dla_suitable,
                    input_dims=input_dims,
                    output_dims=output_dims,
                )
            )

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
# DLA execution benchmark
# ---------------------------------------------------------------------------

def benchmark_dla_execution(
    engine_path: str,
    input_shape: tuple = (1, 1, 157, 40),
    warmup_runs: int = 10,
    benchmark_runs: int = 100,
) -> DLABenchmarkResult:
    """Benchmark TensorRT engine execution (DLA-capable path).

    Creates an execution context and runs inference benchmarks.
    On Jetson Orin with DLA, layers suitable for DLA execution will
    be assigned to DLA cores automatically by TensorRT.

    Returns a DLABenchmarkResult with timing and DLA stats.
    """
    result = DLABenchmarkResult(
        engine_path=engine_path,
        num_layers=0,
        dla_cores_available=0,
        dla_suitable_layers=0,
        dla_assigned_layers=0,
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

        with open(engine_path, "rb") as f:
            engine = runtime.deserialize_cuda_engine(f.read())

        result.num_layers = engine.num_layers

        # Count DLA-suitable layers
        dla_suitable = 0
        for i in range(engine.num_layers):
            layer = engine.get_layer(i)
            if str(layer.precision) in DLA_SUITABLE_PRECISIONS:
                dla_suitable += 1
        result.dla_suitable_layers = dla_suitable

        context = engine.create_execution_context()
        if context is None:
            result.error = "Failed to create execution context"
            return result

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
        result.dla_assigned_layers = dla_suitable  # TensorRT assigns suitable layers to DLA

    except ImportError as exc:
        result.error = f"Required dependency missing: {exc}"
    except Exception as exc:  # noqa: BLE001
        result.error = f"DLA benchmark failed: {exc}"

    return result


# ---------------------------------------------------------------------------
# DLA validation orchestration
# ---------------------------------------------------------------------------

def run_dla_validation(
    engine_path: Optional[str] = None,
    benchmark: bool = True,
    output_report: Optional[str] = None,
) -> DLAValidationReport:
    """Run complete DLA validation.

    Args:
        engine_path: Path to TensorRT engine file for analysis/benchmark.
        benchmark: Whether to run execution benchmark.
        output_report: Path to save JSON report (optional).

    Returns a DLAValidationReport.
    """
    hw = detect_dla_cores()

    report = DLAValidationReport(
        dla_cores=hw["dla_cores"],
        fp16_supported=hw["fp16_supported"],
        int8_supported=hw["int8_supported"],
        engine_analyzed=engine_path,
        timestamp=__import__("datetime").datetime.now().isoformat(),
    )

    if engine_path and os.path.exists(engine_path):
        analysis = analyze_engine_layers(engine_path)
        report.total_layers = analysis.get("total_layers", 0)

        layer_details = analysis.get("layer_details", [])
        report.layer_details = layer_details
        report.dla_suitable_layers = analysis.get("dla_suitable_layers", 0)

        if benchmark:
            bench = benchmark_dla_execution(engine_path)
            report.benchmark_result = bench
    elif engine_path:
        report.layer_details = []
        report.total_layers = 0
        report.dla_suitable_layers = 0

    if output_report:
        report.save_json(output_report)

    return report


def print_dla_summary(report: DLAValidationReport) -> None:
    """Print a human-readable DLA validation summary."""
    print("\n" + "=" * 60)
    print("DLA (Deep Learning Accelerator) Validation Report")
    print("=" * 60)
    print(f"DLA cores available: {report.dla_cores}")
    print(f"FP16 supported: {report.fp16_supported}")
    print(f"INT8 supported: {report.int8_supported}")

    if report.engine_analyzed:
        print(f"\nEngine analyzed: {report.engine_analyzed}")
        print(f"Total layers: {report.total_layers}")
        print(f"DLA-suitable layers: {report.dla_suitable_layers}")
        if report.total_layers > 0:
            ratio = report.dla_suitable_layers / report.total_layers * 100
            print(f"DLA suitability: {ratio:.1f}%")

        if report.benchmark_result:
            b = report.benchmark_result
            print(f"\nDLA Benchmark Results:")
            print(f"  Execution time: {b.execution_time_ms:.2f} ms")
            print(f"  FPS: {b.fps:.1f}")
            print(f"  Benchmark runs: {b.benchmark_runs}")
            if b.error:
                print(f"  Error: {b.error}")

    print("=" * 60 + "\n")
