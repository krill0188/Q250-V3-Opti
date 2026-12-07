# Power/Thermal Profiling — Jetson Orin (MAXN mode)

This directory contains scripts for Action item 5/8: **Run power/thermal profiling — MAXN mode, tegrastats logging, baseline/final thermal delta**.

## Files

| File | Description |
|------|-------------|
| `power_thermal_profile.sh` | On-device profiling script (run with `sudo` on Jetson Orin) |
| `analyze_thermal.py` | Post-run analysis: parse tegrastats log, compute thermal delta |

## Prerequisites

- Jetson Orin with JetPack 6.x
- Root/sudo access (for `nvpmodel`, `tegrastats`, `jetson_clocks`)
- `bc` command (for temperature formatting in bash script)

## Usage

### 1. Run profiling on Jetson Orin

```bash
# Copy scripts to Jetson, then run as root:
sudo ./power_thermal_profile.sh

# Or with custom settings:
sudo JETSON_PROJECT_DIR=~/Q250-V3-Opti \
    WORKLOAD=both \
    DURATION_SECONDS=120 \
    ./power_thermal_profile.sh
```

What it does:
1. Sets MAXN power mode (`nvpmodel -m 0` + `jetson_clocks`)
2. Captures baseline thermal readings from `/sys/class/thermal`
3. Starts `tegrastats` logging (1-second interval) to `profiling/tegrastats_power_thermal.log`
4. Runs CUDA kernel + TensorRT inference benchmarks under thermal monitoring
5. Captures final thermal readings
6. Computes baseline-to-final thermal delta per zone
7. Outputs: `baseline_thermal.txt`, `final_thermal.txt`, `thermal_delta.txt`, `tegrastats_power_thermal.log`, `tegrastats_summary.txt`

### 2. Analyze results

```bash
python3 analyze_thermal.py \
    profiling/tegrastats_power_thermal.log \
    --baseline profiling/baseline_thermal.txt \
    --final profiling/final_thermal.txt \
    --output-dir profiling/
```

Produces: `profiling/thermal_analysis_report.txt` with CPU/GPU utilization, temperature sensor stats, and per-zone thermal delta.

## Output Example

```
=== Thermal Delta (Final - Baseline) ===
  cpu-therm: baseline=45.0°C → final=60.0°C → delta=+15.0°C (+15000 md)
  gpu-therm: baseline=50.0°C → final=65.0°C → delta=+15.0°C (+15000 md)
```

## Integration with Pipeline

The `stage_power_thermal()` function in `scripts/jetson_pipeline.sh` and `scripts/ssh_jetson_setup.sh` covers the same stages. These standalone scripts provide a more detailed, focused profiling run with explicit baseline/final delta reporting.

## Hardware Requirement

This task **must** run on physical Jetson Orin hardware. `nvpmodel`, `tegrastats`, and `/sys/class/thermal` are Jetson-specific and unavailable on x86/macOS hosts. The Jetson Orin at `jetson-orin.local` is not currently reachable from this environment — deploy these scripts to the target device when hardware access is available.