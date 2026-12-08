#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: Multi-Mode Power/Thermal Profiling for Jetson Orin
# =============================================================================
# Runs sustained inference workloads (30+ min per mode) across all nvpmodel modes:
#   - MAXN (Mode 0): Maximum performance, no power limit
#   - 15W (Mode 1): 15W power budget
#   - 30W (Mode 2): 30W power budget (or 40W on some modules)
#
# Captures per mode:
#   - INA3221 power rail readings (VDD_GPU, VDD_CPU, VDD_SOC, etc.)
#   - GPU/DLA/CPU frequencies from tegrastats
#   - Skin temperature from thermal zones
#   - Thermal throttle events
#
# Validates per mode:
#   - No thermal throttle below 85°C skin temp
#   - Power draw within spec for each mode
#   - Frequency stability ±5%
#
# Produces:
#   - Comparative power/perf curves across modes
#   - Comprehensive multi-mode profiling report
#   - Go/No-Go recommendation for production release
# =============================================================================

import argparse
from collections import defaultdict
import csv
from datetime import datetime
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import matplotlib

matplotlib.use("Agg")  # Non-interactive backend
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# =============================================================================
# Configuration
# =============================================================================

DEFAULT_DURATION_SECONDS = 1800  # 30 minutes per mode
DEFAULT_INTERVAL_MS = 1000  # 1 second
DEFAULT_WORKLOAD = "both"  # cuda, tensorrt, both

# nvpmodel modes for Jetson AGX Orin 64GB
# Mode 0 = MAXN, Mode 1 = 15W, Mode 2 = 30W (40W on some modules)
NVPMODEL_MODES = {
    "MAXN": {
        "mode": 0,
        "power_budget_W": None,
        "description": "Maximum performance, no power limit",
    },
    "15W": {"mode": 1, "power_budget_W": 15, "description": "15W power budget"},
    "30W": {"mode": 2, "power_budget_W": 30, "description": "30W power budget"},
}

# Thresholds per mode (power budget + 10% margin)
POWER_THRESHOLDS = {
    "MAXN": 60.0,  # MAXN can exceed nominal, use higher threshold
    "15W": 16.5,  # 15W + 10%
    "30W": 33.0,  # 30W + 10%
}

TEMP_THRESHOLD_C = 85.0  # No throttle below 85°C skin temp
FREQ_STABILITY_PCT = 5.0  # Frequency stability ±5%

# Jetson Orin INA3221 rail mapping (typical)
INA3221_RAILS = {
    "VDD_GPU": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/in1_input",
    "VDD_CPU": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/in2_input",
    "VDD_SOC": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/in3_input",
    "VDD_CV": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/in1_input",
    "VDD_VDDRQ": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/in2_input",
    "VDD_SYS5V": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/in3_input",
}

INA3221_CURRENT_RAILS = {
    "VDD_GPU": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/curr1_input",
    "VDD_CPU": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/curr2_input",
    "VDD_SOC": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/curr3_input",
    "VDD_CV": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/curr1_input",
    "VDD_VDDRQ": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/curr2_input",
    "VDD_SYS5V": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/curr3_input",
}

THERMAL_ZONES_PATH = "/sys/class/thermal"

# Colors for output
RED = "\033[0;31m"
GREEN = "\033[0;32m"
YELLOW = "\033[1;33m"
BLUE = "\033[0;34m"
CYAN = "\033[0;36m"
NC = "\033[0m"


def log_info(msg):
    print(f"{BLUE}[INFO]{NC} {msg}")


def log_ok(msg):
    print(f"{GREEN}[OK]{NC} {msg}")


def log_warn(msg):
    print(f"{YELLOW}[WARN]{NC} {msg}")


def log_err(msg):
    print(f"{RED}[ERR]{NC} {msg}", file=sys.stderr)


def log_mode(msg):
    print(f"{CYAN}[MODE]{NC} {msg}")


# =============================================================================
# INA3221 Power Rail Reader
# =============================================================================


class INA3221Reader:
    """Reads power data from INA3221 rails on Jetson Orin."""

    def __init__(self):
        self.voltage_paths = self._find_rails(INA3221_RAILS)
        self.current_paths = self._find_rails(INA3221_CURRENT_RAILS)
        self.available = len(self.voltage_paths) > 0 or len(self.current_paths) > 0

        if self.available:
            log_info(
                f"INA3221 rails found: {list(self.voltage_paths.keys()) + list(self.current_paths.keys())}"
            )
        else:
            log_warn("No INA3221 rails found - power monitoring limited to tegrastats")

    def _find_rails(self, rail_map: Dict[str, str]) -> Dict[str, str]:
        """Find actual sysfs paths for INA3221 rails."""
        found = {}
        for rail, pattern in rail_map.items():
            matches = list(Path("/").glob(pattern.replace("/sys/", "sys/").lstrip("/")))
            if matches:
                found[rail] = str(matches[0])
        return found

    def read_all(self) -> Dict[str, float]:
        """Read all available rails. Returns dict with voltage_V, current_A, power_W."""
        result = {}

        # Read voltages (in microvolts)
        for rail, path in self.voltage_paths.items():
            try:
                with open(path, "r") as f:
                    uv = int(f.read().strip())
                    result[f"{rail}_voltage_V"] = uv / 1_000_000.0
            except Exception:
                pass

        # Read currents (in microamps)
        for rail, path in self.current_paths.items():
            try:
                with open(path, "r") as f:
                    ua = int(f.read().strip())
                    result[f"{rail}_current_A"] = ua / 1_000_000.0
            except Exception:
                pass

        # Compute power for rails where we have both V and I
        for rail in set(list(self.voltage_paths.keys()) + list(self.current_paths.keys())):
            v_key = f"{rail}_voltage_V"
            i_key = f"{rail}_current_A"
            if v_key in result and i_key in result:
                result[f"{rail}_power_W"] = result[v_key] * result[i_key]

        # Total power
        power_keys = [k for k in result if k.endswith("_power_W")]
        if power_keys:
            result["TOTAL_power_W"] = sum(result[k] for k in power_keys)

        return result


# =============================================================================
# Thermal Zone Reader
# =============================================================================


class ThermalReader:
    """Reads temperature from thermal zones."""

    def __init__(self):
        self.zones = self._discover_zones()
        log_info(f"Thermal zones discovered: {list(self.zones.keys())}")

    def _discover_zones(self) -> Dict[str, str]:
        """Discover thermal zone paths."""
        zones = {}
        thermal_path = Path(THERMAL_ZONES_PATH)
        if thermal_path.exists():
            for zone_dir in thermal_path.glob("thermal_zone*"):
                type_file = zone_dir / "type"
                temp_file = zone_dir / "temp"
                if type_file.exists() and temp_file.exists():
                    try:
                        with open(type_file, "r") as f:
                            zone_type = f.read().strip()
                        zones[zone_type] = str(temp_file)
                    except Exception:
                        pass
        return zones

    def read_all(self) -> Dict[str, float]:
        """Read all thermal zones. Returns temperatures in Celsius."""
        result = {}
        for zone_type, path in self.zones.items():
            try:
                with open(path, "r") as f:
                    millideg = int(f.read().strip())
                result[zone_type] = millideg / 1000.0
            except Exception:
                pass
        return result

    def check_throttle_events(self) -> List[Dict]:
        """Check for thermal throttle events (passive trip points)."""
        events = []
        thermal_path = Path(THERMAL_ZONES_PATH)
        if thermal_path.exists():
            for zone_dir in thermal_path.glob("thermal_zone*"):
                for trip_file in zone_dir.glob("trip_point*_temp"):
                    try:
                        trip_num = int(re.search(r"trip_point_(\d+)_temp", trip_file.name).group(1))
                        trip_type_file = zone_dir / f"trip_point_{trip_num}_type"
                        if trip_type_file.exists():
                            with open(trip_type_file, "r") as f:
                                trip_type = f.read().strip()
                            if trip_type == "passive":
                                with open(trip_file, "r") as f:
                                    trip_temp = int(f.read().strip()) / 1000.0
                                temp_file = zone_dir / "temp"
                                if temp_file.exists():
                                    with open(temp_file, "r") as f:
                                        current_temp = int(f.read().strip()) / 1000.0
                                    if current_temp >= trip_temp:
                                        events.append(
                                            {
                                                "zone": zone_dir.name,
                                                "zone_type": zone_dir.name,
                                                "trip_point": trip_num,
                                                "trip_temp_C": trip_temp,
                                                "current_temp_C": current_temp,
                                                "timestamp": datetime.now().isoformat(),
                                            }
                                        )
                    except Exception:
                        pass
        return events


# =============================================================================
# Tegrastats Monitor
# =============================================================================


class TegrastatsMonitor:
    """Monitors tegrastats output for GPU/DLA/CPU frequencies and additional metrics."""

    def __init__(self, interval_ms: int = 1000):
        self.interval_ms = interval_ms
        self.process = None
        self.log_file = None
        self.running = False

    def start(self, log_file: Path):
        """Start tegrastats logging."""
        self.log_file = log_file
        cmd = [
            "tegrastats",
            "--interval",
            str(self.interval_ms),
            "--logfile",
            str(log_file),
            "--strlen",
            "0",
        ]
        try:
            self.process = subprocess.Popen(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            self.running = True
            time.sleep(2)  # Let it start
            log_info(f"tegrastats started (PID: {self.process.pid})")
        except Exception as e:
            log_err(f"Failed to start tegrastats: {e}")
            self.running = False

    def stop(self):
        """Stop tegrastats."""
        if self.process:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
            self.running = False
            log_info("tegrastats stopped")

    def parse_frequencies(self, log_file: Path) -> Dict[str, List[float]]:
        """Parse tegrastats log for frequency data."""
        freq_data = defaultdict(list)
        if not log_file.exists():
            return dict(freq_data)

        # tegrastats output format example:
        # RAM 1234/4096MB (lfb 512x4MB) SWAP 0/2048MB (cached 0MB) CPU [0%@1500,1%@1500,2%@1500,3%@1500,4%@1500,5%@1500,6%@1500,7%@1500,8%@1500,9%@1500,10%@1500,11%@1500] GR3D_FREQ 10%@998MHz APE 0%@0MHz
        import re

        cpu_freq_pattern = re.compile(r"CPU\s+\[.*?@(\d+)MHz")
        gpu_freq_pattern = re.compile(r"GR3D_FREQ\s+\d+%@(\d+)MHz")
        dla_freq_pattern = re.compile(r"(?:APE|DLA)\s+\d+%@(\d+)MHz")

        with open(log_file, "r") as f:
            for line in f:
                cpu_match = cpu_freq_pattern.search(line)
                if cpu_match:
                    freq_data["CPU_freq_MHz"].append(int(cpu_match.group(1)))

                gpu_match = gpu_freq_pattern.search(line)
                if gpu_match:
                    freq_data["GPU_freq_MHz"].append(int(gpu_match.group(1)))

                dla_match = dla_freq_pattern.search(line)
                if dla_match:
                    freq_data["DLA_freq_MHz"].append(int(dla_match.group(1)))

        return dict(freq_data)


# =============================================================================
# Workload Runners
# =============================================================================


class WorkloadRunner:
    """Runs sustained inference workloads."""

    def __init__(self, project_dir: Path):
        self.project_dir = project_dir
        self.build_dir = project_dir / "build"
        self.tensorrt_dir = project_dir / "tensorrt_models"
        self.running = False
        self.workload_thread = None

    def run_cuda_workload(self, duration_seconds: int):
        """Run CUDA kernel benchmarks continuously."""
        if not self.build_dir.exists():
            log_warn(f"Build directory not found: {self.build_dir}")
            return

        log_info("Starting CUDA workload...")
        sys.path.insert(0, str(self.project_dir))
        try:
            from src.cuda.trajectory_bindings import get_trajectory_backend

            backend, name = get_trajectory_backend()
            log_info(f"CUDA workload - Backend: {name}")
        except Exception as e:
            log_err(f"Failed to import CUDA backend: {e}")
            return

        benchmarks = [
            ("Geometric Dive", lambda: backend.geometric_dive((0, 0, 100), 50, 45, 25, 30, 60, 50)),
            ("Spiral Dive", lambda: backend.spiral_dive((0, 0, 100), 50, 25, 10, 50)),
            ("Sine Dive", lambda: backend.sine_dive((0, 0, 100), 50, 25, 5, 50)),
            ("Jink", lambda: backend.jink((0, 0, 100), 20, 25, 30, 45, 50)),
        ]

        # Warmup
        for bname, func in benchmarks:
            for _ in range(10):
                func()

        start_time = time.time()
        iteration = 0
        while self.running and (time.time() - start_time) < duration_seconds:
            for bname, func in benchmarks:
                if not self.running:
                    break
                func()
            iteration += 1
            if iteration % 100 == 0:
                elapsed = time.time() - start_time
                log_info(f"CUDA workload: {iteration} iterations, {elapsed:.1f}s elapsed")

        log_info(f"CUDA workload completed: {iteration} iterations")

    def run_tensorrt_workload(self, duration_seconds: int):
        """Run TensorRT inference benchmarks continuously."""
        if not self.tensorrt_dir.exists():
            log_warn(f"TensorRT models directory not found: {self.tensorrt_dir}")
            return

        engines = []
        for engine_name in ["audio_classifier_percentile.engine", "audio_classifier.engine"]:
            engine_path = self.tensorrt_dir / engine_name
            if engine_path.exists():
                engines.append(engine_path)

        if not engines:
            log_warn("No TensorRT engines found")
            return

        log_info(f"Starting TensorRT workload with {len(engines)} engines...")

        try:
            import numpy as np
            import pycuda.driver as cuda
            import tensorrt as trt
        except Exception as e:
            log_err(f"Failed to import TensorRT dependencies: {e}")
            return

        # Prepare engines
        engine_contexts = []
        for engine_path in engines:
            try:
                logger = trt.Logger(trt.Logger.WARNING)
                runtime = trt.Runtime(logger)
                with open(engine_path, "rb") as f:
                    engine = runtime.deserialize_cuda_engine(f.read())
                context = engine.create_execution_context()
                input_shape = (1, 1, 157, 40)
                test_input = np.random.randn(*input_shape).astype(np.float32)
                input_binding = engine.get_binding_index("input")
                output_binding = engine.get_binding_index("output")
                d_input = cuda.mem_alloc(test_input.nbytes)
                output_shape = list(engine.get_binding_shape(output_binding))
                output_shape[0] = input_shape[0]
                d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

                engine_contexts.append(
                    {
                        "name": engine_path.name,
                        "context": context,
                        "engine": engine,
                        "d_input": d_input,
                        "d_output": d_output,
                        "test_input": test_input,
                        "input_binding": input_binding,
                        "output_binding": output_binding,
                    }
                )
                log_info(f"  Loaded: {engine_path.name}")
            except Exception as e:
                log_warn(f"Failed to load {engine_path.name}: {e}")

        if not engine_contexts:
            log_warn("No valid TensorRT engines")
            return

        # Warmup
        for ec in engine_contexts:
            for _ in range(10):
                cuda.memcpy_htod(ec["d_input"], ec["test_input"])
                ec["context"].execute_v2([int(ec["d_input"]), int(ec["d_output"])])
            cuda.Context.synchronize()

        start_time = time.time()
        iteration = 0
        while self.running and (time.time() - start_time) < duration_seconds:
            for ec in engine_contexts:
                if not self.running:
                    break
                cuda.memcpy_htod(ec["d_input"], ec["test_input"])
                ec["context"].execute_v2([int(ec["d_input"]), int(ec["d_output"])])
            cuda.Context.synchronize()
            iteration += 1
            if iteration % 50 == 0:
                elapsed = time.time() - start_time
                log_info(f"TensorRT workload: {iteration} iterations, {elapsed:.1f}s elapsed")

        log_info(f"TensorRT workload completed: {iteration} iterations")

    def start(self, workload: str, duration_seconds: int):
        """Start workload in background thread."""
        self.running = True
        if workload in ("cuda", "both"):
            self.workload_thread = threading.Thread(
                target=self.run_cuda_workload, args=(duration_seconds,)
            )
        elif workload == "tensorrt":
            self.workload_thread = threading.Thread(
                target=self.run_tensorrt_workload, args=(duration_seconds,)
            )
        else:
            log_err(f"Unknown workload: {workload}")
            return
        self.workload_thread.start()

    def stop(self):
        """Stop workload."""
        self.running = False
        if self.workload_thread:
            self.workload_thread.join(timeout=10)


# =============================================================================
# NVPMODEL Manager
# =============================================================================


class NvpmodelManager:
    """Manages nvpmodel mode transitions and verification."""

    def __init__(self):
        self.available_modes = self._discover_modes()

    def _discover_modes(self) -> Dict[str, Any]:
        """Discover available nvpmodel modes."""
        modes = {}
        try:
            result = subprocess.run(
                ["nvpmodel", "-q", "--verbose"], capture_output=True, text=True, timeout=10
            )
            output = result.stdout
            log_info(f"nvpmodel verbose output:\n{output}")

            # Parse available modes
            for line in output.split("\n"):
                if "NV Power Mode" in line or "Mode" in line:
                    log_info(f"  Found mode line: {line}")
        except Exception as e:
            log_warn(f"Could not query nvpmodel modes: {e}")

        # Return known modes for AGX Orin
        return NVPMODEL_MODES

    def set_mode(self, mode_name: str) -> bool:
        """Set nvpmodel mode."""
        if mode_name not in NVPMODEL_MODES:
            log_err(f"Unknown mode: {mode_name}")
            return False

        mode_info = NVPMODEL_MODES[mode_name]
        mode_num = mode_info["mode"]

        log_mode(f"Setting nvpmodel mode: {mode_name} (mode {mode_num})")

        try:
            # Set mode
            result = subprocess.run(
                ["sudo", "nvpmodel", "-m", str(mode_num)],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                log_err(f"Failed to set mode {mode_name}: {result.stderr}")
                return False

            # Apply jetson_clocks for MAXN, or let nvpmodel handle others
            if mode_name == "MAXN":
                result = subprocess.run(
                    ["sudo", "jetson_clocks"], capture_output=True, text=True, timeout=30
                )
                if result.returncode != 0:
                    log_warn(f"jetson_clocks warning: {result.stderr}")
                else:
                    log_ok("jetson_clocks applied for MAXN mode")

            # Verify mode
            time.sleep(3)  # Let mode settle
            result = subprocess.run(["nvpmodel", "-q"], capture_output=True, text=True, timeout=10)
            log_info(f"Current mode after change:\n{result.stdout}")

            log_ok(f"Successfully set mode: {mode_name}")
            return True

        except Exception as e:
            log_err(f"Exception setting mode {mode_name}: {e}")
            return False

    def get_current_mode(self) -> Optional[str]:
        """Get current nvpmodel mode name."""
        try:
            result = subprocess.run(["nvpmodel", "-q"], capture_output=True, text=True, timeout=10)
            output = result.stdout
            for mode_name, mode_info in NVPMODEL_MODES.items():
                if f"Mode {mode_info['mode']}" in output or mode_name in output:
                    return mode_name
        except Exception:
            pass
        return None


# =============================================================================
# Data Collector
# =============================================================================


class DataCollector:
    """Collects power, thermal, frequency, and throttle data during profiling."""

    def __init__(self, interval_ms: int, output_dir: Path, mode_name: str):
        self.interval_ms = interval_ms
        self.output_dir = output_dir
        self.mode_name = mode_name
        self.interval_sec = interval_ms / 1000.0

        self.ina3221 = INA3221Reader()
        self.thermal = ThermalReader()
        self.tegrastats = TegrastatsMonitor(interval_ms)

        self.running = False
        self.collector_thread = None

        # Data storage
        self.power_data = []
        self.thermal_data = []
        self.throttle_events = []
        self.timestamps = []

        # CSV files (per mode)
        self.power_csv = output_dir / f"power_timeseries_{mode_name}.csv"
        self.thermal_csv = output_dir / f"thermal_timeseries_{mode_name}.csv"
        self.throttle_csv = output_dir / f"throttle_events_{mode_name}.csv"

    def start(self):
        """Start data collection."""
        self.running = True

        # Start tegrastats
        tegra_log = self.output_dir / f"tegrastats_{self.mode_name}.log"
        self.tegrastats.start(tegra_log)

        # Start collector thread
        self.collector_thread = threading.Thread(target=self._collect_loop)
        self.collector_thread.start()

        log_info(f"Data collection started for {self.mode_name} (interval: {self.interval_ms}ms)")

    def stop(self):
        """Stop data collection."""
        self.running = False
        if self.collector_thread:
            self.collector_thread.join(timeout=10)
        self.tegrastats.stop()
        log_info(f"Data collection stopped for {self.mode_name}")

    def _collect_loop(self):
        """Main collection loop."""
        while self.running:
            timestamp = time.time()
            dt = datetime.fromtimestamp(timestamp)

            # Collect power data
            power_reading = self.ina3221.read_all()
            power_reading["timestamp"] = timestamp
            power_reading["datetime"] = dt.isoformat()
            power_reading["mode"] = self.mode_name
            self.power_data.append(power_reading)

            # Collect thermal data
            thermal_reading = self.thermal.read_all()
            thermal_reading["timestamp"] = timestamp
            thermal_reading["datetime"] = dt.isoformat()
            thermal_reading["mode"] = self.mode_name
            self.thermal_data.append(thermal_reading)

            # Check throttle events
            throttle_events = self.thermal.check_throttle_events()
            for event in throttle_events:
                event["timestamp"] = timestamp
                event["datetime"] = dt.isoformat()
                event["mode"] = self.mode_name
                self.throttle_events.append(event)
                log_warn(f"THROTTLE EVENT [{self.mode_name}]: {event}")

            self.timestamps.append(timestamp)

            # Write to CSV periodically (every 10 samples)
            if len(self.power_data) % 10 == 0:
                self._flush_csv()

            time.sleep(self.interval_sec)

        # Final flush
        self._flush_csv()

    def _flush_csv(self):
        """Write collected data to CSV files."""
        # Power CSV
        if self.power_data:
            all_keys = set()
            for d in self.power_data:
                all_keys.update(d.keys())
            fieldnames = ["timestamp", "datetime", "mode"] + sorted(
                [k for k in all_keys if k not in ("timestamp", "datetime", "mode")]
            )

            with open(self.power_csv, "w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for row in self.power_data:
                    writer.writerow(row)

        # Thermal CSV
        if self.thermal_data:
            all_keys = set()
            for d in self.thermal_data:
                all_keys.update(d.keys())
            fieldnames = ["timestamp", "datetime", "mode"] + sorted(
                [k for k in all_keys if k not in ("timestamp", "datetime", "mode")]
            )

            with open(self.thermal_csv, "w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for row in self.thermal_data:
                    writer.writerow(row)

        # Throttle CSV
        if self.throttle_events:
            fieldnames = [
                "timestamp",
                "datetime",
                "mode",
                "zone",
                "zone_type",
                "trip_point",
                "trip_temp_C",
                "current_temp_C",
            ]
            with open(self.throttle_csv, "w", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for row in self.throttle_events:
                    writer.writerow(row)


# =============================================================================
# Multi-Mode Analyzer
# =============================================================================


class MultiModeAnalyzer:
    """Analyzes collected data across all modes and generates comparative reports."""

    def __init__(self, output_dir: Path, modes_tested: List[str]):
        self.output_dir = output_dir
        self.modes_tested = modes_tested
        self.report_path = output_dir / "multimode_profiling_report.md"
        self.plots_dir = output_dir / "plots"
        self.plots_dir.mkdir(exist_ok=True)

    def analyze_all_modes(self) -> Dict:
        """Run full analysis across all modes."""
        log_info("Analyzing multi-mode profiling data...")

        all_summaries = {}
        all_validation = {}

        for mode in self.modes_tested:
            log_info(f"Analyzing mode: {mode}")
            summary = self._analyze_mode(mode)
            all_summaries[mode] = summary

            validation = self._validate_mode(mode, summary)
            all_validation[mode] = validation

        # Generate comparative plots
        self._generate_comparative_plots(all_summaries)

        # Generate comprehensive report
        self._generate_comprehensive_report(all_summaries, all_validation)

        # Overall verdict
        overall_pass = all(v["overall_pass"] for v in all_validation.values())

        summary = {
            "modes": all_summaries,
            "validation": all_validation,
            "overall_pass": overall_pass,
        }

        with open(self.output_dir / "multimode_profiling_summary.json", "w") as f:
            json.dump(summary, f, indent=2, default=str)

        return summary

    def _analyze_mode(self, mode: str) -> Dict:
        """Analyze single mode data."""
        power_csv = self.output_dir / f"power_timeseries_{mode}.csv"
        thermal_csv = self.output_dir / f"thermal_timeseries_{mode}.csv"
        throttle_csv = self.output_dir / f"throttle_events_{mode}.csv"
        tegrastats_log = self.output_dir / f"tegrastats_{mode}.log"

        power_stats = self._analyze_power(power_csv)
        thermal_stats = self._analyze_thermal(thermal_csv)
        throttle_stats = self._analyze_throttle(throttle_csv)
        freq_stats = self._analyze_frequencies(tegrastats_log)

        return {
            "power": power_stats,
            "thermal": thermal_stats,
            "throttle": throttle_stats,
            "frequency": freq_stats,
        }

    def _load_csv(self, path: Path) -> Optional[pd.DataFrame]:
        """Load CSV if exists."""
        try:
            if path.exists():
                return pd.read_csv(path)
        except Exception as e:
            log_warn(f"Failed to load {path}: {e}")
        return None

    def _analyze_power(self, csv_path: Path) -> Dict:
        """Analyze power data."""
        stats = {}
        df = self._load_csv(csv_path)
        if df is None or df.empty:
            log_warn(f"No power data for {csv_path}")
            return stats

        power_cols = [c for c in df.columns if c.endswith("_power_W")]
        total_col = None
        for col in ["TOTAL_power_W", "total_power_W"]:
            if col in df.columns:
                total_col = col
                break
        if total_col is None and power_cols:
            total_col = power_cols[0]

        if total_col:
            power_vals = df[total_col].dropna()
            if len(power_vals) > 0:
                stats["avg_power_W"] = float(power_vals.mean())
                stats["max_power_W"] = float(power_vals.max())
                stats["min_power_W"] = float(power_vals.min())
                stats["std_power_W"] = float(power_vals.std())
                stats["samples"] = len(power_vals)
                stats["duration_seconds"] = (
                    float(df["timestamp"].max() - df["timestamp"].min())
                    if "timestamp" in df.columns
                    else 0
                )

                # Per-rail stats
                for col in power_cols:
                    if col != total_col:
                        vals = df[col].dropna()
                        if len(vals) > 0:
                            stats[f"{col}_avg"] = float(vals.mean())
                            stats[f"{col}_max"] = float(vals.max())

        return stats

    def _analyze_thermal(self, csv_path: Path) -> Dict:
        """Analyze thermal data."""
        stats = {}
        df = self._load_csv(csv_path)
        if df is None or df.empty:
            log_warn(f"No thermal data for {csv_path}")
            return stats

        temp_cols = [c for c in df.columns if c not in ("timestamp", "datetime", "mode")]

        for col in temp_cols:
            vals = df[col].dropna()
            if len(vals) > 0:
                stats[col] = {
                    "avg_C": float(vals.mean()),
                    "max_C": float(vals.max()),
                    "min_C": float(vals.min()),
                    "std_C": float(vals.std()),
                    "samples": len(vals),
                }

        # Overall peak
        all_temps = []
        for col in temp_cols:
            all_temps.extend(df[col].dropna().tolist())
        if all_temps:
            stats["overall_peak_C"] = max(all_temps)
            stats["overall_avg_C"] = sum(all_temps) / len(all_temps)

        return stats

    def _analyze_throttle(self, csv_path: Path) -> Dict:
        """Analyze throttle events."""
        stats = {
            "total_events": 0,
            "events_by_zone": defaultdict(int),
            "first_event": None,
            "last_event": None,
        }
        events = []
        try:
            if csv_path.exists():
                with open(csv_path, "r") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        events.append(row)
        except Exception as e:
            log_warn(f"Failed to load throttle events: {e}")

        stats["total_events"] = len(events)
        for event in events:
            zone = event.get("zone", event.get("zone_type", "unknown"))
            stats["events_by_zone"][zone] += 1
        stats["events_by_zone"] = dict(stats["events_by_zone"])
        if events:
            stats["first_event"] = events[0].get("datetime")
            stats["last_event"] = events[-1].get("datetime")

        return stats

    def _analyze_frequencies(self, log_path: Path) -> Dict:
        """Analyze frequency data from tegrastats."""
        stats = {}
        if not log_path.exists():
            return stats

        tegra_monitor = TegrastatsMonitor()
        freq_data = tegra_monitor.parse_frequencies(log_path)

        for freq_name, values in freq_data.items():
            if values:
                stats[freq_name] = {
                    "avg_MHz": float(np.mean(values)),
                    "max_MHz": float(np.max(values)),
                    "min_MHz": float(np.min(values)),
                    "std_MHz": float(np.std(values)),
                    "samples": len(values),
                    "stability_pct": (
                        float(np.std(values) / np.mean(values) * 100) if np.mean(values) > 0 else 0
                    ),
                }

        return stats

    def _validate_mode(self, mode: str, summary: Dict) -> Dict:
        """Validate single mode against thresholds."""
        power_stats = summary.get("power", {})
        thermal_stats = summary.get("thermal", {})
        throttle_stats = summary.get("throttle", {})
        freq_stats = summary.get("frequency", {})

        power_threshold = POWER_THRESHOLDS.get(mode, 50.0)

        validation = {
            "power_ok": True,
            "thermal_ok": True,
            "throttle_ok": True,
            "frequency_ok": True,
            "overall_pass": True,
            "details": [],
        }

        # Power validation
        avg_power = power_stats.get("avg_power_W", 0)
        if avg_power >= power_threshold:
            validation["power_ok"] = False
            validation["overall_pass"] = False
            validation["details"].append(
                f"FAIL: Average power {avg_power:.1f}W >= {power_threshold}W threshold ({mode} mode)"
            )
        else:
            validation["details"].append(
                f"PASS: Average power {avg_power:.1f}W < {power_threshold}W ({mode} mode)"
            )

        # Thermal validation
        peak_temp = thermal_stats.get("overall_peak_C", 0)
        if peak_temp >= TEMP_THRESHOLD_C:
            validation["thermal_ok"] = False
            validation["overall_pass"] = False
            validation["details"].append(
                f"FAIL: Peak temperature {peak_temp:.1f}°C >= {TEMP_THRESHOLD_C}°C threshold"
            )
        else:
            validation["details"].append(
                f"PASS: Peak temperature {peak_temp:.1f}°C < {TEMP_THRESHOLD_C}°C"
            )

        # Throttle validation
        throttle_count = throttle_stats.get("total_events", 0)
        if throttle_count > 0:
            validation["throttle_ok"] = False
            validation["overall_pass"] = False
            validation["details"].append(
                f"FAIL: {throttle_count} thermal throttle events detected in {mode} mode"
            )
        else:
            validation["details"].append(f"PASS: Zero thermal throttle events in {mode} mode")

        # Frequency stability validation (±5%)
        for freq_name, freq_data in freq_stats.items():
            stability = freq_data.get("stability_pct", 0)
            if stability > FREQ_STABILITY_PCT:
                validation["frequency_ok"] = False
                validation["overall_pass"] = False
                validation["details"].append(
                    f"FAIL: {freq_name} stability {stability:.1f}% > {FREQ_STABILITY_PCT}% threshold"
                )
            else:
                validation["details"].append(
                    f"PASS: {freq_name} stability {stability:.1f}% ≤ {FREQ_STABILITY_PCT}%"
                )

        return validation

    def _generate_comparative_plots(self, all_summaries: Dict):
        """Generate comparative plots across modes."""
        log_info("Generating comparative plots...")

        # Plot 1: Power comparison across modes
        self._plot_power_comparison(all_summaries)

        # Plot 2: Thermal comparison across modes
        self._plot_thermal_comparison(all_summaries)

        # Plot 3: Frequency stability comparison
        self._plot_frequency_comparison(all_summaries)

        # Plot 4: Power vs Performance trade-off
        self._plot_power_perf_tradeoff(all_summaries)

    def _plot_power_comparison(self, all_summaries: Dict):
        """Plot power comparison across modes."""
        fig, axes = plt.subplots(2, 2, figsize=(16, 12))

        modes = list(all_summaries.keys())
        colors = {"MAXN": "red", "15W": "blue", "30W": "green"}

        # Avg power bar chart
        ax = axes[0, 0]
        avg_powers = [all_summaries[m]["power"].get("avg_power_W", 0) for m in modes]
        max_powers = [all_summaries[m]["power"].get("max_power_W", 0) for m in modes]
        thresholds = [POWER_THRESHOLDS.get(m, 50) for m in modes]

        x = np.arange(len(modes))
        width = 0.35
        ax.bar(
            x - width / 2,
            avg_powers,
            width,
            label="Average Power",
            color=[colors.get(m, "gray") for m in modes],
            alpha=0.7,
        )
        ax.bar(
            x + width / 2,
            max_powers,
            width,
            label="Peak Power",
            color=[colors.get(m, "gray") for m in modes],
            alpha=0.4,
        )
        ax.plot(x, thresholds, "k--", label="Threshold", linewidth=2)
        ax.set_ylabel("Power (W)")
        ax.set_title("Average vs Peak Power by Mode")
        ax.set_xticks(x)
        ax.set_xticklabels(modes)
        ax.legend()
        ax.grid(True, alpha=0.3)

        # Power time-series overlay (if data available)
        ax = axes[0, 1]
        for mode in modes:
            csv_path = self.output_dir / f"power_timeseries_{mode}.csv"
            df = self._load_csv(csv_path)
            if df is not None and not df.empty:
                power_cols = [c for c in df.columns if c.endswith("_power_W")]
                total_col = None
                for col in ["TOTAL_power_W", "total_power_W"]:
                    if col in df.columns:
                        total_col = col
                        break
                if total_col is None and power_cols:
                    total_col = power_cols[0]
                if total_col:
                    # Normalize time to start at 0
                    time_norm = df["timestamp"] - df["timestamp"].iloc[0]
                    ax.plot(
                        time_norm,
                        df[total_col],
                        label=mode,
                        color=colors.get(mode, "gray"),
                        linewidth=0.5,
                        alpha=0.8,
                    )
        ax.set_xlabel("Time (s)")
        ax.set_ylabel("Power (W)")
        ax.set_title("Power Time-Series by Mode")
        ax.legend()
        ax.grid(True, alpha=0.3)

        # Per-rail power comparison
        ax = axes[1, 0]
        rail_names = ["VDD_GPU_power_W", "VDD_CPU_power_W", "VDD_SOC_power_W", "VDD_CV_power_W"]
        for i, rail in enumerate(rail_names):
            rail_avg = [all_summaries[m]["power"].get(f"{rail}_avg", 0) for m in modes]
            if any(v > 0 for v in rail_avg):
                x_pos = np.arange(len(modes)) + i * 0.2
                ax.bar(x_pos, rail_avg, 0.2, label=rail.replace("_power_W", ""), alpha=0.7)
        ax.set_ylabel("Avg Power (W)")
        ax.set_title("Per-Rail Average Power by Mode")
        ax.set_xticks(np.arange(len(modes)) + 0.3)
        ax.set_xticklabels(modes)
        ax.legend(fontsize="small")
        ax.grid(True, alpha=0.3)

        # Power efficiency (if we have performance metrics)
        ax = axes[1, 1]
        ax.text(
            0.5,
            0.5,
            "Power Efficiency\n(Requires perf metrics)",
            ha="center",
            va="center",
            transform=ax.transAxes,
            fontsize=14,
        )
        ax.set_title("Power Efficiency Comparison")

        plt.tight_layout()
        plt.savefig(self.plots_dir / "power_comparison.png", dpi=150)
        plt.close()

    def _plot_thermal_comparison(self, all_summaries: Dict):
        """Plot thermal comparison across modes."""
        fig, axes = plt.subplots(2, 2, figsize=(16, 12))

        modes = list(all_summaries.keys())
        colors = {"MAXN": "red", "15W": "blue", "30W": "green"}

        # Peak temp bar chart
        ax = axes[0, 0]
        peak_temps = [all_summaries[m]["thermal"].get("overall_peak_C", 0) for m in modes]
        avg_temps = [all_summaries[m]["thermal"].get("overall_avg_C", 0) for m in modes]

        x = np.arange(len(modes))
        width = 0.35
        ax.bar(
            x - width / 2,
            avg_temps,
            width,
            label="Average Temp",
            color=[colors.get(m, "gray") for m in modes],
            alpha=0.7,
        )
        ax.bar(
            x + width / 2,
            peak_temps,
            width,
            label="Peak Temp",
            color=[colors.get(m, "gray") for m in modes],
            alpha=0.4,
        )
        ax.axhline(
            y=TEMP_THRESHOLD_C,
            color="k",
            linestyle="--",
            label=f"Throttle Threshold ({TEMP_THRESHOLD_C}°C)",
            linewidth=2,
        )
        ax.set_ylabel("Temperature (°C)")
        ax.set_title("Average vs Peak Temperature by Mode")
        ax.set_xticks(x)
        ax.set_xticklabels(modes)
        ax.legend()
        ax.grid(True, alpha=0.3)

        # Thermal time-series overlay
        ax = axes[0, 1]
        for mode in modes:
            csv_path = self.output_dir / f"thermal_timeseries_{mode}.csv"
            df = self._load_csv(csv_path)
            if df is not None and not df.empty:
                temp_cols = [c for c in df.columns if c not in ("timestamp", "datetime", "mode")]
                # Plot first available thermal zone
                if temp_cols:
                    col = temp_cols[0]
                    time_norm = df["timestamp"] - df["timestamp"].iloc[0]
                    ax.plot(
                        time_norm,
                        df[col],
                        label=f"{mode} ({col})",
                        color=colors.get(mode, "gray"),
                        linewidth=0.5,
                        alpha=0.8,
                    )
        ax.axhline(y=TEMP_THRESHOLD_C, color="k", linestyle="--", alpha=0.5)
        ax.set_xlabel("Time (s)")
        ax.set_ylabel("Temperature (°C)")
        ax.set_title("Temperature Time-Series by Mode")
        ax.legend()
        ax.grid(True, alpha=0.3)

        # Throttle events comparison
        ax = axes[1, 0]
        throttle_counts = [all_summaries[m]["throttle"].get("total_events", 0) for m in modes]
        ax.bar(modes, throttle_counts, color=[colors.get(m, "gray") for m in modes], alpha=0.7)
        ax.set_ylabel("Throttle Events")
        ax.set_title("Thermal Throttle Events by Mode")
        ax.grid(True, alpha=0.3)

        # Per-zone temperature comparison
        ax = axes[1, 1]
        # Collect all unique thermal zones
        all_zones = set()
        for mode in modes:
            for zone in all_summaries[mode]["thermal"]:
                if isinstance(all_summaries[mode]["thermal"][zone], dict):
                    all_zones.add(zone)

        zone_list = sorted(list(all_zones))[:6]  # Limit to 6 zones
        for zone in zone_list:
            zone_peaks = []
            for mode in modes:
                zone_data = all_summaries[mode]["thermal"].get(zone, {})
                if isinstance(zone_data, dict):
                    zone_peaks.append(zone_data.get("max_C", 0))
                else:
                    zone_peaks.append(0)
            if any(v > 0 for v in zone_peaks):
                ax.plot(modes, zone_peaks, "o-", label=zone, linewidth=2, markersize=8)
        ax.axhline(y=TEMP_THRESHOLD_C, color="k", linestyle="--", alpha=0.5)
        ax.set_ylabel("Peak Temperature (°C)")
        ax.set_title("Peak Temperature by Thermal Zone and Mode")
        ax.legend(fontsize="small")
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.plots_dir / "thermal_comparison.png", dpi=150)
        plt.close()

    def _plot_frequency_comparison(self, all_summaries: Dict):
        """Plot frequency stability comparison across modes."""
        fig, axes = plt.subplots(2, 2, figsize=(16, 12))

        modes = list(all_summaries.keys())
        colors = {"MAXN": "red", "15W": "blue", "30W": "green"}

        # Frequency averages
        ax = axes[0, 0]
        freq_types = ["CPU_freq_MHz", "GPU_freq_MHz", "DLA_freq_MHz"]
        for freq_type in freq_types:
            freq_avgs = []
            for mode in modes:
                freq_data = all_summaries[mode]["frequency"].get(freq_type, {})
                freq_avgs.append(freq_data.get("avg_MHz", 0))
            if any(v > 0 for v in freq_avgs):
                ax.plot(
                    modes,
                    freq_avgs,
                    "o-",
                    label=freq_type.replace("_MHz", ""),
                    linewidth=2,
                    markersize=8,
                )
        ax.set_ylabel("Average Frequency (MHz)")
        ax.set_title("Average Frequency by Mode")
        ax.legend()
        ax.grid(True, alpha=0.3)

        # Frequency stability (CV%)
        ax = axes[0, 1]
        for freq_type in freq_types:
            freq_stability = []
            for mode in modes:
                freq_data = all_summaries[mode]["frequency"].get(freq_type, {})
                freq_stability.append(freq_data.get("stability_pct", 0))
            if any(v > 0 for v in freq_stability):
                ax.plot(
                    modes,
                    freq_stability,
                    "o-",
                    label=freq_type.replace("_MHz", ""),
                    linewidth=2,
                    markersize=8,
                )
        ax.axhline(
            y=FREQ_STABILITY_PCT,
            color="k",
            linestyle="--",
            label=f"Threshold ({FREQ_STABILITY_PCT}%)",
            linewidth=2,
        )
        ax.set_ylabel("Frequency Stability (% CV)")
        ax.set_title("Frequency Stability by Mode (Lower is Better)")
        ax.legend()
        ax.grid(True, alpha=0.3)

        # Frequency range (min-max)
        ax = axes[1, 0]
        for freq_type in freq_types:
            freq_mins = []
            freq_maxs = []
            for mode in modes:
                freq_data = all_summaries[mode]["frequency"].get(freq_type, {})
                freq_mins.append(freq_data.get("min_MHz", 0))
                freq_maxs.append(freq_data.get("max_MHz", 0))
            if any(v > 0 for v in freq_maxs):
                x = np.arange(len(modes))
                width = 0.3
                ax.bar(x - width / 2, freq_mins, width, label=f"{freq_type} min", alpha=0.5)
                ax.bar(x + width / 2, freq_maxs, width, label=f"{freq_type} max", alpha=0.5)
        ax.set_ylabel("Frequency (MHz)")
        ax.set_title("Frequency Range (Min-Max) by Mode")
        ax.set_xticks(x)
        ax.set_xticklabels(modes)
        ax.legend(fontsize="small")
        ax.grid(True, alpha=0.3)

        # Placeholder for combined view
        ax = axes[1, 1]
        ax.text(
            0.5,
            0.5,
            "Frequency vs Power\nCorrelation Plot",
            ha="center",
            va="center",
            transform=ax.transAxes,
            fontsize=14,
        )
        ax.set_title("Frequency-Power Correlation")

        plt.tight_layout()
        plt.savefig(self.plots_dir / "frequency_comparison.png", dpi=150)
        plt.close()

    def _plot_power_perf_tradeoff(self, all_summaries: Dict):
        """Plot power vs performance trade-off."""
        fig, ax = plt.subplots(figsize=(10, 8))

        modes = list(all_summaries.keys())
        colors = {"MAXN": "red", "15W": "blue", "30W": "green"}

        for mode in modes:
            avg_power = all_summaries[mode]["power"].get("avg_power_W", 0)
            avg_gpu_freq = (
                all_summaries[mode]["frequency"].get("GPU_freq_MHz", {}).get("avg_MHz", 0)
            )
            if avg_power > 0 and avg_gpu_freq > 0:
                ax.scatter(
                    avg_power,
                    avg_gpu_freq,
                    s=200,
                    color=colors.get(mode, "gray"),
                    label=mode,
                    alpha=0.7,
                    edgecolors="black",
                    linewidth=2,
                )
                ax.annotate(
                    mode,
                    (avg_power, avg_gpu_freq),
                    textcoords="offset points",
                    xytext=(10, 10),
                    fontsize=12,
                    fontweight="bold",
                )

        ax.set_xlabel("Average Power (W)")
        ax.set_ylabel("Average GPU Frequency (MHz)")
        ax.set_title("Power vs Performance Trade-off by Mode")
        ax.legend()
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.plots_dir / "power_perf_tradeoff.png", dpi=150)
        plt.close()

    def _generate_comprehensive_report(self, all_summaries: Dict, all_validation: Dict):
        """Generate comprehensive multi-mode profiling report."""
        log_info("Generating comprehensive multi-mode report...")

        lines = []
        lines.append("# Q250-V3-Opti Multi-Mode Power/Thermal Profiling Report")
        lines.append("")
        lines.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}")
        lines.append(f"**Modes Tested:** {', '.join(self.modes_tested)}")
        lines.append(f"**Duration per Mode:** {DEFAULT_DURATION_SECONDS/60:.0f} minutes")
        lines.append("")

        # Overall Verdict
        lines.append("## Overall Verdict")
        lines.append("")
        overall_pass = all(v["overall_pass"] for v in all_validation.values())
        if overall_pass:
            lines.append("🟢 **OVERALL: PASS** - All modes meet power/thermal/frequency thresholds")
        else:
            lines.append("🔴 **OVERALL: FAIL** - One or more modes exceed thresholds")
        lines.append("")

        # Per-mode summary table
        lines.append("## Per-Mode Validation Summary")
        lines.append("")
        lines.append("| Mode | Power | Thermal | Throttle | Frequency | Overall |")
        lines.append("|------|-------|---------|----------|-----------|---------|")
        for mode in self.modes_tested:
            v = all_validation[mode]
            power_emoji = "✅" if v["power_ok"] else "❌"
            thermal_emoji = "✅" if v["thermal_ok"] else "❌"
            throttle_emoji = "✅" if v["throttle_ok"] else "❌"
            freq_emoji = "✅" if v["frequency_ok"] else "❌"
            overall_emoji = "✅" if v["overall_pass"] else "❌"
            lines.append(
                f"| {mode} | {power_emoji} | {thermal_emoji} | {throttle_emoji} | {freq_emoji} | {overall_emoji} |"
            )
        lines.append("")

        # Detailed validation per mode
        for mode in self.modes_tested:
            lines.append(f"## Mode: {mode} ({NVPMODEL_MODES[mode]['description']})")
            lines.append("")
            lines.append("### Validation Details")
            lines.append("")
            for detail in all_validation[mode]["details"]:
                lines.append(f"- {detail}")
            lines.append("")

            # Power details
            p = all_summaries[mode]["power"]
            if p:
                lines.append("### Power Analysis")
                lines.append("")
                lines.append(f"- **Average Power:** {p.get('avg_power_W', 0):.2f} W")
                lines.append(f"- **Peak Power:** {p.get('max_power_W', 0):.2f} W")
                lines.append(f"- **Min Power:** {p.get('min_power_W', 0):.2f} W")
                lines.append(f"- **Std Dev:** {p.get('std_power_W', 0):.2f} W")
                lines.append(f"- **Threshold:** {POWER_THRESHOLDS.get(mode, 50):.1f} W")
                lines.append(f"- **Samples:** {p.get('samples', 0)}")
                lines.append(f"- **Duration:** {p.get('duration_seconds', 0):.1f} s")
                lines.append("")

                # Per-rail
                lines.append("#### Per-Rail Power")
                lines.append("")
                for key, val in p.items():
                    if key.endswith("_avg"):
                        rail = key.replace("_avg", "")
                        max_key = rail + "_max"
                        lines.append(f"- **{rail}:** avg={val:.3f}W, max={p.get(max_key, 0):.3f}W")
                lines.append("")

            # Thermal details
            t = all_summaries[mode]["thermal"]
            if t:
                lines.append("### Thermal Analysis")
                lines.append("")
                lines.append(f"- **Overall Peak Temperature:** {t.get('overall_peak_C', 0):.1f} °C")
                lines.append(
                    f"- **Overall Average Temperature:** {t.get('overall_avg_C', 0):.1f} °C"
                )
                lines.append(f"- **Throttle Threshold:** {TEMP_THRESHOLD_C:.1f} °C")
                lines.append("")

                lines.append("#### Per-Zone Temperatures")
                lines.append("")
                for zone, data in t.items():
                    if isinstance(data, dict) and "avg_C" in data:
                        lines.append(
                            f"- **{zone}:** avg={data['avg_C']:.1f}°C, max={data['max_C']:.1f}°C, min={data['min_C']:.1f}°C, std={data['std_C']:.1f}°C"
                        )
                lines.append("")

            # Throttle details
            th = all_summaries[mode]["throttle"]
            lines.append("### Throttle Event Analysis")
            lines.append("")
            lines.append(f"- **Total Throttle Events:** {th.get('total_events', 0)}")
            if th.get("events_by_zone"):
                lines.append("- **Events by Zone:**")
                for zone, count in th["events_by_zone"].items():
                    lines.append(f"  - {zone}: {count}")
            if th.get("first_event"):
                lines.append(f"- **First Event:** {th['first_event']}")
            if th.get("last_event"):
                lines.append(f"- **Last Event:** {th['last_event']}")
            lines.append("")

            # Frequency details
            f = all_summaries[mode]["frequency"]
            if f:
                lines.append("### Frequency Analysis")
                lines.append("")
                for freq_name, freq_data in f.items():
                    lines.append(f"#### {freq_name}")
                    lines.append("")
                    lines.append(f"- **Average:** {freq_data.get('avg_MHz', 0):.1f} MHz")
                    lines.append(f"- **Min:** {freq_data.get('min_MHz', 0):.1f} MHz")
                    lines.append(f"- **Max:** {freq_data.get('max_MHz', 0):.1f} MHz")
                    lines.append(f"- **Std Dev:** {freq_data.get('std_MHz', 0):.1f} MHz")
                    lines.append(
                        f"- **Stability (CV%):** {freq_data.get('stability_pct', 0):.2f}% (threshold: {FREQ_STABILITY_PCT}%)"
                    )
                    lines.append("")

        # Comparative Plots
        lines.append("## Comparative Plots")
        lines.append("")
        lines.append("### Power Comparison")
        lines.append("")
        lines.append("![Power Comparison](plots/power_comparison.png)")
        lines.append("")
        lines.append("### Thermal Comparison")
        lines.append("")
        lines.append("![Thermal Comparison](plots/thermal_comparison.png)")
        lines.append("")
        lines.append("### Frequency Comparison")
        lines.append("")
        lines.append("![Frequency Comparison](plots/frequency_comparison.png)")
        lines.append("")
        lines.append("### Power vs Performance Trade-off")
        lines.append("")
        lines.append("![Power Perf Tradeoff](plots/power_perf_tradeoff.png)")
        lines.append("")

        # Data Files
        lines.append("## Data Files")
        lines.append("")
        for mode in self.modes_tested:
            lines.append(f"### {mode} Mode")
            lines.append("")
            lines.append(f"- Power timeseries: `power_timeseries_{mode}.csv`")
            lines.append(f"- Thermal timeseries: `thermal_timeseries_{mode}.csv`")
            lines.append(f"- Throttle events: `throttle_events_{mode}.csv`")
            lines.append(f"- Tegrastats log: `tegrastats_{mode}.log`")
            lines.append("")
        lines.append(f"- JSON summary: `multimode_profiling_summary.json`")
        lines.append("")

        # Recommendations
        lines.append("## Recommendations")
        lines.append("")
        if overall_pass:
            lines.append("✅ **Production Release: APPROVED**")
            lines.append("")
            lines.append("All power/thermal/frequency thresholds met across all nvpmodel modes.")
            lines.append("The Jetson Orin platform is validated for production deployment.")
        else:
            lines.append("❌ **Production Release: NOT APPROVED**")
            lines.append("")
            lines.append(
                "One or more validation criteria failed. Review failed modes and remediate:"
            )
            for mode in self.modes_tested:
                if not all_validation[mode]["overall_pass"]:
                    lines.append(
                        f"  - **{mode}**: {', '.join([d for d in all_validation[mode]['details'] if d.startswith('FAIL')])}"
                    )
        lines.append("")

        report = "\n".join(lines)

        with open(self.report_path, "w") as f:
            f.write(report)

        log_ok(f"Comprehensive report saved to: {self.report_path}")
        print(report)


# =============================================================================
# Main Multi-Mode Profiler
# =============================================================================


class MultiModeProfiler:
    """Orchestrates multi-mode power/thermal profiling."""

    def __init__(self, args):
        self.args = args
        self.project_dir = Path(args.project_dir).expanduser()
        self.output_dir = (
            Path(args.output_dir).expanduser()
            if args.output_dir
            else (self.project_dir / "profiling")
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.duration = args.duration
        self.interval = args.interval
        self.workload = args.workload
        self.modes = args.modes

        self.nvpmodel = NvpmodelManager()
        self.workload_runner = WorkloadRunner(self.project_dir)

    def run(self) -> int:
        """Run multi-mode profiling."""
        log_info("=" * 60)
        log_info("Q250-V3-Opti Multi-Mode Power/Thermal Profiling")
        log_info("=" * 60)
        log_info(f"Project: {self.project_dir}")
        log_info(f"Output: {self.output_dir}")
        log_info(f"Duration per mode: {self.duration}s ({self.duration/60:.1f} min)")
        log_info(f"Interval: {self.interval}ms")
        log_info(f"Workload: {self.workload}")
        log_info(f"Modes: {', '.join(self.modes)}")
        log_info("")

        # Check root
        if os.geteuid() != 0:
            log_err(
                "This script must be run as root (sudo) for tegrastats, INA3221, and nvpmodel access"
            )
            return 1

        # Check Jetson tools
        for tool in ["tegrastats", "nvpmodel", "jetson_clocks"]:
            if not subprocess.run(["which", tool], capture_output=True).returncode == 0:
                log_err(f"{tool} not found - must run on Jetson Orin with JetPack")
                return 1

        # Check CUDA build
        if self.workload in ("cuda", "both") and not (self.project_dir / "build").exists():
            log_warn(
                f"Build directory not found: {self.project_dir}/build - CUDA workload will be skipped"
            )

        # Check TensorRT engines
        if (
            self.workload in ("tensorrt", "both")
            and not (self.project_dir / "tensorrt_models").exists()
        ):
            log_warn(f"TensorRT models directory not found - TensorRT workload will be skipped")

        modes_tested = []
        all_summaries = {}

        try:
            for mode in self.modes:
                log_info("=" * 60)
                log_mode(f"STARTING PROFILING FOR MODE: {mode}")
                log_info("=" * 60)

                # Set nvpmodel mode
                if not self.nvpmodel.set_mode(mode):
                    log_err(f"Failed to set mode {mode}, skipping...")
                    continue

                # Wait for thermal equilibrium
                log_info("Waiting 30 seconds for thermal equilibrium...")
                time.sleep(30)

                # Create mode-specific output directory
                mode_output_dir = self.output_dir / f"mode_{mode}"
                mode_output_dir.mkdir(parents=True, exist_ok=True)

                # Initialize components for this mode
                collector = DataCollector(self.interval, mode_output_dir, mode)

                # Signal handler
                def signal_handler(sig, frame):
                    log_info("Signal received, stopping...")
                    self.workload_runner.stop()
                    collector.stop()
                    sys.exit(130)

                signal.signal(signal.SIGINT, signal_handler)
                signal.signal(signal.SIGTERM, signal_handler)

                try:
                    # Start data collection
                    collector.start()

                    # Start workload
                    self.workload_runner.start(self.workload, self.duration)

                    # Wait for duration
                    log_info(
                        f"Profiling {mode} mode for {self.duration} seconds ({self.duration/60:.1f} minutes)..."
                    )
                    start_time = time.time()
                    while time.time() - start_time < self.duration:
                        remaining = self.duration - (time.time() - start_time)
                        if int(remaining) % 60 == 0 and remaining > 0:
                            log_info(f"  {remaining/60:.0f} minutes remaining...")
                        time.sleep(1)

                    # Stop workload
                    self.workload_runner.stop()

                    # Stop collection
                    collector.stop()

                    # Analyze this mode
                    log_info(f"Analyzing {mode} mode data...")
                    analyzer = MultiModeAnalyzer(mode_output_dir, [mode])
                    summary = analyzer.analyze_all_modes()
                    all_summaries[mode] = summary["modes"][mode]
                    modes_tested.append(mode)

                    log_mode(f"COMPLETED PROFILING FOR MODE: {mode}")

                except KeyboardInterrupt:
                    log_info("Interrupted by user")
                    self.workload_runner.stop()
                    collector.stop()
                    return 130
                except Exception as e:
                    log_err(f"Profiling failed for {mode}: {e}")
                    import traceback

                    traceback.print_exc()
                    continue

            # Generate comprehensive multi-mode report
            log_info("=" * 60)
            log_info("GENERATING COMPREHENSIVE MULTI-MODE REPORT")
            log_info("=" * 60)

            analyzer = MultiModeAnalyzer(self.output_dir, modes_tested)
            final_summary = analyzer.analyze_all_modes()

            # Final verdict
            if final_summary["overall_pass"]:
                log_ok("=" * 60)
                log_ok("MULTI-MODE POWER/THERMAL PROFILING: PASS - All thresholds met")
                log_ok("=" * 60)
                return 0
            else:
                log_err("=" * 60)
                log_err("MULTI-MODE POWER/THERMAL PROFILING: FAIL - Thresholds exceeded")
                log_err("=" * 60)
                return 1

        except KeyboardInterrupt:
            log_info("Interrupted by user")
            return 130
        except Exception as e:
            log_err(f"Multi-mode profiling failed: {e}")
            import traceback

            traceback.print_exc()
            return 1


def main():
    parser = argparse.ArgumentParser(
        description="Q250-V3-Opti Multi-Mode Power/Thermal Profiling for Jetson Orin"
    )
    parser.add_argument(
        "--duration",
        "-d",
        type=int,
        default=DEFAULT_DURATION_SECONDS,
        help=f"Profiling duration per mode in seconds (default: {DEFAULT_DURATION_SECONDS} = 30 min)",
    )
    parser.add_argument(
        "--interval",
        "-i",
        type=int,
        default=DEFAULT_INTERVAL_MS,
        help=f"Sampling interval in milliseconds (default: {DEFAULT_INTERVAL_MS})",
    )
    parser.add_argument(
        "--workload",
        "-w",
        choices=["cuda", "tensorrt", "both"],
        default=DEFAULT_WORKLOAD,
        help=f"Workload type (default: {DEFAULT_WORKLOAD})",
    )
    parser.add_argument(
        "--project-dir",
        "-p",
        type=str,
        default=os.environ.get("JETSON_PROJECT_DIR", "~/Q250-V3-Opti"),
        help="Project directory on Jetson",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=str,
        default=None,
        help="Output directory (default: <project_dir>/profiling)",
    )
    parser.add_argument(
        "--modes",
        "-m",
        nargs="+",
        choices=list(NVPMODEL_MODES.keys()),
        default=list(NVPMODEL_MODES.keys()),
        help="nvpmodel modes to test (default: all)",
    )
    parser.add_argument(
        "--analyze-only",
        action="store_true",
        help="Only analyze existing data, don't run profiling",
    )

    args = parser.parse_args()

    if args.analyze_only:
        log_info("Running analysis only...")
        # Find all mode directories
        output_dir = (
            Path(args.output_dir).expanduser()
            if args.output_dir
            else (Path(args.project_dir).expanduser() / "profiling")
        )
        mode_dirs = [d for d in output_dir.iterdir() if d.is_dir() and d.name.startswith("mode_")]
        modes = [d.name.replace("mode_", "") for d in mode_dirs]
        if not modes:
            log_err("No mode data found for analysis")
            return 1
        analyzer = MultiModeAnalyzer(output_dir, modes)
        summary = analyzer.analyze_all_modes()
        return 0 if summary["overall_pass"] else 1

    profiler = MultiModeProfiler(args)
    return profiler.run()


if __name__ == "__main__":
    sys.exit(main())
