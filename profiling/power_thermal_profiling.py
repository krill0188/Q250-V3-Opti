#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti: Enhanced Power/Thermal Profiling for Jetson Orin
# =============================================================================
# Runs sustained inference workloads (30+ min) while capturing:
#   - INA3221 power rail readings (VDD_GPU, VDD_CPU, VDD_SOC, etc.)
#   - GPU/DLA/CPU temperatures from thermal zones
#   - Thermal throttle events
# Validates:
#   - Average power < 50W
#   - Peak temperature < 85°C
#   - Zero thermal throttling under nominal load
# Produces:
#   - Time-series plots (power, temperature, throttle events)
#   - Comprehensive profiling report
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
from typing import Dict, List, Optional, Tuple

import matplotlib

matplotlib.use("Agg")  # Non-interactive backend
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# =============================================================================
# Configuration
# =============================================================================

DEFAULT_DURATION_SECONDS = 1800  # 30 minutes
DEFAULT_INTERVAL_MS = 1000  # 1 second
DEFAULT_WORKLOAD = "both"  # cuda, tensorrt, both
POWER_THRESHOLD_W = 50.0
TEMP_THRESHOLD_C = 85.0

# Jetson Orin INA3221 rail mapping (typical)
INA3221_RAILS = {
    "VDD_GPU": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/in1_input",
    "VDD_CPU": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/in2_input",
    "VDD_SOC": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/in3_input",
    "VDD_CV": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/in1_input",
    "VDD_VDDRQ": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/in2_input",
    "VDD_SYS5V": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/in3_input",
}

# Current rails (in microamps)
INA3221_CURRENT_RAILS = {
    "VDD_GPU": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/curr1_input",
    "VDD_CPU": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/curr2_input",
    "VDD_SOC": "/sys/bus/i2c/drivers/ina3221/7-0040/hwmon/hwmon*/curr3_input",
    "VDD_CV": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/curr1_input",
    "VDD_VDDRQ": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/curr2_input",
    "VDD_SYS5V": "/sys/bus/i2c/drivers/ina3221/7-0041/hwmon/hwmon*/curr3_input",
}

THERMAL_ZONES_PATH = "/sys/class/thermal"
THROTTLE_STATUS_PATH = "/sys/class/thermal/thermal_zone*/trip_point_*_temp"

# Colors for output
RED = "\033[0;31m"
GREEN = "\033[0;32m"
YELLOW = "\033[1;33m"
BLUE = "\033[0;34m"
NC = "\033[0m"


def log_info(msg):
    print(f"{BLUE}[INFO]{NC} {msg}")


def log_ok(msg):
    print(f"{GREEN}[OK]{NC} {msg}")


def log_warn(msg):
    print(f"{YELLOW}[WARN]{NC} {msg}")


def log_err(msg):
    print(f"{RED}[ERR]{NC} {msg}", file=sys.stderr)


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
        """Check for thermal throttle events."""
        events = []
        thermal_path = Path(THERMAL_ZONES_PATH)
        if thermal_path.exists():
            for zone_dir in thermal_path.glob("thermal_zone*"):
                # Check passive trip points (throttling)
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
                                # Check current temp
                                temp_file = zone_dir / "temp"
                                if temp_file.exists():
                                    with open(temp_file, "r") as f:
                                        current_temp = int(f.read().strip()) / 1000.0
                                    if current_temp >= trip_temp:
                                        events.append(
                                            {
                                                "zone": zone_dir.name,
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
    """Monitors tegrastats output for additional metrics."""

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
# Data Collector
# =============================================================================


class DataCollector:
    """Collects power, thermal, and throttle data during profiling."""

    def __init__(self, interval_ms: int, output_dir: Path):
        self.interval_ms = interval_ms
        self.output_dir = output_dir
        self.interval_sec = interval_ms / 1000.0

        self.ina3221 = INA3221Reader()
        self.thermal = ThermalReader()
        self.tegrastats = TegrastatsMonitor(interval_ms)

        self.running = False
        self.collector_thread = None

        # Data storage
        self.power_data = []  # List of (timestamp, power_dict)
        self.thermal_data = []  # List of (timestamp, thermal_dict)
        self.throttle_events = []  # List of throttle event dicts
        self.timestamps = []

        # CSV files
        self.power_csv = output_dir / "power_timeseries.csv"
        self.thermal_csv = output_dir / "thermal_timeseries.csv"
        self.throttle_csv = output_dir / "throttle_events.csv"

        # Initialize CSV headers
        self._init_csv()

    def _init_csv(self):
        """Initialize CSV files with headers."""
        # Power CSV header will be written dynamically based on available rails
        pass

    def start(self):
        """Start data collection."""
        self.running = True

        # Start tegrastats
        tegra_log = self.output_dir / "tegrastats.log"
        self.tegrastats.start(tegra_log)

        # Start collector thread
        self.collector_thread = threading.Thread(target=self._collect_loop)
        self.collector_thread.start()

        log_info(f"Data collection started (interval: {self.interval_ms}ms)")

    def stop(self):
        """Stop data collection."""
        self.running = False
        if self.collector_thread:
            self.collector_thread.join(timeout=10)
        self.tegrastats.stop()
        log_info("Data collection stopped")

    def _collect_loop(self):
        """Main collection loop."""
        while self.running:
            timestamp = time.time()
            dt = datetime.fromtimestamp(timestamp)

            # Collect power data
            power_reading = self.ina3221.read_all()
            power_reading["timestamp"] = timestamp
            power_reading["datetime"] = dt.isoformat()
            self.power_data.append(power_reading)

            # Collect thermal data
            thermal_reading = self.thermal.read_all()
            thermal_reading["timestamp"] = timestamp
            thermal_reading["datetime"] = dt.isoformat()
            self.thermal_data.append(thermal_reading)

            # Check throttle events
            throttle_events = self.thermal.check_throttle_events()
            for event in throttle_events:
                event["timestamp"] = timestamp
                event["datetime"] = dt.isoformat()
                self.throttle_events.append(event)
                log_warn(f"THROTTLE EVENT: {event}")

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
            # Get all possible keys
            all_keys = set()
            for d in self.power_data:
                all_keys.update(d.keys())
            fieldnames = ["timestamp", "datetime"] + sorted(
                [k for k in all_keys if k not in ("timestamp", "datetime")]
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
            fieldnames = ["timestamp", "datetime"] + sorted(
                [k for k in all_keys if k not in ("timestamp", "datetime")]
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
                "zone",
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
# Analysis and Reporting
# =============================================================================


class ProfilerAnalyzer:
    """Analyzes collected data and generates reports."""

    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.power_csv = output_dir / "power_timeseries.csv"
        self.thermal_csv = output_dir / "thermal_timeseries.csv"
        self.throttle_csv = output_dir / "throttle_events.csv"
        self.tegrastats_log = output_dir / "tegrastats.log"

        self.report_path = output_dir / "profiling_report.md"
        self.plots_dir = output_dir / "plots"
        self.plots_dir.mkdir(exist_ok=True)

    def analyze(self) -> Dict:
        """Run full analysis and return summary."""
        log_info("Analyzing collected data...")

        # Load data
        power_df = self._load_power_data()
        thermal_df = self._load_thermal_data()
        throttle_events = self._load_throttle_events()

        # Compute statistics
        power_stats = self._analyze_power(power_df)
        thermal_stats = self._analyze_thermal(thermal_df)
        throttle_stats = self._analyze_throttle(throttle_events)

        # Validate against thresholds
        validation = self._validate(power_stats, thermal_stats, throttle_stats)

        # Generate plots
        self._generate_plots(power_df, thermal_df, throttle_events)

        # Generate report
        self._generate_report(power_stats, thermal_stats, throttle_stats, validation)

        summary = {
            "power": power_stats,
            "thermal": thermal_stats,
            "throttle": throttle_stats,
            "validation": validation,
        }

        # Save JSON summary
        with open(self.output_dir / "profiling_summary.json", "w") as f:
            json.dump(summary, f, indent=2, default=str)

        return summary

    def _load_power_data(self) -> Optional[pd.DataFrame]:
        """Load power timeseries data."""
        try:
            import pandas as pd

            if self.power_csv.exists():
                return pd.read_csv(self.power_csv)
        except Exception as e:
            log_warn(f"Failed to load power data: {e}")
        return None

    def _load_thermal_data(self) -> Optional[pd.DataFrame]:
        """Load thermal timeseries data."""
        try:
            import pandas as pd

            if self.thermal_csv.exists():
                return pd.read_csv(self.thermal_csv)
        except Exception as e:
            log_warn(f"Failed to load thermal data: {e}")
        return None

    def _load_throttle_events(self) -> List[Dict]:
        """Load throttle events."""
        events = []
        try:
            if self.throttle_csv.exists():
                with open(self.throttle_csv, "r") as f:
                    reader = csv.DictReader(f)
                    for row in reader:
                        events.append(row)
        except Exception as e:
            log_warn(f"Failed to load throttle events: {e}")
        return events

    def _analyze_power(self, df) -> Dict:
        """Analyze power data."""
        stats = {}
        if df is None or df.empty:
            log_warn("No power data available")
            return stats

        # Find total power column
        power_cols = [c for c in df.columns if c.endswith("_power_W")]
        total_power_col = None
        for col in ["TOTAL_power_W", "total_power_W"]:
            if col in df.columns:
                total_power_col = col
                break
        if total_power_col is None and power_cols:
            total_power_col = power_cols[0]

        if total_power_col:
            power_vals = df[total_power_col].dropna()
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
                    if col != total_power_col:
                        vals = df[col].dropna()
                        if len(vals) > 0:
                            stats[f"{col}_avg"] = float(vals.mean())
                            stats[f"{col}_max"] = float(vals.max())

        return stats

    def _analyze_thermal(self, df) -> Dict:
        """Analyze thermal data."""
        stats = {}
        if df is None or df.empty:
            log_warn("No thermal data available")
            return stats

        # Temperature columns (exclude timestamp, datetime)
        temp_cols = [c for c in df.columns if c not in ("timestamp", "datetime")]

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

    def _analyze_throttle(self, events: List[Dict]) -> Dict:
        """Analyze throttle events."""
        stats = {
            "total_events": len(events),
            "events_by_zone": defaultdict(int),
            "first_event": events[0]["datetime"] if events else None,
            "last_event": events[-1]["datetime"] if events else None,
        }
        for event in events:
            zone = event.get("zone", "unknown")
            stats["events_by_zone"][zone] += 1
        stats["events_by_zone"] = dict(stats["events_by_zone"])
        return stats

    def _validate(self, power_stats: Dict, thermal_stats: Dict, throttle_stats: Dict) -> Dict:
        """Validate against thresholds."""
        validation = {
            "power_ok": True,
            "thermal_ok": True,
            "throttle_ok": True,
            "overall_pass": True,
            "details": [],
        }

        # Power validation
        avg_power = power_stats.get("avg_power_W", 0)
        if avg_power >= POWER_THRESHOLD_W:
            validation["power_ok"] = False
            validation["overall_pass"] = False
            validation["details"].append(
                f"FAIL: Average power {avg_power:.1f}W >= {POWER_THRESHOLD_W}W threshold"
            )
        else:
            validation["details"].append(
                f"PASS: Average power {avg_power:.1f}W < {POWER_THRESHOLD_W}W"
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
            validation["details"].append(f"FAIL: {throttle_count} thermal throttle events detected")
        else:
            validation["details"].append("PASS: Zero thermal throttle events")

        return validation

    def _generate_plots(self, power_df, thermal_df, throttle_events):
        """Generate time-series plots."""
        log_info("Generating time-series plots...")

        # Plot 1: Power over time
        if power_df is not None and not power_df.empty:
            self._plot_power(power_df)

        # Plot 2: Temperature over time
        if thermal_df is not None and not thermal_df.empty:
            self._plot_thermal(thermal_df, throttle_events)

        # Plot 3: Combined power/thermal
        if (
            power_df is not None
            and not power_df.empty
            and thermal_df is not None
            and not thermal_df.empty
        ):
            self._plot_combined(power_df, thermal_df, throttle_events)

    def _plot_power(self, df):
        """Plot power timeseries."""
        fig, axes = plt.subplots(2, 1, figsize=(12, 10), sharex=True)

        # Total power
        power_cols = [c for c in df.columns if c.endswith("_power_W")]
        total_col = None
        for col in ["TOTAL_power_W", "total_power_W"]:
            if col in df.columns:
                total_col = col
                break
        if total_col is None and power_cols:
            total_col = power_cols[0]

        if total_col:
            ax = axes[0]
            ax.plot(df["timestamp"], df[total_col], "b-", linewidth=0.5, label=total_col)
            ax.axhline(
                y=POWER_THRESHOLD_W,
                color="r",
                linestyle="--",
                label=f"Threshold ({POWER_THRESHOLD_W}W)",
            )
            ax.set_ylabel("Power (W)")
            ax.set_title("Total Power Consumption Over Time")
            ax.legend()
            ax.grid(True, alpha=0.3)

        # Per-rail power
        ax = axes[1]
        rail_cols = [c for c in power_cols if c != total_col]
        for col in rail_cols[:6]:  # Limit to 6 rails for readability
            vals = df[col].dropna()
            if len(vals) > 0:
                ax.plot(
                    df.loc[vals.index, "timestamp"],
                    vals,
                    linewidth=0.5,
                    label=col.replace("_power_W", ""),
                )
        ax.set_ylabel("Power (W)")
        ax.set_xlabel("Timestamp")
        ax.set_title("Per-Rail Power Consumption")
        ax.legend(loc="upper right", fontsize="small")
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.plots_dir / "power_timeseries.png", dpi=150)
        plt.close()

    def _plot_thermal(self, df, throttle_events):
        """Plot temperature timeseries."""
        temp_cols = [c for c in df.columns if c not in ("timestamp", "datetime")]

        fig, axes = plt.subplots(2, 1, figsize=(12, 10), sharex=True)

        # All temperatures
        ax = axes[0]
        for col in temp_cols:
            vals = df[col].dropna()
            if len(vals) > 0:
                ax.plot(df.loc[vals.index, "timestamp"], vals, linewidth=0.5, label=col)
        ax.axhline(
            y=TEMP_THRESHOLD_C, color="r", linestyle="--", label=f"Threshold ({TEMP_THRESHOLD_C}°C)"
        )

        # Mark throttle events
        for event in throttle_events:
            try:
                ts = float(event["timestamp"])
                ax.axvline(x=ts, color="r", linestyle=":", alpha=0.5)
            except Exception:
                pass

        ax.set_ylabel("Temperature (°C)")
        ax.set_title("Thermal Zone Temperatures Over Time")
        ax.legend(loc="upper right", fontsize="small", ncol=2)
        ax.grid(True, alpha=0.3)

        # Temperature delta from baseline (first reading)
        ax = axes[1]
        for col in temp_cols:
            vals = df[col].dropna()
            if len(vals) > 1:
                baseline = vals.iloc[0]
                delta = vals - baseline
                ax.plot(df.loc[vals.index, "timestamp"], delta, linewidth=0.5, label=f"{col} (Δ)")
        ax.set_ylabel("Temperature Delta (°C)")
        ax.set_xlabel("Timestamp")
        ax.set_title("Temperature Rise from Baseline")
        ax.legend(loc="upper right", fontsize="small", ncol=2)
        ax.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.plots_dir / "thermal_timeseries.png", dpi=150)
        plt.close()

    def _plot_combined(self, power_df, thermal_df, throttle_events):
        """Plot combined power/thermal view."""
        fig, ax1 = plt.subplots(figsize=(14, 7))

        # Power on left axis
        power_cols = [c for c in power_df.columns if c.endswith("_power_W")]
        total_col = None
        for col in ["TOTAL_power_W", "total_power_W"]:
            if col in power_df.columns:
                total_col = col
                break
        if total_col is None and power_cols:
            total_col = power_cols[0]

        if total_col:
            ax1.plot(
                power_df["timestamp"],
                power_df[total_col],
                "b-",
                linewidth=0.5,
                label="Total Power (W)",
            )
            ax1.axhline(y=POWER_THRESHOLD_W, color="b", linestyle="--", alpha=0.5)
            ax1.set_ylabel("Power (W)", color="b")
            ax1.tick_params(axis="y", labelcolor="b")

        # Temperature on right axis
        ax2 = ax1.twinx()
        temp_cols = [c for c in thermal_df.columns if c not in ("timestamp", "datetime")]
        for col in temp_cols[:3]:  # Top 3 thermal zones
            vals = thermal_df[col].dropna()
            if len(vals) > 0:
                ax2.plot(
                    thermal_df.loc[vals.index, "timestamp"],
                    vals,
                    linewidth=0.5,
                    label=f"{col} (°C)",
                )
        ax2.axhline(y=TEMP_THRESHOLD_C, color="r", linestyle="--", alpha=0.5)
        ax2.set_ylabel("Temperature (°C)", color="r")
        ax2.tick_params(axis="y", labelcolor="r")

        # Throttle events
        for event in throttle_events:
            try:
                ts = float(event["timestamp"])
                ax1.axvline(x=ts, color="r", linestyle=":", alpha=0.7, linewidth=1)
            except Exception:
                pass

        # Combined legend
        lines1, labels1 = ax1.get_legend_handles_labels()
        lines2, labels2 = ax2.get_legend_handles_labels()
        ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper left")

        ax1.set_xlabel("Timestamp")
        ax1.set_title("Power & Thermal Correlation")
        ax1.grid(True, alpha=0.3)

        plt.tight_layout()
        plt.savefig(self.plots_dir / "power_thermal_combined.png", dpi=150)
        plt.close()

    def _generate_report(self, power_stats, thermal_stats, throttle_stats, validation):
        """Generate markdown report."""
        log_info("Generating profiling report...")

        lines = []
        lines.append("# Q250-V3-Opti Power/Thermal Profiling Report")
        lines.append("")
        lines.append(f"**Generated:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S UTC')}")
        lines.append(
            f"**Profiling Duration:** {power_stats.get('duration_seconds', 0):.0f} seconds ({power_stats.get('duration_seconds', 0)/60:.1f} minutes)"
        )
        lines.append("")

        # Validation Summary
        lines.append("## Validation Summary")
        lines.append("")
        if validation["overall_pass"]:
            lines.append("🟢 **OVERALL: PASS** - All thresholds met")
        else:
            lines.append("🔴 **OVERALL: FAIL** - One or more thresholds exceeded")
        lines.append("")
        for detail in validation["details"]:
            lines.append(f"- {detail}")
        lines.append("")

        # Power Analysis
        lines.append("## Power Analysis")
        lines.append("")
        if power_stats:
            lines.append(f"- **Average Power:** {power_stats.get('avg_power_W', 0):.2f} W")
            lines.append(f"- **Peak Power:** {power_stats.get('max_power_W', 0):.2f} W")
            lines.append(f"- **Min Power:** {power_stats.get('min_power_W', 0):.2f} W")
            lines.append(f"- **Std Dev:** {power_stats.get('std_power_W', 0):.2f} W")
            lines.append(f"- **Samples:** {power_stats.get('samples', 0)}")
            lines.append(f"- **Duration:** {power_stats.get('duration_seconds', 0):.1f} s")
            lines.append("")

            # Per-rail
            lines.append("### Per-Rail Power")
            lines.append("")
            for key, val in power_stats.items():
                if key.endswith("_avg"):
                    rail = key.replace("_avg", "")
                    max_key = rail + "_max"
                    lines.append(
                        f"- **{rail}:** avg={val:.3f}W, max={power_stats.get(max_key, 0):.3f}W"
                    )
            lines.append("")
        else:
            lines.append("*No power data available*")
            lines.append("")

        # Thermal Analysis
        lines.append("## Thermal Analysis")
        lines.append("")
        if thermal_stats:
            lines.append(
                f"- **Overall Peak Temperature:** {thermal_stats.get('overall_peak_C', 0):.1f} °C"
            )
            lines.append(
                f"- **Overall Average Temperature:** {thermal_stats.get('overall_avg_C', 0):.1f} °C"
            )
            lines.append("")

            lines.append("### Per-Zone Temperatures")
            lines.append("")
            for zone, data in thermal_stats.items():
                if isinstance(data, dict) and "avg_C" in data:
                    lines.append(
                        f"- **{zone}:** avg={data['avg_C']:.1f}°C, max={data['max_C']:.1f}°C, min={data['min_C']:.1f}°C, std={data['std_C']:.1f}°C"
                    )
            lines.append("")
        else:
            lines.append("*No thermal data available*")
            lines.append("")

        # Throttle Analysis
        lines.append("## Throttle Event Analysis")
        lines.append("")
        lines.append(f"- **Total Throttle Events:** {throttle_stats.get('total_events', 0)}")
        if throttle_stats.get("events_by_zone"):
            lines.append("- **Events by Zone:**")
            for zone, count in throttle_stats["events_by_zone"].items():
                lines.append(f"  - {zone}: {count}")
        if throttle_stats.get("first_event"):
            lines.append(f"- **First Event:** {throttle_stats['first_event']}")
        if throttle_stats.get("last_event"):
            lines.append(f"- **Last Event:** {throttle_stats['last_event']}")
        lines.append("")

        # Plots
        lines.append("## Time-Series Plots")
        lines.append("")
        lines.append("![Power Timeseries](plots/power_timeseries.png)")
        lines.append("")
        lines.append("![Thermal Timeseries](plots/thermal_timeseries.png)")
        lines.append("")
        lines.append("![Power Thermal Combined](plots/power_thermal_combined.png)")
        lines.append("")

        # Data files
        lines.append("## Data Files")
        lines.append("")
        lines.append(f"- Power timeseries: `power_timeseries.csv`")
        lines.append(f"- Thermal timeseries: `thermal_timeseries.csv`")
        lines.append(f"- Throttle events: `throttle_events.csv`")
        lines.append(f"- Tegrastats log: `tegrastats.log`")
        lines.append(f"- JSON summary: `profiling_summary.json`")
        lines.append("")

        report = "\n".join(lines)

        with open(self.report_path, "w") as f:
            f.write(report)

        log_ok(f"Report saved to: {self.report_path}")
        print(report)


# =============================================================================
# Main
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Q250-V3-Opti Enhanced Power/Thermal Profiling for Jetson Orin"
    )
    parser.add_argument(
        "--duration",
        "-d",
        type=int,
        default=DEFAULT_DURATION_SECONDS,
        help=f"Profiling duration in seconds (default: {DEFAULT_DURATION_SECONDS} = 30 min)",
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
        type=Path,
        default=Path(os.environ.get("JETSON_PROJECT_DIR", "~/Q250-V3-Opti")).expanduser(),
        help="Project directory on Jetson",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=Path,
        default=None,
        help="Output directory (default: <project_dir>/profiling)",
    )
    parser.add_argument(
        "--analyze-only",
        action="store_true",
        help="Only analyze existing data, don't run profiling",
    )

    args = parser.parse_args()

    project_dir = args.project_dir
    output_dir = args.output_dir or (project_dir / "profiling")
    output_dir.mkdir(parents=True, exist_ok=True)

    log_info("=" * 60)
    log_info("Q250-V3-Opti Enhanced Power/Thermal Profiling")
    log_info("=" * 60)
    log_info(f"Project: {project_dir}")
    log_info(f"Output: {output_dir}")
    log_info(f"Duration: {args.duration}s ({args.duration/60:.1f} min)")
    log_info(f"Interval: {args.interval}ms")
    log_info(f"Workload: {args.workload}")
    log_info("")

    if args.analyze_only:
        log_info("Running analysis only...")
        analyzer = ProfilerAnalyzer(output_dir)
        summary = analyzer.analyze()
        return 0 if summary["validation"]["overall_pass"] else 1

    # Check root for tegrastats/INA3221
    if os.geteuid() != 0:
        log_err("This script must be run as root (sudo) for tegrastats and INA3221 access")
        return 1

    # Check Jetson tools
    for tool in ["tegrastats", "nvpmodel"]:
        if not subprocess.run(["which", tool], capture_output=True).returncode == 0:
            log_err(f"{tool} not found - must run on Jetson Orin with JetPack")
            return 1

    # Set MAXN mode
    log_info("Setting MAXN power mode...")
    subprocess.run(["nvpmodel", "-m", "0"], capture_output=True)
    subprocess.run(["jetson_clocks"], capture_output=True)
    log_ok("MAXN mode active")

    # Initialize components
    collector = DataCollector(args.interval, output_dir)
    workload = WorkloadRunner(project_dir)

    # Signal handler for graceful shutdown
    def signal_handler(sig, frame):
        log_info("Signal received, stopping...")
        workload.stop()
        collector.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    try:
        # Start data collection
        collector.start()

        # Start workload
        workload.start(args.workload, args.duration)

        # Wait for duration
        log_info(f"Profiling for {args.duration} seconds ({args.duration/60:.1f} minutes)...")
        start_time = time.time()
        while time.time() - start_time < args.duration:
            remaining = args.duration - (time.time() - start_time)
            if int(remaining) % 60 == 0 and remaining > 0:
                log_info(f"  {remaining/60:.0f} minutes remaining...")
            time.sleep(1)

        # Stop workload
        workload.stop()

        # Stop collection
        collector.stop()

        # Analyze
        log_info("Profiling complete. Analyzing data...")
        analyzer = ProfilerAnalyzer(output_dir)
        summary = analyzer.analyze()

        # Final verdict
        if summary["validation"]["overall_pass"]:
            log_ok("=" * 60)
            log_ok("POWER/THERMAL PROFILING: PASS - All thresholds met")
            log_ok("=" * 60)
            return 0
        else:
            log_err("=" * 60)
            log_err("POWER/THERMAL PROFILING: FAIL - Thresholds exceeded")
            log_err("=" * 60)
            return 1

    except KeyboardInterrupt:
        log_info("Interrupted by user")
        workload.stop()
        collector.stop()
        return 130
    except Exception as e:
        log_err(f"Profiling failed: {e}")
        import traceback

        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
