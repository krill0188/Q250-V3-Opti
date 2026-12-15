"""
Power/thermal profiling with tegrastats for Jetson Orin (sm_87)
Phase 2 target-specific DoD validation.

Provides:
- tegrastats process management (start/stop monitoring)
- tegrastats log parsing (power, temperature, GPU/DLA/EMC utilization)
- Thermal throttling detection from /sys/class/thermal
- Power/thermal report generation
- Integration with benchmark execution (monitor while benchmarks run)

Designed to run on Jetson Orin target (MAXN mode); degrades gracefully
on hosts without tegrastats.
"""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

TEGRASTATS_DEFAULT_INTERVAL = 1000  # ms
TEMP_THROTTLE_THRESHOLD_C = 85.0  # Jetson Orin thermal throttle threshold
POWER_RAIL_NAMES = {
    "VID": "CPU core voltage",
    "VDD_CPU_GPU_CV": "CPU+GPU core voltage",
    "VDD_SOC": "SoC voltage",
    "VDD_WIFI": "WiFi voltage",
    "VDD_5V0_SYS": "5V system rail",
}


@dataclass
class ThermalReading:
    """Single thermal zone reading."""

    zone: str
    type: str
    temp_c: float


@dataclass
class PowerReading:
    """Single power rail reading from tegrastats."""

    rail: str
    power_mw: float
    voltage_mv: Optional[float] = None
    current_ma: Optional[float] = None


@dataclass
class UtilizationReading:
    """GPU/DLA/EMC utilization reading."""

    gpu_percent: Optional[float] = None
    dla_percent: Optional[float] = None
    emc_percent: Optional[float] = None
    avp_percent: Optional[float] = None


@dataclass
class PowerThermalSample:
    """A single timestamped power/thermal sample."""

    timestamp: str
    temperature_c: Optional[float]
    power_mw: Optional[float]
    utilization: Optional[UtilizationReading]
    raw_line: str


@dataclass
class PowerThermalReport:
    """Complete power/thermal profiling report."""

    device_model: str = ""
    power_mode: str = ""
    tegrastats_interval_ms: int = TEGRASTATS_DEFAULT_INTERVAL
    duration_seconds: float = 0.0
    num_samples: int = 0
    samples: list[PowerThermalSample] = field(default_factory=list)
    baseline_thermal: list[ThermalReading] = field(default_factory=list)
    final_thermal: list[ThermalReading] = field(default_factory=list)
    avg_power_mw: Optional[float] = None
    max_power_mw: Optional[float] = None
    min_power_mw: Optional[float] = None
    avg_temperature_c: Optional[float] = None
    max_temperature_c: Optional[float] = None
    thermal_throttling_detected: bool = False
    throttle_events: list[str] = field(default_factory=list)
    error: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "device_model": self.device_model,
            "power_mode": self.power_mode,
            "tegrastats_interval_ms": self.tegrastats_interval_ms,
            "duration_seconds": self.duration_seconds,
            "num_samples": self.num_samples,
            "avg_power_mw": self.avg_power_mw,
            "max_power_mw": self.max_power_mw,
            "min_power_mw": self.min_power_mw,
            "avg_temperature_c": self.avg_temperature_c,
            "max_temperature_c": self.max_temperature_c,
            "thermal_throttling_detected": self.thermal_throttling_detected,
            "throttle_events": self.throttle_events,
            "baseline_thermal": [
                {"zone": t.zone, "type": t.type, "temp_c": t.temp_c}
                for t in self.baseline_thermal
            ],
            "final_thermal": [
                {"zone": t.zone, "type": t.type, "temp_c": t.temp_c}
                for t in self.final_thermal
            ],
            "error": self.error,
        }

    def save_json(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2))


# ---------------------------------------------------------------------------
# tegrastats availability
# ---------------------------------------------------------------------------

def _is_tegrastats_available() -> bool:
    """Check if tegrastats is available on this host."""
    try:
        result = subprocess.run(
            ["tegrastats", "--version"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False


def _is_nvpmodel_available() -> bool:
    """Check if nvpmodel is available on this host."""
    try:
        result = subprocess.run(
            ["nvpmodel", "-q"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False


# ---------------------------------------------------------------------------
# Power mode management
# ---------------------------------------------------------------------------

def set_maxn_power_mode() -> dict[str, Any]:
    """Set Jetson Orin to MAXN power mode (nvpmodel -m 0).

    Returns a dict with success status and any error message.
    """
    result = {"success": False, "error": None, "output": ""}

    if not _is_nvpmodel_available():
        result["error"] = "nvpmodel not available on this host"
        return result

    try:
        proc = subprocess.run(
            ["sudo", "nvpmodel", "-m", "0"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        result["output"] = proc.stdout + proc.stderr
        result["success"] = proc.returncode == 0
        if proc.returncode != 0:
            result["error"] = f"nvpmodel -m 0 failed (exit {proc.returncode})"
    except subprocess.TimeoutExpired:
        result["error"] = "nvpmodel command timed out"
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"nvpmodel failed: {exc}"

    return result


def query_power_mode() -> dict[str, Any]:
    """Query current power mode via nvpmodel -q.

    Returns a dict with the current power mode info.
    """
    result = {"mode": None, "available": _is_nvpmodel_available(), "error": None}

    if not result["available"]:
        result["error"] = "nvpmodel not available"
        return result

    try:
        proc = subprocess.run(
            ["nvpmodel", "-q"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        output = proc.stdout + proc.stderr
        result["output"] = output

        # Parse mode from output (e.g., "NV Power Mode: MAXN")
        for line in output.splitlines():
            if "MAXN" in line.upper():
                result["mode"] = "MAXN"
                break
            elif "MAXQ" in line.upper():
                result["mode"] = "MAXQ"
                break
            elif "10W" in line.upper() or "15W" in line.upper():
                result["mode"] = line.strip()

    except Exception as exc:  # noqa: BLE001
        result["error"] = f"nvpmodel -q failed: {exc}"

    return result


# ---------------------------------------------------------------------------
# Thermal zone reading
# ---------------------------------------------------------------------------

def read_thermal_zones() -> list[ThermalReading]:
    """Read all thermal zone temperatures from /sys/class/thermal.

    Returns a list of ThermalReading objects.
    """
    readings: list[ThermalReading] = []
    thermal_dir = Path("/sys/class/thermal")

    if not thermal_dir.exists():
        return readings

    for zone_dir in sorted(thermal_dir.glob("thermal_zone*")):
        temp_file = zone_dir / "temp"
        type_file = zone_dir / "type"

        if not temp_file.exists():
            continue

        try:
            temp_raw = temp_file.read_text().strip()
            temp_c = int(temp_raw) / 1000.0
        except (ValueError, OSError):
            continue

        zone_type = "unknown"
        if type_file.exists():
            try:
                zone_type = type_file.read_text().strip()
            except OSError:
                pass

        zone_name = zone_dir.name

        readings.append(
            ThermalReading(
                zone=zone_name,
                type=zone_type,
                temp_c=round(temp_c, 1),
            )
        )

    return readings


def detect_thermal_throttling(
    readings: list[ThermalReading],
    threshold_c: float = TEMP_THROTTLE_THRESHOLD_C,
) -> tuple[bool, list[str]]:
    """Detect thermal throttling based on temperature readings.

    Returns (throttling_detected, list_of_event_messages).
    """
    events: list[str] = []
    detected = False

    for reading in readings:
        if reading.temp_c >= threshold_c:
            detected = True
            events.append(
                f"Thermal throttle risk: {reading.zone} ({reading.type}) "
                f"at {reading.temp_c}°C (threshold: {threshold_c}°C)"
            )

    return detected, events


# ---------------------------------------------------------------------------
# tegrastats log parsing
# ---------------------------------------------------------------------------

# tegrastats output format example:
# RAM 3781/31831MB (lfb 456kB) SWAP 43/16383MB (cached 10MB) IRAM 0/271kB
# CPU [0%@1200,0%@1200,0%@1200,0%@1200,0%@1200,0%@1200,0%@1200,0%@1200]
# EMC_FREQ 0% GR3D_FREQ 0% PLL@38C MCL@37C
# VDD_IN 0mW/0mW VDD_CPU_GPU_CV 0mW/0mW VDD_SOC 0mW/0mW
# VDD_WIFI 0mW VDD_5V0_SYS 0mW

_POWER_PATTERN = re.compile(r"(\w+)\s+(\d+)mW(?:/(\d+)mW)?")
_GR3D_PATTERN = re.compile(r"GR3D_FREQ\s+(\d+)%")
_DLA_PATTERN = re.compile(r"DLA(\d)_FREQ\s+(\d+)%")
_TEM_PATTERN = re.compile(r"(\w+)@(\d+)C")


def parse_tegrastats_line(line: str) -> dict[str, Any]:
    """Parse a single tegrastats log line into structured data.

    Returns a dict with keys:
        - power_mw: total power in milliwatts (if available)
        - temperatures: dict of sensor_name -> temp_c
        - gpu_util: GPU utilization percent (if available)
        - dla_utils: dict of dla_core -> utilization percent
        - emc_util: EMC utilization percent (if available)
        - raw: original line
    """
    parsed: dict[str, Any] = {
        "power_mw": None,
        "temperatures": {},
        "gpu_util": None,
        "dla_utils": {},
        "emc_util": None,
        "raw": line,
    }

    # Extract total power (sum of all rails)
    power_matches = _POWER_PATTERN.findall(line)
    total_power = 0
    found_power = False
    for match in power_matches:
        rail = match[0]
        current = int(match[1])
        peak = int(match[2]) if match[2] else 0
        total_power += current
        found_power = True
    if found_power:
        parsed["power_mw"] = total_power

    # Extract GPU utilization
    gr3d_match = _GR3D_PATTERN.search(line)
    if gr3d_match:
        parsed["gpu_util"] = int(gr3d_match.group(1))

    # Extract DLA utilization
    for dla_match in _DLA_PATTERN.finditer(line):
        core = int(dla_match.group(1))
        util = int(dla_match.group(2))
        parsed["dla_utils"][core] = util

    # Extract temperatures
    for temp_match in _TEM_PATTERN.finditer(line):
        sensor = temp_match.group(1)
        temp = int(temp_match.group(2))
        parsed["temperatures"][sensor] = temp

    # Extract EMC utilization
    emc_match = re.search(r"EMC_FREQ\s+(\d+)%", line)
    if emc_match:
        parsed["emc_util"] = int(emc_match.group(1))

    return parsed


def parse_tegrastats_log(log_path: str | Path) -> list[dict[str, Any]]:
    """Parse a complete tegrastats log file.

    Returns a list of parsed sample dicts.
    """
    samples: list[dict[str, Any]] = []
    path = Path(log_path)

    if not path.exists():
        return samples

    try:
        with open(path, "r") as f:
            for line in f:
                line = line.strip()
                if line:
                    samples.append(parse_tegrastats_line(line))
    except OSError:  # noqa: BLE001
        pass

    return samples


# ---------------------------------------------------------------------------
# tegrastats process management
# ---------------------------------------------------------------------------

class TegraStatsMonitor:
    """Context manager for tegrastats monitoring during benchmarks.

    Usage:
        with TegraStatsMonitor(interval_ms=1000, logfile="tegrastats.log") as mon:
            # run benchmarks here
            pass
        report = mon.get_report()
    """

    def __init__(
        self,
        interval_ms: int = TEGRASTATS_DEFAULT_INTERVAL,
        logfile: str | Path = "tegrastats_power_thermal.log",
        strlen: int = 0,
    ):
        self.interval_ms = interval_ms
        self.logfile = Path(logfile)
        self.process: Optional[subprocess.Popen] = None
        self.start_time: Optional[float] = None
        self.strlen = strlen

    def __enter__(self) -> "TegraStatsMonitor":
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.stop()

    def start(self) -> bool:
        """Start tegrastats monitoring in background."""
        if not _is_tegrastats_available():
            return False

        self.logfile.parent.mkdir(parents=True, exist_ok=True)

        try:
            cmd = [
                "sudo", "tegrastats",
                f"--interval={self.interval_ms}",
                f"--logfile={self.logfile}",
                f"--strlen={self.strlen}",
            ]
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            self.start_time = time.time()
            # Give tegrastats a moment to start writing
            time.sleep(0.5)
            return True
        except Exception:  # noqa: BLE001
            return False

    def stop(self) -> bool:
        """Stop tegrastats monitoring."""
        if self.process is None:
            return True

        try:
            self.process.send_signal(signal.SIGTERM)
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        except Exception:  # noqa: BLE001
            pass

        # Also pkill any lingering tegrastats
        try:
            subprocess.run(
                ["sudo", "pkill", "-f", "tegrastats"],
                capture_output=True,
                timeout=5,
            )
        except Exception:  # noqa: BLE001
            pass

        self.process = None
        return True

    def get_report(self) -> PowerThermalReport:
        """Generate a PowerThermalReport from the collected log."""
        report = PowerThermalReport(
            tegrastats_interval_ms=self.interval_ms,
            error=None if _is_tegrastats_available() else "tegrastats not available",
        )

        # Query power mode
        pm = query_power_mode()
        report.power_mode = pm.get("mode") or "unknown"

        # Read thermal zones (baseline and final)
        report.baseline_thermal = read_thermal_zones()
        report.final_thermal = read_thermal_zones()

        # Check for thermal throttling
        throttling, events = detect_thermal_throttling(
            report.final_thermal
        )
        report.thermal_throttling_detected = throttling
        report.throttle_events = events

        # Parse log file if it exists
        if self.logfile.exists():
            samples = parse_tegrastats_log(self.logfile)
            report.num_samples = len(samples)

            if self.start_time is not None:
                report.duration_seconds = time.time() - self.start_time

            # Extract power and temperature stats
            power_values = []
            temp_values = []

            for sample in samples:
                if sample.get("power_mw") is not None:
                    power_values.append(sample["power_mw"])
                temps = sample.get("temperatures", {})
                if temps:
                    # Use the highest temperature reading
                    temp_values.append(max(temps.values()))

            if power_values:
                report.avg_power_mw = round(sum(power_values) / len(power_values), 1)
                report.max_power_mw = max(power_values)
                report.min_power_mw = min(power_values)

            if temp_values:
                report.avg_temperature_c = round(sum(temp_values) / len(temp_values), 1)
                report.max_temperature_c = max(temp_values)

        return report


# ---------------------------------------------------------------------------
# Convenience: run benchmark under power/thermal monitoring
# ---------------------------------------------------------------------------

def run_with_power_monitoring(
    benchmark_callable,
    interval_ms: int = TEGRASTATS_DEFAULT_INTERVAL,
    logfile: str | Path = "tegrastats_power_thermal.log",
) -> tuple[Any, PowerThermalReport]:
    """Run a benchmark callable under tegrastats power/thermal monitoring.

    Args:
        benchmark_callable: A callable that runs the benchmark and returns a result.
        interval_ms: tegrastats sampling interval in milliseconds.
        logfile: Path to tegrastats log file.

    Returns (benchmark_result, power_thermal_report).
    """
    monitor = TegraStatsMonitor(
        interval_ms=interval_ms,
        logfile=logfile,
    )

    try:
        with monitor:
            benchmark_result = benchmark_callable()
    finally:
        # Ensure monitor is stopped even if benchmark fails
        monitor.stop()

    report = monitor.get_report()
    return benchmark_result, report


# ---------------------------------------------------------------------------
# Full power/thermal profiling orchestration
# ---------------------------------------------------------------------------

def run_power_thermal_profiling(
    output_dir: str | Path = "profiling",
    interval_ms: int = TEGRASTATS_DEFAULT_INTERVAL,
    benchmark_callable=None,
) -> PowerThermalReport:
    """Run complete power/thermal profiling.

    Args:
        output_dir: Directory for tegrastats logs and reports.
        interval_ms: tegrastats sampling interval in milliseconds.
        benchmark_callable: Optional benchmark to run under monitoring.

    Returns a PowerThermalReport.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    logfile = output_dir / "tegrastats_power_thermal.log"
    report_path = output_dir / "power_thermal_report.json"

    # Set MAXN power mode
    set_maxn_power_mode()

    # Read baseline thermal
    baseline = read_thermal_zones()

    # Run monitoring
    monitor = TegraStatsMonitor(
        interval_ms=interval_ms,
        logfile=logfile,
    )

    try:
        with monitor:
            if benchmark_callable is not None:
                benchmark_callable()
            else:
                # Just monitor for a short period
                time.sleep(5)
    finally:
        monitor.stop()

    # Read final thermal
    final_thermal = read_thermal_zones()

    # Generate report
    report = monitor.get_report()
    report.baseline_thermal = baseline
    report.final_thermal = final_thermal

    # Check for throttling
    throttling, events = detect_thermal_throttling(final_thermal)
    report.thermal_throttling_detected = throttling
    report.throttle_events = events

    # Get device model
    try:
        model = Path("/proc/device-tree/model").read_text().strip("\x00")
        report.device_model = model
    except OSError:
        report.device_model = "unknown"

    # Save report
    report.save_json(report_path)

    return report


def print_power_thermal_summary(report: PowerThermalReport) -> None:
    """Print a human-readable power/thermal summary."""
    print("\n" + "=" * 60)
    print("Power/Thermal Profiling Report (tegrastats, MAXN mode)")
    print("=" * 60)
    print(f"Device: {report.device_model}")
    print(f"Power mode: {report.power_mode}")
    print(f"Monitoring duration: {report.duration_seconds:.1f} seconds")
    print(f"Samples collected: {report.num_samples}")

    if report.avg_power_mw is not None:
        print(f"\nPower consumption:")
        print(f"  Average: {report.avg_power_mw:.1f} mW")
        print(f"  Max:     {report.max_power_mw:.1f} mW")
        print(f"  Min:     {report.min_power_mw:.1f} mW")

    if report.avg_temperature_c is not None:
        print(f"\nTemperature:")
        print(f"  Average: {report.avg_temperature_c:.1f}°C")
        print(f"  Max:     {report.max_temperature_c:.1f}°C")

    print(f"\nThermal throttling: {'DETECTED' if report.thermal_throttling_detected else 'None'}")
    for event in report.throttle_events:
        print(f"  - {event}")

    print(f"\nBaseline thermal zones:")
    for t in report.baseline_thermal:
        print(f"  {t.zone} ({t.type}): {t.temp_c}°C")

    print(f"\nFinal thermal zones:")
    for t in report.final_thermal:
        print(f"  {t.zone} ({t.type}): {t.temp_c}°C")

    print("=" * 60 + "\n")
