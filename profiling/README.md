# Power/Thermal Profiling — Jetson Orin (Multi-Mode: MAXN, 15W, 30W)

This directory contains scripts for **Action item 5/8: Run power/thermal profiling — all nvpmodel modes, tegrastats logging, INA3221 rails, throttle detection, comparative power/perf curves**.

## Files

| File | Description |
|------|-------------|
| `power_thermal_profile.sh` | Original bash script for basic profiling (MAXN mode only) |
| `analyze_thermal.py` | Post-run analysis: parse tegrastats log, compute thermal delta |
| `power_thermal_profiling.py` | **Enhanced Python profiler** — 30+ min sustained workloads, INA3221 rails, throttle detection, time-series plots (MAXN mode) |
| `power_thermal_profiling_multimode.py` | **Multi-mode Python profiler** — Tests ALL nvpmodel modes (MAXN, 15W, 30W) with comparative analysis |
| `requirements_profiling.txt` | Python dependencies for enhanced profilers |
| `deploy_profiling.sh` | **Deployment script** (in `scripts/`) — deploys and runs MAXN profiling on Jetson Orin |
| `deploy_multimode_profiling.sh` | **Multi-mode deployment script** (in `scripts/`) — deploys and runs ALL modes on Jetson Orin |

## Prerequisites

- Jetson Orin with JetPack 6.x
- Root/sudo access (for `nvpmodel`, `tegrastats`, `jetson_clocks`, INA3221 access)
- Python packages: `pandas`, `matplotlib`, `numpy` (install via `requirements_profiling.txt`)

## Quick Start (Multi-Mode Profiling)

### 1. Deploy and Run from Development Machine

```bash
# From project root - runs all 3 modes (MAXN, 15W, 30W), 30 min each (~90 min total)
./scripts/deploy_multimode_profiling.sh

# Quick test: 10 min per mode
./scripts/deploy_multimode_profiling.sh --duration 600

# Custom settings:
./scripts/deploy_multimode_profiling.sh \
    --host jetson-orin.local \
    --user jetson \
    --duration 1800 \
    --workload both \
    --modes "MAXN 15W 30W"
```

### 2. Run Directly on Jetson Orin

```bash
# On Jetson, as root:
sudo pip3 install -r profiling/requirements_profiling.txt

# Full multi-mode profiling (30 min per mode, default):
sudo python3 profiling/power_thermal_profiling_multimode.py

# Quick test (10 min per mode):
sudo python3 profiling/power_thermal_profiling_multimode.py --duration 600

# Custom modes:
sudo python3 profiling/power_thermal_profiling_multimode.py --modes MAXN 15W

# TensorRT only:
sudo python3 profiling/power_thermal_profiling_multimode.py --workload tensorrt --duration 1800

# Analyze existing data only:
python3 profiling/power_thermal_profiling_multimode.py --analyze-only --output-dir profiling/
```

### 3. Verify Acceptance Criteria

```bash
# After profiling completes, verify against acceptance criteria:
python3 scripts/validation/verify_power_thermal_criteria.py --profiling-dir /home/ubuntu/Q250-V3-Opti/profiling
```

## What the Multi-Mode Profiler Does

1. **Iterates through all nvpmodel modes** (MAXN=Mode 0, 15W=Mode 1, 30W=Mode 2)
2. **Sets each mode** with proper `nvpmodel` and `jetson_clocks` configuration
3. **Waits for thermal equilibrium** (30s) before each mode
4. **Starts continuous monitoring** per mode (configurable interval, default 1s):
   - **INA3221 power rails**: VDD_GPU, VDD_CPU, VDD_SOC, VDD_CV, VDD_VDDRQ, VDD_SYS5V (voltage, current, power)
   - **Thermal zones**: All `/sys/class/thermal` zones (CPU, GPU, SOC, CV, etc.)
   - **Throttle events**: Detects passive trip point crossings (thermal throttling)
   - **tegrastats**: Parallel logging for GPU/DLA/CPU frequency correlation
5. **Runs sustained inference workloads** for 30+ minutes per mode:
   - CUDA kernel benchmarks (geometric dive, spiral dive, sine dive, jink)
   - TensorRT INT8 inference (entropy + percentile engines)
6. **Validates against gate thresholds per mode**:
   - ✅ Power draw within spec (MAXN<60W, 15W<16.5W, 30W<33W)
   - ✅ Peak temperature < 85°C (no throttle below 85°C skin temp)
   - ✅ Zero thermal throttle events at nominal mode
   - ✅ Frequency stability ±5% (CPU, GPU, DLA)
7. **Produces comprehensive outputs**:
   - Per-mode CSV data (`power_timeseries_{mode}.csv`, `thermal_timeseries_{mode}.csv`, `throttle_events_{mode}.csv`)
   - Per-mode tegrastats logs (`tegrastats_{mode}.log`)
   - Comparative plots across all modes
   - Comprehensive multi-mode report with go/no-go recommendation

## Multi-Mode Gate Validation Criteria

| Metric | MAXN | 15W | 30W | Validation |
|--------|------|-----|-----|------------|
| Average Power | < 60W | < 16.5W | < 33W | PASS/FAIL per mode |
| Peak Temperature | < 85°C | < 85°C | < 85°C | PASS/FAIL per mode |
| Thermal Throttle Events | 0 | 0 | 0 | PASS/FAIL per mode |
| Frequency Stability | ±5% | ±5% | ±5% | PASS/FAIL per mode |

**Overall gate passes only if ALL criteria pass for ALL tested modes.**

## Output Files (Per Mode)

```
profiling/
├── mode_MAXN/
│   ├── power_timeseries_MAXN.csv
│   ├── thermal_timeseries_MAXN.csv
│   ├── throttle_events_MAXN.csv
│   ├── tegrastats_MAXN.log
│   └── profiling_summary.json
├── mode_15W/
│   ├── power_timeseries_15W.csv
│   ├── thermal_timeseries_15W.csv
│   ├── throttle_events_15W.csv
│   ├── tegrastats_15W.log
│   └── profiling_summary.json
├── mode_30W/
│   ├── power_timeseries_30W.csv
│   ├── thermal_timeseries_30W.csv
│   ├── throttle_events_30W.csv
│   ├── tegrastats_30W.log
│   └── profiling_summary.json
├── plots/
│   ├── power_comparison.png
│   ├── thermal_comparison.png
│   ├── frequency_comparison.png
│   └── power_perf_tradeoff.png
├── multimode_profiling_report.md      # Comprehensive report
└── multimode_profiling_summary.json   # Machine-readable summary
```

## Comparative Plots Generated

1. **Power Comparison** (`power_comparison.png`) - Avg/peak power bars, time-series overlay, per-rail breakdown, efficiency
2. **Thermal Comparison** (`thermal_comparison.png`) - Peak/avg temp bars, time-series overlay, throttle events, per-zone comparison
3. **Frequency Comparison** (`frequency_comparison.png`) - Avg frequency by mode, stability (CV%), min-max range
4. **Power vs Performance Trade-off** (`power_perf_tradeoff.png`) - Scatter plot of power vs GPU frequency per mode

## Acceptance Criteria Verification

The verification script (`scripts/validation/verify_power_thermal_criteria.py`) checks:

1. ✅ All required modes (MAXN, 15W, 30W) were tested
2. ✅ Zero thermal throttle events at nominal mode (MAXN) below 85°C
3. ✅ No thermal throttle below 85°C skin temp across all modes
4. ✅ Power draw within spec for each nvpmodel mode
5. ✅ Frequency stability ±5% across all modes
6. ✅ Power/perf curves documented per mode (report + plots)

## Integration with Pipeline

The `scripts/deploy_multimode_profiling.sh` orchestrates:
1. SSH connection test
2. Project deployment (if needed)
3. Dependency installation on Jetson
4. Multi-mode sustained profiling run (30+ min × 3 modes = ~90 min)
5. Results download and local report generation

For CI/CD, the GitHub Actions workflow can be extended with a `power_thermal_multimode` stage.

## Hardware Requirement

This task **must** run on physical Jetson Orin hardware. `nvpmodel`, `tegrastats`, `/sys/class/thermal`, and INA3221 sysfs interfaces are Jetson-specific and unavailable on x86/macOS hosts.

The Jetson Orin must be reachable via SSH with key-based authentication configured (see `README_JETSON_SSH.md`).

## Legacy Scripts

The original `power_thermal_profile.sh` and `analyze_thermal.py` remain for backward compatibility and quick baseline/final delta checks. They run shorter workloads and don't produce time-series plots or throttle detection.

The single-mode `power_thermal_profiling.py` remains for MAXN-only validation when full multi-mode is not needed.
