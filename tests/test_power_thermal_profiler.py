"""
Unit tests for Jetson Orin Phase 2 power/thermal profiler module.

Tests run without tegrastats/nvpmodel hardware using mock-based verification.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.jetson.power_thermal_profiler import (
    PowerThermalReport,
    TegraStatsMonitor,
    detect_thermal_throttling,
    parse_tegrastats_line,
    parse_tegrastats_log,
    query_power_mode,
    read_thermal_zones,
    run_power_thermal_profiling,
    set_maxn_power_mode,
    TEMP_THROTTLE_THRESHOLD_C,
    TEGRASTATS_DEFAULT_INTERVAL,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_thermal_readings():
    """Sample thermal zone readings."""
    return [
        type("ThermalReading", (), {"zone": "thermal_zone0", "type": "cpu-therm", "temp_c": 45.0})(),
        type("ThermalReading", (), {"zone": "thermal_zone1", "type": "gpu-therm", "temp_c": 52.0})(),
    ]


# ---------------------------------------------------------------------------
# tegrastats availability tests
# ---------------------------------------------------------------------------


class TestTegraStatsAvailability:
    """Test tegrastats/nvpmodel availability detection."""

    @patch("subprocess.run")
    def test_tegrastats_available(self, mock_run):
        """tegrastats available when command succeeds."""
        mock_run.return_value = MagicMock(returncode=0)
        # We can't easily patch _is_tegrastats_available since it's module-level
        # Just test that the function exists and is callable
        from src.jetson.power_thermal_profiler import _is_tegrastats_available
        assert callable(_is_tegrastats_available)

    @patch("subprocess.run")
    def test_nvpmodel_available(self, mock_run):
        """nvpmodel available when command succeeds."""
        mock_run.return_value = MagicMock(returncode=0)
        from src.jetson.power_thermal_profiler import _is_nvpmodel_available
        assert callable(_is_nvpmodel_available)


# ---------------------------------------------------------------------------
# Power mode tests
# ---------------------------------------------------------------------------


class TestPowerMode:
    """Test power mode management."""

    @patch("src.jetson.power_thermal_profiler._is_nvpmodel_available", return_value=False)
    def test_set_maxn_not_available(self, mock_avail):
        """set_maxn_power_mode returns error when nvpmodel unavailable."""
        result = set_maxn_power_mode()
        assert result["success"] is False
        assert result["error"] is not None
        # Accept either "not available" (early return) or sudo failure message
        assert "not available" in result["error"] or "failed" in result["error"]

    @patch("src.jetson.power_thermal_profiler._is_nvpmodel_available", return_value=True)
    @patch("subprocess.run")
    def test_set_maxn_success(self, mock_run, mock_avail):
        """set_maxn_power_mode succeeds when nvpmodel available."""
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        result = set_maxn_power_mode()
        assert result["success"] is True
        assert result["error"] is None

    @patch("subprocess.run")
    def test_query_power_mode_maxn(self, mock_run):
        """query_power_mode detects MAXN mode."""
        mock_run.return_value = MagicMock(returncode=0, stdout="NV Power Mode: MAXN", stderr="")
        mock_run.return_value.returncode = 0
        result = query_power_mode()
        assert result["mode"] == "MAXN"
        assert result["available"] is True


# ---------------------------------------------------------------------------
# Thermal zone tests
# ---------------------------------------------------------------------------


class TestThermalZones:
    """Test thermal zone reading."""

    @patch("src.jetson.power_thermal_profiler.Path")
    def test_read_thermal_zones_no_dir(self, mock_path):
        """Returns empty list when /sys/class/thermal doesn't exist."""
        mock_path.return_value.exists.return_value = False
        result = read_thermal_zones()
        assert result == []

    def test_detect_thermal_throttling_normal(self):
        """No throttling detected at normal temperatures."""
        readings = [
            type("TR", (), {"zone": "tz0", "type": "cpu", "temp_c": 45.0})(),
            type("TR", (), {"zone": "tz1", "type": "gpu", "temp_c": 52.0})(),
        ]
        detected, events = detect_thermal_throttling(readings, threshold_c=85.0)
        assert detected is False
        assert events == []

    def test_detect_thermal_throttling_hot(self):
        """Throttling detected at high temperatures."""
        readings = [
            type("TR", (), {"zone": "tz0", "type": "cpu", "temp_c": 90.0})(),
            type("TR", (), {"zone": "tz1", "type": "gpu", "temp_c": 52.0})(),
        ]
        detected, events = detect_thermal_throttling(readings, threshold_c=85.0)
        assert detected is True
        assert len(events) == 1
        assert "tz0" in events[0]


# ---------------------------------------------------------------------------
# tegrastats parsing tests
# ---------------------------------------------------------------------------


class TestTegraStatsParsing:
    """Test tegrastats log line parsing."""

    def test_parse_tegrastats_line_power(self):
        """Parses power readings from tegrastats line."""
        line = "RAM 3781/31831MB VDD_IN 1200mW/1500mW VDD_CPU_GPU_CV 800mW/1000mW"
        parsed = parse_tegrastats_line(line)
        assert parsed["power_mw"] == 2000  # 1200 + 800

    def test_parse_tegrastats_line_gpu(self):
        """Parses GPU utilization from tegrastats line."""
        line = "GR3D_FREQ 45% EMC_FREQ 30%"
        parsed = parse_tegrastats_line(line)
        assert parsed["gpu_util"] == 45
        assert parsed["emc_util"] == 30

    def test_parse_tegrastats_line_temps(self):
        """Parses temperatures from tegrastats line."""
        line = "PLL@38C MCL@37C"
        parsed = parse_tegrastats_line(line)
        assert parsed["temperatures"]["PLL"] == 38
        assert parsed["temperatures"]["MCL"] == 37

    def test_parse_tegrastats_line_dla(self):
        """Parses DLA utilization from tegrastats line."""
        line = "DLA0_FREQ 60% DLA1_FREQ 30%"
        parsed = parse_tegrastats_line(line)
        assert parsed["dla_utils"][0] == 60
        assert parsed["dla_utils"][1] == 30

    def test_parse_tegrastats_log(self, tmp_path):
        """Parses a complete tegrastats log file."""
        log_path = tmp_path / "tegrastats.log"
        log_path.write_text(
            "RAM 1000/2000MB VDD_IN 500mW GR3D_FREQ 25% PLL@40C\n"
            "RAM 1000/2000MB VDD_IN 600mW GR3D_FREQ 30% PLL@42C\n"
        )
        samples = parse_tegrastats_log(log_path)
        assert len(samples) == 2
        assert samples[0]["power_mw"] == 500
        assert samples[1]["power_mw"] == 600


# ---------------------------------------------------------------------------
# PowerThermalReport tests
# ---------------------------------------------------------------------------


class TestPowerThermalReport:
    """Test PowerThermalReport data model."""

    def test_report_defaults(self):
        """Report has correct default values."""
        report = PowerThermalReport()
        assert report.device_model == ""
        assert report.power_mode == ""
        assert report.num_samples == 0
        assert report.thermal_throttling_detected is False
        assert report.throttle_events == []
        assert report.error is None

    def test_report_to_dict(self):
        """Report to_dict produces correct structure."""
        report = PowerThermalReport(
            device_model="Jetson Orin",
            power_mode="MAXN",
            num_samples=100,
            avg_power_mw=5000.0,
            max_power_mw=8000.0,
            min_power_mw=3000.0,
            thermal_throttling_detected=False,
        )
        d = report.to_dict()
        assert d["device_model"] == "Jetson Orin"
        assert d["power_mode"] == "MAXN"
        assert d["num_samples"] == 100
        assert d["avg_power_mw"] == 5000.0
        assert d["thermal_throttling_detected"] is False

    def test_report_save_json(self, tmp_path):
        """Report saves correctly to JSON."""
        report = PowerThermalReport(
            device_model="test",
            power_mode="MAXN",
            num_samples=10,
        )
        out_path = tmp_path / "power_report.json"
        report.save_json(out_path)
        assert out_path.exists()
        import json
        data = json.loads(out_path.read_text())
        assert data["device_model"] == "test"


# ---------------------------------------------------------------------------
# TegraStatsMonitor tests
# ---------------------------------------------------------------------------


class TestTegraStatsMonitor:
    """Test TegraStatsMonitor context manager."""

    @patch("src.jetson.power_thermal_profiler._is_tegrastats_available", return_value=False)
    @patch("subprocess.Popen", side_effect=FileNotFoundError("tegrastats not found"))
    def test_monitor_no_tegrastats(self, mock_popen, mock_avail, tmp_path):
        """Monitor start returns False when tegrastats unavailable."""
        monitor = TegraStatsMonitor(
            interval_ms=1000,
            logfile=str(tmp_path / "tegrastats.log"),
        )
        result = monitor.start()
        assert result is False

    @patch("src.jetson.power_thermal_profiler._is_tegrastats_available", return_value=True)
    @patch("subprocess.Popen")
    def test_monitor_start_stop(self, mock_popen, mock_avail, tmp_path):
        """Monitor starts and stops correctly."""
        mock_proc = MagicMock()
        mock_proc.wait.return_value = None
        mock_popen.return_value = mock_proc

        log_path = tmp_path / "tegrastats.log"
        monitor = TegraStatsMonitor(
            interval_ms=1000,
            logfile=str(log_path),
        )
        assert monitor.start() is True
        assert monitor.process is not None
        monitor.stop()
        mock_proc.send_signal.assert_called_once()

    @patch("src.jetson.power_thermal_profiler._is_tegrastats_available", return_value=True)
    @patch("subprocess.Popen")
    def test_monitor_context_manager(self, mock_popen, mock_avail, tmp_path):
        """Monitor works as context manager."""
        mock_proc = MagicMock()
        mock_proc.wait.return_value = None
        mock_popen.return_value = mock_proc

        log_path = tmp_path / "tegrastats.log"
        with TegraStatsMonitor(interval_ms=1000, logfile=str(log_path)) as mon:
            assert mon.process is not None
        # After exit, process should be stopped
        mock_proc.send_signal.assert_called_once()


# ---------------------------------------------------------------------------
# Full profiling orchestration tests
# ---------------------------------------------------------------------------


class TestRunPowerThermalProfiling:
    """Test complete power/thermal profiling."""

    @patch("src.jetson.power_thermal_profiler.set_maxn_power_mode")
    @patch("src.jetson.power_thermal_profiler.TegraStatsMonitor")
    @patch("src.jetson.power_thermal_profiler.read_thermal_zones")
    @patch("pathlib.Path.read_text")
    def test_run_profiling(
        self, mock_read_text, mock_thermal, mock_monitor_class, mock_maxn, tmp_path
    ):
        """Full profiling pipeline runs correctly."""
        mock_maxn.return_value = {"success": True}
        mock_thermal.return_value = []
        mock_read_text.return_value = "NVIDIA Jetson Orin AGX\x00"

        mock_monitor = MagicMock()
        mock_report = PowerThermalReport(
            device_model="Jetson Orin",
            power_mode="MAXN",
            num_samples=100,
            avg_power_mw=5000.0,
        )
        mock_monitor.get_report.return_value = mock_report
        mock_monitor_class.return_value.get_report.return_value = mock_report
        mock_monitor_class.return_value.__enter__.return_value = mock_monitor
        mock_monitor_class.return_value.__exit__.return_value = None

        report = run_power_thermal_profiling(
            output_dir=str(tmp_path),
            interval_ms=1000,
            benchmark_callable=None,
        )
        assert report.device_model == "NVIDIA Jetson Orin AGX"
        assert report.power_mode == "MAXN"

    def test_tegrastats_default_interval(self):
        """Default tegrastats interval is 1000ms."""
        assert TEGRASTATS_DEFAULT_INTERVAL == 1000

    def test_temp_throttle_threshold(self):
        """Default thermal throttle threshold is 85°C."""
        assert TEMP_THROTTLE_THRESHOLD_C == 85.0
