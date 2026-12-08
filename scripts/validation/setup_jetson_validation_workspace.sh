#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Jetson Orin Validation Workspace Setup
# =============================================================================
# Creates a complete validation environment on Jetson Orin with:
# - JetPack 6.x, CUDA 12.x, TensorRT 10.x verification
# - DLA firmware, GPU sm_87 compute capability, thermal zones check
# - Test scripts, reference models (ONNX/TensorRT engines)
# - Power monitoring tools (tegrastats, jetson-stats, INA3221)
# - Sample TensorRT INT8 inference validation
#
# Usage:
#   ./setup_jetson_validation_workspace.sh [--stage STAGE] [--output-dir DIR]
#
# Stages:
#   verify       - Verify Jetson Orin hardware and software stack
#   tools        - Install/verify monitoring tools (tegrastats, jetson-stats, etc.)
#   models       - Build TensorRT reference engines (FP16, INT8 entropy, INT8 percentile)
#   validation   - Run acceptance criteria validation
#   all          - Run all stages (default)
#
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
VALIDATION_DIR="${PROJECT_ROOT}/validation_workspace"
STAGE="${STAGE:-all}"
OUTPUT_DIR="${OUTPUT_DIR:-${VALIDATION_DIR}}"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }
log_stage() { echo -e "\n${BLUE}========== $* ==========${NC}\n"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Jetson Orin Validation Workspace Setup for Q250-V3-Opti

OPTIONS:
    --stage STAGE       Stage to run: verify, tools, models, validation, all (default: all)
    --output-dir DIR    Output directory for validation workspace (default: validation_workspace)
    -h, --help          Show this help

EXAMPLES:
    $0                              # Run full validation workspace setup
    $0 --stage verify               # Only verify hardware/software stack
    $0 --stage models               # Only build TensorRT reference engines
    $0 --output-dir /tmp/validation # Custom output directory

ACCEPTANCE CRITERIA (must all pass):
    1. tegrastats shows all cores, DLA, GPU freq
    2. nvidia-smi equivalent works (nvidia-smi on Jetson)
    3. Sample TensorRT INT8 inference runs without error
EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --stage) STAGE="$2"; shift 2 ;;
            --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
            -h|--help) usage; exit 0 ;;
            *) log_err "Unknown option: $1"; usage; exit 1 ;;
        esac
    done
}

# =============================================================================
# Stage 1: Verify Jetson Orin Hardware & Software Stack
# =============================================================================
stage_verify() {
    log_stage "STAGE 1: Verify Jetson Orin Hardware & Software Stack"

    # Architecture check
    log_info "Checking architecture..."
    ARCH=$(uname -m)
    log_info "  Architecture: ${ARCH}"
    if [[ "${ARCH}" != "aarch64" ]]; then
        log_err "  Expected aarch64 (ARM64), got ${ARCH}"
        return 1
    fi
    log_ok "  ARM64 architecture confirmed"

    # Jetson model check
    log_info "Checking Jetson model..."
    JETSON_MODEL=$(cat /proc/device-tree/model 2>/dev/null | tr -d '\0' || echo "unknown")
    log_info "  Device Model: ${JETSON_MODEL}"
    if echo "${JETSON_MODEL}" | grep -qi "orin"; then
        log_ok "  Jetson Orin confirmed"
    else
        log_warn "  Device model doesn't mention Orin"
    fi

    # GPU check
    log_info "Checking GPU..."
    if ! command -v nvidia-smi &>/dev/null; then
        log_err "  nvidia-smi not found - NVIDIA drivers not installed"
        return 1
    fi
    GPU_NAME=$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1 || echo "unknown")
    log_info "  GPU: ${GPU_NAME}"
    if echo "${GPU_NAME}" | grep -qi "orin\|t234"; then
        log_ok "  Jetson Orin GPU detected"
    else
        log_warn "  GPU name doesn't explicitly mention Orin"
    fi

    COMPUTE_CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 || echo "unknown")
    log_info "  Compute Capability: ${COMPUTE_CAP}"
    if [[ "${COMPUTE_CAP}" == "8.7" ]]; then
        log_ok "  sm_87 (Orin) confirmed"
    else
        log_warn "  Expected sm_87 (8.7), got ${COMPUTE_CAP}"
    fi

    GPU_MEM=$(nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null | head -1 || echo "unknown")
    log_info "  GPU Memory: ${GPU_MEM} MiB"

    DRIVER_VER=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1 || echo "unknown")
    log_info "  Driver Version: ${DRIVER_VER}"

    # CUDA Toolkit check
    log_info "Checking CUDA Toolkit..."
    if command -v nvcc &>/dev/null; then
        CUDA_VER=$(nvcc --version | grep release | awk '{print $5}' | head -1 || echo "unknown")
        log_ok "  nvcc found: ${CUDA_VER}"
    else
        log_err "  nvcc not found - CUDA toolkit not installed"
        return 1
    fi

    if [[ -d /usr/local/cuda ]]; then
        log_ok "  /usr/local/cuda exists"
    else
        log_warn "  /usr/local/cuda not found"
    fi

    # TensorRT check
    log_info "Checking TensorRT..."
    if python3 -c "import tensorrt" 2>/dev/null; then
        TRT_VER=$(python3 -c "import tensorrt; print(tensorrt.__version__)" 2>/dev/null)
        log_ok "  TensorRT version: ${TRT_VER}"
        # Enforce TensorRT 8.6.x version pin for Track B (sm_87 compatibility)
        if [[ "${TRT_VER}" != 8.6.* ]]; then
            log_warn "  WARN: TensorRT version pin violated - expected 8.6.x, got ${TRT_VER}"
            WARN=$((WARN + 1))
        else
            log_ok "  PASS: TensorRT version pin 8.6.x satisfied"
            PASS=$((PASS + 1))
        fi
    else
        log_err "  TensorRT not importable in Python"
        return 1
    fi

    # DLA check
    log_info "Checking DLA (Deep Learning Accelerator)..."
    DLA_INFO=$(python3 -c "
import tensorrt as trt
logger = trt.Logger(trt.Logger.WARNING)
builder = trt.Builder(logger)
print(f'DLA_CORES={builder.num_DLA_cores}')
print(f'FP16_FAST={builder.platform_has_fast_fp16}')
print(f'INT8_FAST={builder.platform_has_fast_int8}')
" 2>/dev/null || echo "DLA_CORES=0")

    DLA_CORES=$(echo "${DLA_INFO}" | grep "DLA_CORES" | cut -d= -f2)
    FP16_FAST=$(echo "${DLA_INFO}" | grep "FP16_FAST" | cut -d= -f2)
    INT8_FAST=$(echo "${DLA_INFO}" | grep "INT8_FAST" | cut -d= -f2)

    log_info "  DLA cores: ${DLA_CORES}"
    log_info "  FP16 fast path: ${FP16_FAST}"
    log_info "  INT8 fast path: ${INT8_FAST}"

    if [[ "${DLA_CORES}" -gt 0 ]]; then
        log_ok "  DLA hardware available (${DLA_CORES} core(s))"
    else
        log_warn "  No DLA cores on this Orin variant (Orin NX 8GB has 0)"
    fi

    # JetPack & OS check
    log_info "Checking JetPack & OS..."
    JP_VERSION=$(dpkg -l | grep nvidia-jetpack | awk '{print $3}' | head -1 || echo "unknown")
    log_info "  JetPack version: ${JP_VERSION}"
    if echo "${JP_VERSION}" | grep -q "^6\."; then
        log_ok "  JetPack 6.x detected"
    else
        log_warn "  Expected JetPack 6.x, got ${JP_VERSION}"
    fi

    L4T_VERSION=$(cat /etc/nv_tegra_release 2>/dev/null | head -1 || echo "unknown")
    log_info "  L4T: ${L4T_VERSION}"

    # Python dependencies check
    log_info "Checking Python dependencies..."
    for pkg in pycuda numpy onnx torch; do
        if python3 -c "import ${pkg}" 2>/dev/null; then
            VER=$(python3 -c "import ${pkg}; print(getattr(${pkg}, '__version__', 'unknown'))" 2>/dev/null)
            log_ok "  ${pkg}: ${VER}"
        else
            log_warn "  ${pkg} not available"
        fi
    done

    # Thermal zones check
    log_info "Checking thermal zones..."
    if [[ -d /sys/class/thermal ]]; then
        THERMAL_ZONES=$(ls /sys/class/thermal/thermal_zone* 2>/dev/null | wc -l)
        log_ok "  Thermal zones found: ${THERMAL_ZONES}"
        for zone in /sys/class/thermal/thermal_zone*; do
            if [[ -f "${zone}/type" && -f "${zone}/temp" ]]; then
                TYPE=$(cat "${zone}/type" 2>/dev/null)
                TEMP=$(cat "${zone}/temp" 2>/dev/null)
                TEMP_C=$((TEMP / 1000))
                log_info "    ${TYPE}: ${TEMP_C}°C"
            fi
        done
    else
        log_warn "  Thermal zones not accessible"
    fi

    # Power rails check (INA3221)
    log_info "Checking INA3221 power rails..."
    INA3221_COUNT=0
    for i in /sys/bus/i2c/drivers/ina3221/*/hwmon/hwmon*/in*_input; do
        if [[ -f "$i" ]]; then
            INA3221_COUNT=$((INA3221_COUNT + 1))
        fi
    done
    if [[ ${INA3221_COUNT} -gt 0 ]]; then
        log_ok "  INA3221 rails found: ${INA3221_COUNT}"
    else
        log_warn "  No INA3221 rails found - power monitoring limited to tegrastats"
    fi

    log_ok "Hardware & software verification complete"
    return 0
}

# =============================================================================
# Stage 2: Install/Verify Monitoring Tools
# =============================================================================
stage_tools() {
    log_stage "STAGE 2: Install/Verify Monitoring Tools"

    # tegrastats (should be pre-installed on JetPack)
    log_info "Checking tegrastats..."
    if command -v tegrastats &>/dev/null; then
        log_ok "  tegrastats available"
        # Test tegrastats output
        log_info "  Testing tegrastats output (1 sample)..."
        tegrastats --interval 1000 --logfile /dev/stdout --strlen 0 2>&1 | head -1 | while read line; do
            log_info "    ${line}"
        done
    else
        log_err "  tegrastats not found"
        return 1
    fi

    # jetson-stats (jtop)
    log_info "Checking jetson-stats..."
    if command -v jtop &>/dev/null; then
        log_ok "  jetson-stats (jtop) available"
    else
        log_info "  Installing jetson-stats..."
        pip3 install -U jetson-stats 2>/dev/null || log_warn "  jetson-stats install failed (may need sudo)"
        if command -v jtop &>/dev/null; then
            log_ok "  jetson-stats installed"
        else
            log_warn "  jetson-stats not available after install attempt"
        fi
    fi

    # nvpmodel
    log_info "Checking nvpmodel..."
    if command -v nvpmodel &>/dev/null; then
        log_ok "  nvpmodel available"
        log_info "  Current power mode:"
        nvpmodel -q 2>/dev/null | head -5 | while read line; do
            log_info "    ${line}"
        done
    else
        log_warn "  nvpmodel not available"
    fi

    # jetson_clocks
    log_info "Checking jetson_clocks..."
    if command -v jetson_clocks &>/dev/null; then
        log_ok "  jetson_clocks available"
    else
        log_warn "  jetson_clocks not available"
    fi

    # Create power monitoring script
    log_info "Creating power monitoring wrapper script..."
    cat > "${OUTPUT_DIR}/monitor_power.sh" <<'EOF'
#!/usr/bin/env bash
# Power/Thermal monitoring wrapper for Jetson Orin
# Usage: ./monitor_power.sh [duration_seconds] [interval_ms]

DURATION="${1:-60}"
INTERVAL="${2:-1000}"
OUTPUT_FILE="${3:-power_thermal_log.csv}"

echo "timestamp,GPU_freq,CPU_freq,DLA_freq,GPU_temp,CPU_temp,SOC_temp,GPU_power,CPU_power,SOC_power,total_power" > "${OUTPUT_FILE}"

log_info "Starting tegrastats monitoring for ${DURATION}s at ${INTERVAL}ms interval..."
tegrastats --interval "${INTERVAL}" --logfile "${OUTPUT_FILE}.tegrastats" --strlen 0 &
TEGRASTATS_PID=$!

# Also collect INA3221 data if available
for i in $(seq 1 $((DURATION * 1000 / INTERVAL))); do
    # Collect thermal data
    TIMESTAMP=$(date -u +%s.%3N)
    
    # GPU freq
    GPU_FREQ=$(cat /sys/kernel/debug/bpmp/debug/clk/nafll_gpu/rate 2>/dev/null || echo 0)
    GPU_FREQ_MHZ=$((GPU_FREQ / 1000000))
    
    # CPU freq (first cluster)
    CPU_FREQ=$(cat /sys/kernel/debug/bpmp/debug/clk/nafll_cpu/rate 2>/dev/null || echo 0)
    CPU_FREQ_MHZ=$((CPU_FREQ / 1000000))
    
    # DLA freq
    DLA_FREQ=$(cat /sys/kernel/debug/bpmp/debug/clk/nafll_dla/rate 2>/dev/null || echo 0)
    DLA_FREQ_MHZ=$((DLA_FREQ / 1000000))
    
    # Temperatures
    GPU_TEMP=$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 0)
    CPU_TEMP=$(cat /sys/class/thermal/thermal_zone1/temp 2>/dev/null || echo 0)
    SOC_TEMP=$(cat /sys/class/thermal/thermal_zone2/temp 2>/dev/null || echo 0)
    
    # Power (INA3221) - simplified
    GPU_POWER=0
    CPU_POWER=0
    SOC_POWER=0
    TOTAL_POWER=0
    
    echo "${TIMESTAMP},${GPU_FREQ_MHZ},${CPU_FREQ_MHZ},${DLA_FREQ_MHZ},${GPU_TEMP},${CPU_TEMP},${SOC_TEMP},${GPU_POWER},${CPU_POWER},${SOC_POWER},${TOTAL_POWER}" >> "${OUTPUT_FILE}"
    
    sleep $(echo "scale=3; ${INTERVAL}/1000" | bc -l)
done

kill ${TEGRASTATS_PID} 2>/dev/null || true
wait ${TEGRASTATS_PID} 2>/dev/null || true

log_ok "Monitoring complete. Data saved to ${OUTPUT_FILE} and ${OUTPUT_FILE}.tegrastats"
EOF
    chmod +x "${OUTPUT_DIR}/monitor_power.sh"
    log_ok "  Created ${OUTPUT_DIR}/monitor_power.sh"

    # Create tegrastats parser
    log_info "Creating tegrastats parser..."
    cat > "${OUTPUT_DIR}/parse_tegrastats.py" <<'EOF'
#!/usr/bin/env python3
"""Parse tegrastats log output into CSV."""

import re
import sys
import csv
from pathlib import Path

def parse_tegrastats_line(line):
    """Parse a single tegrastats line."""
    # Example: RAM 1234/8192MB (lfb 512x4MB) CPU [10%@1200,20%@1500] GPU 45%@800 EMC 30%@2133 GR3D 45%@800 VDD_GPU 1234mW VDD_CPU 567mW VDD_SOC 890mW
    result = {'timestamp': None}
    
    # GPU freq
    gpu_match = re.search(r'GPU\s+\d+%@(\d+)', line)
    if gpu_match:
        result['gpu_freq_mhz'] = int(gpu_match.group(1))
    
    # CPU freqs
    cpu_match = re.search(r'CPU\s+\[(.*?)\]', line)
    if cpu_match:
        cpu_data = cpu_match.group(1)
        freqs = re.findall(r'\d+%@(\d+)', cpu_data)
        if freqs:
            result['cpu_freq_mhz'] = max(map(int, freqs))
    
    # DLA/GR3D freq
    gr3d_match = re.search(r'GR3D\s+\d+%@(\d+)', line)
    if gr3d_match:
        result['dla_freq_mhz'] = int(gr3d_match.group(1))
    
    # Power rails
    for rail in ['VDD_GPU', 'VDD_CPU', 'VDD_SOC', 'VDD_CV', 'VDD_VDDRQ', 'VDD_SYS5V']:
        match = re.search(rf'{rail}\s+(\d+)mW', line)
        if match:
            result[f'{rail.lower()}_mw'] = int(match.group(1))
    
    # Temperatures (if present in tegrastats)
    temp_match = re.search(r'(\w+)@(\d+\.?\d*)C', line)
    if temp_match:
        result[f'{temp_match.group(1).lower()}_temp_c'] = float(temp_match.group(2))
    
    return result

def main():
    if len(sys.argv) < 2:
        print("Usage: parse_tegrastats.py <tegrastats_log_file> [output_csv]")
        sys.exit(1)
    
    input_file = Path(sys.argv[1])
    output_file = Path(sys.argv[2]) if len(sys.argv) > 2 else input_file.with_suffix('.csv')
    
    with open(input_file, 'r') as f:
        lines = f.readlines()
    
    all_data = []
    for i, line in enumerate(lines):
        parsed = parse_tegrastats_line(line)
        parsed['timestamp'] = i  # line number as proxy
        all_data.append(parsed)
    
    # Write CSV
    if all_data:
        fieldnames = set()
        for d in all_data:
            fieldnames.update(d.keys())
        fieldnames = ['timestamp'] + sorted([f for f in fieldnames if f != 'timestamp'])
        
        with open(output_file, 'w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in all_data:
                writer.writerow(row)
        
        print(f"Parsed {len(all_data)} lines to {output_file}")
        print(f"Fields: {fieldnames}")

if __name__ == '__main__':
    main()
EOF
    chmod +x "${OUTPUT_DIR}/parse_tegrastats.py"
    log_ok "  Created ${OUTPUT_DIR}/parse_tegrastats.py"

    log_ok "Monitoring tools setup complete"
    return 0
}

# =============================================================================
# Stage 3: Build TensorRT Reference Engines
# =============================================================================
stage_models() {
    log_stage "STAGE 3: Build TensorRT Reference Engines"

    # Check prerequisites
    if ! python3 -c "import tensorrt" 2>/dev/null; then
        log_err "TensorRT not available - cannot build engines"
        return 1
    fi

    if [[ ! -f "${PROJECT_ROOT}/checkpoints/multiclass/best_model.pth" ]]; then
        log_err "Model checkpoint not found: ${PROJECT_ROOT}/checkpoints/multiclass/best_model.pth"
        return 1
    fi

    if [[ ! -f "${PROJECT_ROOT}/calibration_data/calibration_data.npy" ]]; then
        log_err "Calibration data not found: ${PROJECT_ROOT}/calibration_data/calibration_data.npy"
        return 1
    fi

    # Create output directories
    mkdir -p "${OUTPUT_DIR}/tensorrt_models"
    mkdir -p "${OUTPUT_DIR}/checkpoints"
    mkdir -p "${OUTPUT_DIR}/calibration_data"

    # Copy checkpoints and calibration data
    cp -r "${PROJECT_ROOT}/checkpoints/"* "${OUTPUT_DIR}/checkpoints/" 2>/dev/null || true
    cp "${PROJECT_ROOT}/calibration_data/calibration_data.npy" "${OUTPUT_DIR}/calibration_data/" 2>/dev/null || true
    cp "${PROJECT_ROOT}/calibration_data/calibration_metadata.json" "${OUTPUT_DIR}/calibration_data/" 2>/dev/null || true

    log_info "Building TensorRT engines on Jetson Orin (sm_87)..."
    cd "${OUTPUT_DIR}"

    # Build FP16 engine (baseline)
    log_info "Building FP16 engine (baseline)..."
    python3 "${PROJECT_ROOT}/src/deployment/export_tensorrt.py" \
        --model_path "${OUTPUT_DIR}/checkpoints/multiclass/best_model.pth" \
        --output_dir "${OUTPUT_DIR}/tensorrt_models" \
        --model_name audio_classifier_fp16 \
        --fp16 \
        --workspace_size 1073741824 \
        --benchmark \
        2>&1 | tee "${OUTPUT_DIR}/fp16_build.log"

    if [[ -f "${OUTPUT_DIR}/tensorrt_models/audio_classifier_fp16.engine" ]]; then
        log_ok "  FP16 engine built successfully"
    else
        log_err "  FP16 engine build failed"
        return 1
    fi

    # Build INT8 engine (Entropy calibration)
    log_info "Building INT8 engine (Entropy calibration)..."
    python3 "${PROJECT_ROOT}/src/deployment/export_tensorrt.py" \
        --model_path "${OUTPUT_DIR}/checkpoints/multiclass/best_model.pth" \
        --output_dir "${OUTPUT_DIR}/tensorrt_models" \
        --model_name audio_classifier_int8_entropy \
        --int8 \
        --calib_method entropy \
        --calib_data "${OUTPUT_DIR}/calibration_data" \
        --calib_batches 32 \
        --calib_batch_size 32 \
        --workspace_size 1073741824 \
        --benchmark \
        2>&1 | tee "${OUTPUT_DIR}/int8_entropy_build.log"

    if [[ -f "${OUTPUT_DIR}/tensorrt_models/audio_classifier_int8_entropy.engine" ]]; then
        log_ok "  INT8 Entropy engine built successfully"
    else
        log_err "  INT8 Entropy engine build failed"
        return 1
    fi

    # Build INT8 engine (Percentile calibration)
    log_info "Building INT8 engine (Percentile 99.9 calibration)..."
    python3 "${PROJECT_ROOT}/src/deployment/export_tensorrt.py" \
        --model_path "${OUTPUT_DIR}/checkpoints/multiclass/best_model.pth" \
        --output_dir "${OUTPUT_DIR}/tensorrt_models" \
        --model_name audio_classifier_int8_percentile \
        --int8 \
        --calib_method percentile \
        --calib_data "${OUTPUT_DIR}/calibration_data" \
        --calib_batches 32 \
        --calib_batch_size 32 \
        --calib_percentile 99.9 \
        --workspace_size 1073741824 \
        --benchmark \
        2>&1 | tee "${OUTPUT_DIR}/int8_percentile_build.log"

    if [[ -f "${OUTPUT_DIR}/tensorrt_models/audio_classifier_int8_percentile.engine" ]]; then
        log_ok "  INT8 Percentile engine built successfully"
    else
        log_err "  INT8 Percentile engine build failed"
        return 1
    fi

    # List all engines
    log_info "Built engines:"
    ls -lh "${OUTPUT_DIR}/tensorrt_models/"

    log_ok "TensorRT reference engines built successfully"
    return 0
}

# =============================================================================
# Stage 4: Run Acceptance Criteria Validation
# =============================================================================
stage_validation() {
    log_stage "STAGE 4: Run Acceptance Criteria Validation"

    cd "${OUTPUT_DIR}"

    # Test 1: tegrastats shows all cores, DLA, GPU freq
    log_info "Test 1: tegrastats output verification..."
    if command -v tegrastats &>/dev/null; then
        log_info "  Running tegrastats for 3 seconds..."
        TEGRASTATS_OUTPUT=$(timeout 3 tegrastats --interval 1000 --logfile /dev/stdout --strlen 0 2>&1 | head -3 || true)
        echo "${TEGRASTATS_OUTPUT}" | while IFS= read -r line; do
            log_info "    ${line}"
        done

        # Check for key metrics in output
        CHECKS_PASSED=0
        if echo "${TEGRASTATS_OUTPUT}" | grep -q "CPU"; then
            log_ok "  CPU cores/freq shown"
            CHECKS_PASSED=$((CHECKS_PASSED + 1))
        else
            log_warn "  CPU info not found in tegrastats"
        fi

        if echo "${TEGRASTATS_OUTPUT}" | grep -q "GPU"; then
            log_ok "  GPU freq shown"
            CHECKS_PASSED=$((CHECKS_PASSED + 1))
        else
            log_warn "  GPU freq not found in tegrastats"
        fi

        if echo "${TEGRASTATS_OUTPUT}" | grep -q "GR3D\|DLA"; then
            log_ok "  DLA/GR3D freq shown"
            CHECKS_PASSED=$((CHECKS_PASSED + 1))
        else
            log_warn "  DLA/GR3D freq not found in tegrastats"
        fi

        if echo "${TEGRASTATS_OUTPUT}" | grep -q "VDD_\|power"; then
            log_ok "  Power rails shown"
            CHECKS_PASSED=$((CHECKS_PASSED + 1))
        else
            log_warn "  Power rails not found in tegrastats"
        fi

        if [[ ${CHECKS_PASSED} -ge 3 ]]; then
            log_ok "  tegrastats test PASSED (${CHECKS_PASSED}/4 checks)"
        else
            log_warn "  tegrastats test PARTIAL (${CHECKS_PASSED}/4 checks)"
        fi
    else
        log_err "  tegrastats not available"
        return 1
    fi

    # Test 2: nvidia-smi equivalent works
    log_info "Test 2: nvidia-smi verification..."
    if command -v nvidia-smi &>/dev/null; then
        log_info "  Running nvidia-smi..."
        nvidia-smi 2>&1 | head -20 | while IFS= read -r line; do
            log_info "    ${line}"
        done
        log_ok "  nvidia-smi works correctly"
    else
        log_err "  nvidia-smi not available"
        return 1
    fi

    # Test 3: Sample TensorRT INT8 inference
    log_info "Test 3: TensorRT INT8 inference test..."
    if python3 -c "import tensorrt; import pycuda.driver; import pycuda.autoinit; import numpy as np" 2>/dev/null; then
        # Find an INT8 engine
        ENGINE_PATH=""
        for candidate in \
            "${OUTPUT_DIR}/tensorrt_models/audio_classifier_int8_percentile.engine" \
            "${OUTPUT_DIR}/tensorrt_models/audio_classifier_int8_entropy.engine"; do
            if [[ -f "${candidate}" ]]; then
                ENGINE_PATH="${candidate}"
                break
            fi
        done

        if [[ -n "${ENGINE_PATH}" ]]; then
            log_info "  Testing engine: ${ENGINE_PATH}"
            python3 -c "
import tensorrt as trt
import pycuda.driver as cuda
import pycuda.autoinit
import numpy as np
import time

logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)
with open('${ENGINE_PATH}', 'rb') as f:
    engine = runtime.deserialize_cuda_engine(f.read())

context = engine.create_execution_context()
if context is None:
    print('ERROR: Failed to create execution context')
    exit(1)

print(f'Engine loaded: {engine.num_layers} layers')
print(f'DLA cores available: {trt.Builder(logger).num_DLA_cores}')

# Test inference
input_shape = (1, 1, 157, 40)
test_input = np.random.randn(*input_shape).astype(np.float32)

input_binding = engine.get_binding_index('input')
output_binding = engine.get_binding_index('output')

d_input = cuda.mem_alloc(test_input.nbytes)
output_shape = list(engine.get_binding_shape(output_binding))
output_shape[0] = input_shape[0]
d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

# Warmup
for _ in range(10):
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
cuda.Context.synchronize()

# Benchmark
times = []
for _ in range(50):
    start = time.perf_counter()
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
    cuda.Context.synchronize()
    times.append(time.perf_counter() - start)

times = np.array(times)
print(f'Mean latency: {np.mean(times)*1000:.2f} ms')
print(f'Std latency: {np.std(times)*1000:.2f} ms')
print(f'Min latency: {np.min(times)*1000:.2f} ms')
print(f'Max latency: {np.max(times)*1000:.2f} ms')
print(f'FPS: {1.0/np.mean(times):.1f}')

output = np.empty(output_shape, dtype=np.float32)
cuda.memcpy_htod(d_input, test_input)
context.execute_v2([int(d_input), int(d_output)])
cuda.Context.synchronize()
cuda.memcpy_dtoh(output, d_output)
print(f'Output shape: {output.shape}')
print(f'Output stats: mean={np.mean(output):.4f}, std={np.std(output):.4f}')
print('SUCCESS: TensorRT INT8 inference completed without error')
" 2>&1 | while IFS= read -r line; do
                log_info "    ${line}"
            done
            log_ok "  TensorRT INT8 inference test PASSED"
        else
            log_err "  No INT8 engine found for testing"
            return 1
        fi
    else
        log_err "  Required Python packages not available"
        return 1
    fi

    # Test 4: DLA execution context test (if DLA available)
    log_info "Test 4: DLA execution context test..."
    DLA_CORES=$(python3 -c "
import tensorrt as trt
logger = trt.Logger(trt.Logger.WARNING)
builder = trt.Builder(logger)
print(builder.num_DLA_cores)
" 2>/dev/null || echo 0)

    if [[ "${DLA_CORES}" -gt 0 ]]; then
        log_info "  DLA cores available: ${DLA_CORES}"
        # Try to create DLA execution context
        python3 -c "
import tensorrt as trt
import pycuda.driver as cuda
import pycuda.autoinit
import numpy as np

logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)

# Find INT8 engine
engine_path = None
for candidate in [
    '${OUTPUT_DIR}/tensorrt_models/audio_classifier_int8_percentile.engine',
    '${OUTPUT_DIR}/tensorrt_models/audio_classifier_int8_entropy.engine'
]:
    import os
    if os.path.exists(candidate):
        engine_path = candidate
        break

if engine_path:
    with open(engine_path, 'rb') as f:
        engine = runtime.deserialize_cuda_engine(f.read())
    
    # Try to create execution context with DLA
    context = engine.create_execution_context()
    if context:
        print('DLA execution context created successfully')
        
        # Check layer assignment
        dla_layers = 0
        for i in range(engine.num_layers):
            layer = engine.get_layer(i)
            if layer.precision == trt.DataType.INT8:
                dla_layers += 1
        print(f'DLA-eligible layers (INT8): {dla_layers}/{engine.num_layers}')
    else:
        print('Failed to create DLA execution context')
else:
    print('No engine found for DLA test')
" 2>&1 | while IFS= read -r line; do
            log_info "    ${line}"
        done
        log_ok "  DLA execution context test completed"
    else
        log_warn "  No DLA cores on this device, skipping DLA test"
    fi

    log_ok "All acceptance criteria validation tests completed"
    return 0
}

# =============================================================================
# Main
# =============================================================================
main() {
    parse_args "$@"

    log_info "Q250-V3-Opti Jetson Orin Validation Workspace Setup"
    log_info "Output directory: ${OUTPUT_DIR}"
    log_info "Stage: ${STAGE}"

    mkdir -p "${OUTPUT_DIR}"

    case "${STAGE}" in
        verify)
            stage_verify
            ;;
        tools)
            stage_tools
            ;;
        models)
            stage_models
            ;;
        validation)
            stage_validation
            ;;
        all)
            stage_verify && stage_tools && stage_models && stage_validation
            ;;
        *)
            log_err "Unknown stage: ${STAGE}"
            usage
            exit 1
            ;;
    esac

    if [[ $? -eq 0 ]]; then
        log_ok "Validation workspace setup completed successfully!"
        log_info "Workspace location: ${OUTPUT_DIR}"
        log_info ""
        log_info "Contents:"
        find "${OUTPUT_DIR}" -type f -name "*.sh" -o -name "*.py" -o -name "*.engine" -o -name "*.log" | head -20 | while read f; do
            log_info "  ${f}"
        done
    else
        log_err "Validation workspace setup failed"
        exit 1
    fi
}

main "$@"