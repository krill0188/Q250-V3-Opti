#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Power/Thermal Profiling for Jetson Orin (MAXN mode)
# =============================================================================
# Action item 5/8: Run power/thermal profiling - MAXN mode, tegrastats logging,
# baseline/final thermal delta
#
# This script runs ON the Jetson Orin device. It:
#   1. Sets MAXN power mode (nvpmodel -m 0 + jetson_clocks)
#   2. Captures baseline thermal readings from /sys/class/thermal
#   3. Starts tegrastats logging to profiling/tegrastats_power_thermal.log
#   4. Runs CUDA/TensorRT workloads under thermal monitoring
#   5. Stops tegrastats, captures final thermal readings
#   6. Computes baseline-to-final thermal delta per zone
#
# Usage (on Jetson):
#   sudo ./power_thermal_profile.sh [--workload <cuda|tensorrt|both>] [--duration-seconds N]
#
# Environment:
#   JETSON_PROJECT_DIR   Project directory on Jetson (default: ~/Q250-V3-Opti)
#   PROFILING_DIR        Output directory (default: $JETSON_PROJECT_DIR/profiling)
# =============================================================================

set -euo pipefail

# --- Configuration -----------------------------------------------------------
JETSON_PROJECT_DIR="${JETSON_PROJECT_DIR:-${HOME}/Q250-V3-Opti}"
PROFILING_DIR="${PROFILING_DIR:-${JETSON_PROJECT_DIR}/profiling}"
WORKLOAD="${WORKLOAD:-both}"
DURATION_SECONDS="${DURATION_SECONDS:-60}"
TEGRASTATS_INTERVAL_MS="${TEGRASTATS_INTERVAL_MS:-1000}"

# Colors
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC} $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC} $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC} $*" >&2; }

# --- Helpers -----------------------------------------------------------------
require_root() {
    if [[ "${EUID}" -ne 0 ]]; then
        log_err "This script must be run as root (sudo) for nvpmodel/tegrastats/jetson_clocks"
        exit 1
    fi
}

check_jetson_tools() {
    local missing=0
    for tool in nvpmodel tegrastats; do
        if ! command -v "${tool}" >/dev/null 2>&1; then
            log_err "${tool} not found — this script must run on a Jetson Orin with JetPack"
            missing=1
        fi
    done
    if [[ ${missing} -ne 0 ]]; then
        exit 1
    fi
    # jetson_clocks is optional but recommended
    if ! command -v jetson_clocks >/dev/null 2>&1; then
        log_warn "jetson_clocks not found — MAXN frequency locking may be limited"
    fi
}

read_thermal_zones() {
    # Outputs lines: <zone_type> <temp_millidegrees>
    if [[ ! -d /sys/class/thermal ]]; then
        log_warn "No /sys/class/thermal directory — thermal readings unavailable"
        return 0
    fi
    for zone in /sys/class/thermal/thermal_zone*; do
        [[ -f "${zone}/temp" ]] || continue
        [[ -f "${zone}/type" ]] || continue
        local type temp
        type=$(cat "${zone}/type" 2>/dev/null || echo "unknown")
        temp=$(cat "${zone}/temp" 2>/dev/null || echo "0")
        echo "${type} ${temp}"
    done
}

format_temp() {
    local millideg="$1"
    if [[ "${millideg}" =~ ^[0-9]+$ ]]; then
        echo "scale=1; ${millideg} / 1000" | bc 2>/dev/null || echo "$((millideg / 1000)).$(( (millideg % 1000) / 100 ))°C"
    else
        echo "N/A"
    fi
}

# --- Stage 1: Set MAXN power mode -------------------------------------------
set_maxn_mode() {
    log_info "Setting MAXN power mode on Jetson Orin..."

    # Query current mode
    log_info "Current power mode:"
    nvpmodel -q 2>/dev/null || log_warn "Could not query current power mode"

    # Set MAXN (mode 0 = MAXN on Jetson Orin)
    log_info "Applying nvpmodel -m 0 (MAXN)..."
    sudo nvpmodel -m 0 2>/dev/null || nvpmodel -m 0 \
        || { log_err "Failed to set MAXN power mode"; return 1; }

    # Lock clocks to max
    if command -v jetson_clocks >/dev/null 2>&1; then
        log_info "Locking clocks with jetson_clocks..."
        sudo jetson_clocks 2>/dev/null || jetson_clocks \
            || { log_warn "jetson_clocks failed — continuing with nvpmodel only"; }
    fi

    # Verify mode
    log_info "Verified power mode:"
    nvpmodel -q 2>/dev/null || log_warn "Could not verify power mode"
    log_ok "MAXN power mode active"
}

# --- Stage 2: Capture baseline thermal --------------------------------------
capture_baseline() {
    local outfile="$1"
    log_info "Capturing baseline thermal readings..."
    echo "=== Baseline thermal readings ===" > "${outfile}"
    echo "Timestamp: $(date -u '+%Y-%m-%d %H:%M:%S UTC')" >> "${outfile}"
    echo "" >> "${outfile}"

    local zones_found=0
    while IFS=' ' read -r type temp; do
        [[ -z "${type}" ]] && continue
        local temp_c
        temp_c=$(format_temp "${temp}")
        echo "  ${type}: ${temp_c}°C (${temp} millidegrees)" >> "${outfile}"
        zones_found=1
    done < <(read_thermal_zones)

    if [[ ${zones_found} -eq 0 ]]; then
        echo "  No thermal zones available" >> "${outfile}"
    fi

    echo "" >> "${outfile}"
    log_ok "Baseline thermal captured to ${outfile}"
}

# --- Stage 3: Run tegrastats monitoring -------------------------------------
start_tegrastats() {
    local logfile="$1"
    log_info "Starting tegrastats monitoring (interval=${TEGRASTATS_INTERVAL_MS}ms)..."
    mkdir -p "$(dirname "${logfile}")"
    # --strlen 0 avoids truncating long lines
    sudo tegrastats --interval "${TEGRASTATS_INTERVAL_MS}" \
        --logfile "${logfile}" --strlen 0 &
    local tegra_pid=$!
    echo "${tegra_pid}" > "${logfile}.pid"
    sleep 2
    log_info "tegrastats started (PID: ${tegra_pid}, logging to ${logfile})"
}

stop_tegrastats() {
    local pidfile="$1"
    local logfile="$2"
    if [[ -f "${pidfile}" ]]; then
        local pid
        pid=$(cat "${pidfile}")
        log_info "Stopping tegrastats (PID: ${pid})..."
        sudo kill "${pid}" 2>/dev/null || sudo pkill -f tegrastats 2>/dev/null || true
        sleep 1
        rm -f "${pidfile}"
    else
        sudo pkill -f tegrastats 2>/dev/null || true
    fi
    log_ok "tegrastats stopped. Log: ${logfile}"
}

# --- Stage 4: Run workload under thermal monitoring -------------------------
run_cuda_workload() {
    local build_dir="${JETSON_PROJECT_DIR}/build"
    log_info "Running CUDA kernel benchmarks under thermal monitoring..."

    if [[ ! -d "${build_dir}" ]]; then
        log_warn "Build directory not found: ${build_dir} — skipping CUDA workload"
        return 0
    fi

    cd "${build_dir}"
    python3 -c "
import time
import sys
sys.path.insert(0, '..')
from src.cuda.trajectory_bindings import get_trajectory_backend

backend, name = get_trajectory_backend()
print(f'CUDA workload - Backend: {name}')

benchmarks = [
    ('Geometric Dive', lambda: backend.geometric_dive((0,0,100), 50, 45, 25, 30, 60, 50)),
    ('Spiral Dive', lambda: backend.spiral_dive((0,0,100), 50, 25, 10, 50)),
    ('Sine Dive', lambda: backend.sine_dive((0,0,100), 50, 25, 5, 50)),
    ('Jink', lambda: backend.jink((0,0,100), 20, 25, 30, 45, 50)),
]

for bname, func in benchmarks:
    for _ in range(10): func()
    start = time.perf_counter()
    for _ in range(1000):
        func()
    elapsed = (time.perf_counter() - start) / 1000 * 1000
    print(f'{bname}: {elapsed:.3f} ms avg (1000 runs)')
" 2>&1 | tee -a "${PROFILING_DIR}/workload_cuda.log" || log_warn "CUDA workload had issues"
}

run_tensorrt_workload() {
    local tensorrt_dir="${JETSON_PROJECT_DIR}/tensorrt_models"
    log_info "Running TensorRT inference benchmarks under thermal monitoring..."

    if [[ ! -d "${tensorrt_dir}" ]]; then
        log_warn "TensorRT models directory not found: ${tensorrt_dir} — skipping TensorRT workload"
        return 0
    fi

    for engine_name in audio_classifier_percentile.engine audio_classifier.engine; do
        ENGINE="${tensorrt_dir}/${engine_name}"
        if [[ ! -f "${ENGINE}" ]]; then
            log_warn "Engine not found: ${ENGINE} — skipping"
            continue
        fi

        log_info "Benchmarking ${engine_name} under thermal monitoring..."
        python3 -c "
import os, numpy as np, tensorrt as trt, pycuda.driver as cuda, time

engine_path = '${ENGINE}'
logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)
with open(engine_path, 'rb') as f:
    engine = runtime.deserialize_cuda_engine(f.read())
context = engine.create_execution_context()
input_shape = (1, 1, 157, 40)
test_input = np.random.randn(*input_shape).astype(np.float32)
input_binding = engine.get_binding_index('input')
output_binding = engine.get_binding_index('output')
d_input = cuda.mem_alloc(test_input.nbytes)
output_shape = list(engine.get_binding_shape(output_binding))
output_shape[0] = input_shape[0]
d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

for _ in range(10):
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
cuda.Context.synchronize()

times = []
for _ in range(100):
    start = time.perf_counter()
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
    cuda.Context.synchronize()
    times.append(time.perf_counter() - start)

times = np.array(times)
name = os.path.basename(engine_path).replace('.engine', '')
print(f'{name}: mean={np.mean(times)*1000:.2f}ms, min={np.min(times)*1000:.2f}ms, max={np.max(times)*1000:.2f}ms, FPS={1.0/np.mean(times):.1f}')
" 2>&1 | tee -a "${PROFILING_DIR}/workload_tensorrt.log" || log_warn "TensorRT workload for ${engine_name} had issues"
    done
}

# --- Stage 5: Capture final thermal + compute delta -------------------------
capture_final_and_delta() {
    local baseline_file="$1"
    local final_file="$2"
    local delta_file="$3"

    log_info "Capturing final thermal readings..."
    echo "=== Final thermal readings ===" > "${final_file}"
    echo "Timestamp: $(date -u '+%Y-%m-%d %H:%M:%S UTC')" >> "${final_file}"
    echo "" >> "${final_file}"

    # Read current thermal into associative array
    declare -A final_temps
    local zones_found=0
    while IFS=' ' read -r type temp; do
        [[ -z "${type}" ]] && continue
        final_temps["${type}"]="${temp}"
        zones_found=1
    done < <(read_thermal_zones)

    if [[ ${zones_found} -eq 0 ]]; then
        echo "  No thermal zones available" >> "${final_file}"
    fi

    # Compute delta by comparing baseline vs final
    log_info "Computing baseline-to-final thermal delta..."
    echo "=== Thermal Delta (Final - Baseline) ===" > "${delta_file}"
    echo "Baseline: ${baseline_file}" >> "${delta_file}"
    echo "Final:    ${final_file}" >> "${delta_file}"
    echo "Timestamp: $(date -u '+%Y-%m-%d %H:%M:%S UTC')" >> "${delta_file}"
    echo "" >> "${delta_file}"

    local any_delta=0
    while IFS=' ' read -r type temp; do
        [[ -z "${type}" ]] && continue
        local temp_c delta_c delta_md
        temp_c=$(format_temp "${temp}")

        # Find baseline for this zone
        local baseline_temp=""
        while IFS=' ' read -r btype btemp; do
            [[ -z "${btype}" ]] && continue
            if [[ "${btype}" == "${type}" ]]; then
                baseline_temp="${btemp}"
                break
            fi
        done < <(read_thermal_zones)

        if [[ -n "${baseline_temp}" && "${baseline_temp}" =~ ^[0-9]+$ && "${temp}" =~ ^[0-9]+$ ]]; then
            delta_md=$((temp - baseline_temp))
            delta_c=$(format_temp "${delta_md}")
            local sign="+"
            [[ ${delta_md} -lt 0 ]] && sign=""
            echo "  ${type}: baseline=$(format_temp "${baseline_temp}")°C → final=${temp_c}°C → delta=${sign}${delta_c}°C (${delta_md} millidegrees)" >> "${delta_file}"
            any_delta=1
        else
            echo "  ${type}: ${temp_c}°C (no baseline for comparison)" >> "${delta_file}"
        fi
    done < <(read_thermal_zones)

    if [[ ${any_delta} -eq 0 ]]; then
        echo "  No comparable baseline/final thermal pairs available" >> "${delta_file}"
    fi

    echo "" >> "${delta_file}"
    log_ok "Thermal delta saved to ${delta_file}"
}

# --- Stage 6: Summarize tegrastats log --------------------------------------
summarize_tegrastats() {
    local logfile="$1"
    local summary_file="$2"

    if [[ ! -f "${logfile}" ]]; then
        log_warn "tegrastats log not found: ${logfile} — skipping summary"
        return 0
    fi

    log_info "Summarizing tegrastats log..."
    echo "=== tegrastats Power/Thermal Summary ===" > "${summary_file}"
    echo "Log file: ${logfile}" >> "${summary_file}"
    echo "Generated: $(date -u '+%Y-%m-%d %H:%M:%S UTC')" >> "${summary_file}"
    echo "" >> "${summary_file}"

    # Extract temperature readings (CPU, GPU, etc.)
    # tegrastats format: RAM usage, SWAP, CPU grids, GR3D freq, PLL, temps, etc.
    # Look for lines containing temperature data (typically "T" followed by values)
    grep -oP 'T\d+:\d+' "${logfile}" 2>/dev/null | sort -t: -k1 -u | head -20 >> "${summary_file}" 2>/dev/null || true

    echo "" >> "${summary_file}"
    echo "Peak values (approximate from log):" >> "${summary_file}"
    # Try to extract max temperatures
    grep -oP 'CPU \d+%@\d+MHz|GR3D \d+%@\d+MHz|AV CPU \d+%' "${logfile}" 2>/dev/null | sort | uniq -c | sort -rn | head -10 >> "${summary_file}" 2>/dev/null || true

    log_ok "tegrastats summary saved to ${summary_file}"
}

# --- Main -------------------------------------------------------------------
main() {
    echo "============================================================"
    echo " Q250-V3-Opti Power/Thermal Profiling (Jetson Orin MAXN)"
    echo "============================================================"
    echo " Project: ${JETSON_PROJECT_DIR}"
    echo " Profiling: ${PROFILING_DIR}"
    echo " Workload: ${WORKLOAD}"
    echo " Duration: ${DURATION_SECONDS}s"
    echo ""

    require_root
    check_jetson_tools

    mkdir -p "${PROFILING_DIR}"

    local baseline_file="${PROFILING_DIR}/baseline_thermal.txt"
    local final_file="${PROFILING_DIR}/final_thermal.txt"
    local delta_file="${PROFILING_DIR}/thermal_delta.txt"
    local tegra_log="${PROFILING_DIR}/tegrastats_power_thermal.log"
    local tegra_summary="${PROFILING_DIR}/tegrastats_summary.txt"

    # Stage 1: MAXN mode
    set_maxn_mode || exit 1

    # Stage 2: Baseline thermal
    capture_baseline "${baseline_file}"

    # Stage 3: Start tegrastats
    start_tegrastats "${tegra_log}"

    # Stage 4: Run workloads under monitoring
    if [[ "${WORKLOAD}" == "cuda" || "${WORKLOAD}" == "both" ]]; then
        run_cuda_workload
    fi
    if [[ "${WORKLOAD}" == "tensorrt" || "${WORKLOAD}" == "both" ]]; then
        run_tensorrt_workload
    fi

    # Wait for remaining duration if specified
    if [[ "${DURATION_SECONDS}" -gt 0 ]]; then
        log_info "Monitoring for ${DURATION_SECONDS} seconds..."
        sleep "${DURATION_SECONDS}"
    fi

    # Stage 5: Stop tegrastats
    stop_tegrastats "${tegra_log}.pid" "${tegra_log}"

    # Stage 6: Final thermal + delta
    capture_final_and_delta "${baseline_file}" "${final_file}" "${delta_file}"

    # Stage 7: Summarize tegrastats
    summarize_tegrastats "${tegra_log}" "${tegra_summary}"

    echo ""
    echo "============================================================"
    echo " Profiling complete. Results in: ${PROFILING_DIR}"
    echo "============================================================"
    echo "  Baseline:  ${baseline_file}"
    echo "  Final:     ${final_file}"
    echo "  Delta:     ${delta_file}"
    echo "  tegrastats: ${tegra_log}"
    echo "  Summary:   ${tegra_summary}"
    echo ""

    # Print delta summary to stdout
    if [[ -f "${delta_file}" ]]; then
        cat "${delta_file}"
    fi
}

main "$@"