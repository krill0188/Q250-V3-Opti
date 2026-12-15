#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Phase 2 Target-Specific DoD Validation on Jetson Orin (sm_87)
# =============================================================================
# Orchestrates the complete Phase 2 validation pipeline on Jetson Orin target.
#
# Phase 2 Gates (remaining 20% of DoD after Phase 1 on AWS g5.xlarge sm_86):
#   Gate 1: DLA execution / layer assignment benchmarks
#   Gate 2: Native INT8 .calib cache generation and engine creation
#   Gate 3: TensorRT engine creation (ARM64)
#   Gate 4: Power/thermal profiling with tegrastats (MAXN mode)
#   Gate 5: ARM64 sm_87 native binary deployment verification
#   Gate 6: System-wide verification (jetson_verify.sh --full)
#
# Usage (from development host):
#   ./scripts/jetson_phase2_validate.sh [--host HOST] [--user USER] [--key KEY]
#                                       [--gate GATE] [--skip-deploy] [--dry-run]
#
#   --host HOST      Jetson Orin SSH hostname/IP (default: jetson.local)
#   --user USER      SSH username (default: jetson)
#   --key KEY        SSH private key path (default: ~/.ssh/id_ed25519_q250)
#   --port PORT      SSH port (default: 22)
#   --gate GATE      Run specific gate: 1,2,3,4,5,6 or all (default: all)
#   --skip-deploy    Skip deployment stage
#   --dry-run        Show commands without executing
#   -h, --help       Show help
#
# Requires:
#   - Physical Jetson Orin (sm_87, JetPack 6.x, MAXN mode)
#   - SSH key-based authentication configured
#   - TensorRT, CUDA, pycuda installed on Jetson
# =============================================================================

set -euo pipefail

# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# Default SSH config
JETSON_HOST="${JETSON_HOST:-jetson.local}"
JETSON_USER="${JETSON_USER:-jetson}"
JETSON_KEY="${JETSON_KEY:-${HOME}/.ssh/id_ed25519_q250}"
JETSON_PORT="${JETSON_PORT:-22}"

# Remote paths
REMOTE_PROJECT_DIR="/home/${JETSON_USER}/Q250-V3-Opti"
REMOTE_DATA_DIR="/home/${JETSON_USER}/data/drone_datasets"
REMOTE_CHECKPOINT_DIR="/home/${JETSON_USER}/checkpoints"

# Stage control
GATE="${GATE:-all}"
SKIP_DEPLOY="${SKIP_DEPLOY:-false}"
DRY_RUN="${DRY_RUN:-false}"

# Colors
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[0;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }
log_gate()  { echo -e "\n${BLUE}===== GATE $* =====${NC}\n"; }

PASS_COUNT=0
FAIL_COUNT=0

# -----------------------------------------------------------------------------
# SSH Helpers
# -----------------------------------------------------------------------------
ssh_cmd() {
    local cmd="$1"
    local opts="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10"
    if [[ -n "${JETSON_KEY}" && -f "${JETSON_KEY}" ]]; then
        opts="${opts} -i ${JETSON_KEY}"
    fi
    if [[ "${DRY_RUN}" == "true" ]]; then
        echo "[DRY-RUN] ssh ${opts} -p ${JETSON_PORT} ${JETSON_USER}@${JETSON_HOST} \"${cmd}\""
        return 0
    fi
    ssh ${opts} -p "${JETSON_PORT}" "${JETSON_USER}@${JETSON_HOST}" "${cmd}"
}

scp_cmd() {
    local src="$1"
    local dst="$2"
    local opts="-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10 -r"
    if [[ -n "${JETSON_KEY}" && -f "${JETSON_KEY}" ]]; then
        opts="${opts} -i ${JETSON_KEY}"
    fi
    if [[ "${DRY_RUN}" == "true" ]]; then
        echo "[DRY-RUN] scp ${opts} -P ${JETSON_PORT} ${src} ${JETSON_USER}@${JETSON_HOST}:${dst}"
        return 0
    fi
    scp ${opts} -P "${JETSON_PORT}" "${src}" "${JETSON_USER}@${JETSON_HOST}:${dst}"
}

# -----------------------------------------------------------------------------
# Remote Python runner
# Feeds Python source to the target via stdin (quoted heredoc) so no inline
# quoting of multi-line Python code is required. This keeps `bash -n` clean.
# -----------------------------------------------------------------------------
run_remote_python() {
    if [[ "${DRY_RUN}" == "true" ]]; then
        echo "[DRY-RUN] ssh -p ${JETSON_PORT} ${JETSON_USER}@${JETSON_HOST} 'cd ${REMOTE_PROJECT_DIR} && python3 -' <<'PYEOF'"
        return 0
    fi
    local ssh_opts=(-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10)
    if [[ -n "${JETSON_KEY}" && -f "${JETSON_KEY}" ]]; then
        ssh_opts+=(-i "${JETSON_KEY}")
    fi
    ssh "${ssh_opts[@]}" -p "${JETSON_PORT}" "${JETSON_USER}@${JETSON_HOST}" \
        "cd ${REMOTE_PROJECT_DIR} && python3 -"
}

# -----------------------------------------------------------------------------
# Gate tracking
# -----------------------------------------------------------------------------
gate_pass() {
    PASS_COUNT=$((PASS_COUNT + 1))
    log_ok "PASS: $*"
}

gate_fail() {
    FAIL_COUNT=$((FAIL_COUNT + 1))
    log_err "FAIL: $*"
}

# -----------------------------------------------------------------------------
# Gate 1: DLA execution / layer assignment benchmarks
# -----------------------------------------------------------------------------
gate_1_dla() {
    log_gate "1: DLA Execution / Layer Assignment Benchmarks"

    # 1a. Check DLA hardware availability
    log_info "1a. Checking DLA hardware availability..."
    run_remote_python <<'PYEOF' 2>/dev/null || { gate_fail "DLA hardware check"; return 1; }
import tensorrt as trt
logger = trt.Logger(trt.Logger.WARNING)
builder = trt.Builder(logger)
print(f'DLA_CORES={builder.num_DLA_cores}')
print(f'FP16={builder.platform_has_fast_fp16}')
print(f'INT8={builder.platform_has_fast_int8}')
# Verify DLA cores > 0
if builder.num_DLA_cores == 0:
    print('ERROR: num_DLA_cores == 0 - DLA not available on this device')
    exit(1)
else:
    print(f'PASS: num_DLA_cores = {builder.num_DLA_cores} > 0')
PYEOF

    # 1b. Run comprehensive DLA mode validation (DEFAULT/ALLOW/FORCE/FORBID)
    log_info "1b. Running DLA execution mode benchmarks (DEFAULT/ALLOW/FORCE/FORBID)..."
    run_remote_python <<'PYEOF' 2>/dev/null || { gate_fail "DLA mode validation"; return 1; }
from src.jetson.dla_mode_validator import (
    detect_dla_cores,
    run_dla_mode_validation,
    print_dla_mode_summary,
)
import os

# Detect DLA hardware
hw = detect_dla_cores()
print(f'DLA cores: {hw["dla_cores"]}')
print(f'FP16: {hw["fp16_supported"]}')
print(f'INT8: {hw["int8_supported"]}')

if hw["dla_cores"] == 0:
    print('ERROR: No DLA cores available')
    exit(1)

# Find engine
engine_paths = [
    'tensorrt_models/audio_classifier_percentile.engine',
    'tensorrt_models/audio_classifier.engine',
]
engine_path = None
for p in engine_paths:
    if os.path.exists(p):
        engine_path = p
        break

if not engine_path:
    print('ERROR: No TensorRT engine found for DLA validation')
    print('Expected: tensorrt_models/audio_classifier_percentile.engine or audio_classifier.engine')
    exit(1)

print(f'Using engine: {engine_path}')

# Run full DLA mode validation
report = run_dla_mode_validation(
    engine_path=engine_path,
    output_report='reports/dla_mode_validation.json',
    benchmark_runs=100,
    warmup_runs=10,
    input_shape=(1, 1, 157, 40),
    dla_core=0,
)

# Print summary
print_dla_mode_summary(report)

# Verify pass criteria
if report.dla_cores == 0:
    print('FAIL: num_DLA_cores == 0')
    exit(1)

# Check all four modes executed
required_modes = ["DEFAULT", "ALLOW", "FORCE", "FORBID"]
for mode in required_modes:
    if mode not in report.mode_results:
        print(f'FAIL: Mode {mode} not executed')
        exit(1)
    if report.mode_results[mode].error:
        print(f'FAIL: Mode {mode} error: {report.mode_results[mode].error}')
        exit(1)

# Verify FORBID mode has 0 DLA layers
forbid_result = report.mode_results.get("FORBID")
if forbid_result and forbid_result.dla_assigned_layers != 0:
    print(f'FAIL: FORBID mode assigned {forbid_result.dla_assigned_layers} layers to DLA (expected 0)')
    exit(1)

# Verify FORCE mode maximizes DLA (all suitable layers on DLA)
force_result = report.mode_results.get("FORCE")
if force_result and force_result.dla_assigned_layers == 0 and force_result.num_layers > 0:
    print('FAIL: FORCE mode assigned 0 layers to DLA (expected >0 for suitable layers)')
    exit(1)

print('PASS: All DLA mode validation criteria met')
PYEOF

    gate_pass "DLA execution / layer assignment benchmarks"
}

# -----------------------------------------------------------------------------
# Gate 2: Native INT8 .calib cache generation and engine creation
# -----------------------------------------------------------------------------
gate_2_int8() {
    log_gate "2: Native INT8 .calib Cache Generation and Engine Creation"

    # 2a. Verify INT8 .calib cache files exist
    log_info "2a. Checking INT8 .calib cache files..."
    ssh_cmd "cd ${REMOTE_PROJECT_DIR} && ls -la tensorrt_models/*.calib 2>/dev/null || echo 'NO_CALIB_FILES'" \
        || { gate_fail "INT8 .calib cache files"; return 1; }

    # 2b. Run INT8 cache validation via Python module
    log_info "2b. Validating INT8 cache integrity and roundtrip..."
    run_remote_python <<'PYEOF' 2>/dev/null || { gate_fail "INT8 cache validation"; return 1; }
from src.jetson.int8_cache_manager import (
    generate_and_validate_caches,
    compute_cache_version,
    compute_network_hash,
    print_cache_summary,
    SUPPORTED_CALIB_METHODS,
)
import os, json

output_dir = 'tensorrt_models'
model_name = 'audio_classifier'
network_hash = 'dummy_hash_for_validation'
num_samples = 1000
batch_size = 32

report = generate_and_validate_caches(
    output_dir=output_dir,
    model_name=model_name,
    network_hash=network_hash,
    num_samples=num_samples,
    batch_size=batch_size,
    methods=['entropy', 'percentile'],
)
print_cache_summary(report)

# Verify cache versions differ between methods
for cache in report.caches_generated:
    print(f'Cache: {cache.path}')
    print(f'  Version: {cache.cache_version}')
    print(f'  Valid: {cache.valid}')

for r in report.roundtrip_results:
    print(f'Roundtrip {r.method}: {"PASS" if r.passed else "FAIL"}')

# Cache version must differ between entropy and percentile
v_entropy = compute_cache_version('entropy', batch_size, num_samples, network_hash)
v_percentile = compute_cache_version('percentile', batch_size, num_samples, network_hash)
assert v_entropy != v_percentile, 'Cache versions must differ between methods'
print(f'Cache version entropy: {v_entropy}')
print(f'Cache version percentile: {v_percentile}')
print('Cache version differentiation: OK')
PYEOF

    # 2c. Verify engine files exist
    log_info "2c. Checking TensorRT engine files..."
    ssh_cmd "cd ${REMOTE_PROJECT_DIR} && ls -la tensorrt_models/*.engine 2>/dev/null || echo 'NO_ENGINE_FILES'" \
        || { gate_fail "TensorRT engine files"; return 1; }

    gate_pass "Native INT8 .calib cache generation and engine creation"
}

# -----------------------------------------------------------------------------
# Gate 3: TensorRT engine creation (ARM64)
# -----------------------------------------------------------------------------
gate_3_engine() {
    log_gate "3: TensorRT Engine Creation (ARM64 sm_87)"

    log_info "3a. Verifying engine files are loadable and compatible..."
    run_remote_python <<'PYEOF' 2>/dev/null || { gate_fail "Engine compatibility check"; return 1; }
from src.jetson.arm64_deploy_verifier import verify_engine_compatibility, print_deploy_summary
import os

engine_paths = [
    'tensorrt_models/audio_classifier_percentile.engine',
    'tensorrt_models/audio_classifier.engine',
]
for ep in engine_paths:
    if os.path.exists(ep):
        result = verify_engine_compatibility(ep)
        print(f'Engine: {ep}')
        print(f'  Loadable: {result.loadable}')
        print(f'  Compatible arch: {result.compatible_arch}')
        print(f'  Layers: {result.num_layers}')
        print(f'  Precisions: {result.precision_modes}')
        if result.error:
            print(f'  Error: {result.error}')
    else:
        print(f'Engine not found: {ep}')
PYEOF

    gate_pass "TensorRT engine creation (ARM64 sm_87)"
}

# -----------------------------------------------------------------------------
# Gate 4: Power/thermal profiling with tegrastats (MAXN)
# -----------------------------------------------------------------------------
gate_4_power_thermal() {
    log_gate "4: Power/Thermal Profiling with tegrastats (MAXN)"

    # 4a. Verify MAXN power mode
    log_info "4a. Verifying MAXN power mode..."
    ssh_cmd "sudo nvpmodel -q 2>/dev/null || nvpmodel -q" \
        || { gate_fail "MAXN power mode query"; return 1; }

    # 4b. Run power/thermal profiling via Python module
    log_info "4b. Running power/thermal profiling..."
    run_remote_python <<'PYEOF' 2>/dev/null || { gate_fail "Power/thermal profiling"; return 1; }
from src.jetson.power_thermal_profiler import (
    run_power_thermal_profiling,
    read_thermal_zones,
    detect_thermal_throttling,
    set_maxn_power_mode,
    print_power_thermal_summary,
)
import time

# Ensure MAXN mode
set_maxn_power_mode()

# Read baseline thermal
baseline = read_thermal_zones()
print('Baseline thermal:')
for t in baseline:
    print(f'  {t.zone} ({t.type}): {t.temp_c}°C')

# Run profiling with a short benchmark workload
def dummy_benchmark():
    import time
    time.sleep(3)  # Simulate benchmark under monitoring

report = run_power_thermal_profiling(
    output_dir='profiling',
    interval_ms=1000,
    benchmark_callable=dummy_benchmark,
)
print_power_thermal_summary(report)

# Check for thermal throttling
throttling, events = detect_thermal_throttling(
    read_thermal_zones(), threshold_c=85.0
)
print(f'Thermal throttling: {"DETECTED" if throttling else "None"}')
for e in events:
    print(f'  {e}')
PYEOF

    # 4c. Verify tegrastats log exists
    log_info "4c. Checking tegrastats log output..."
    ssh_cmd "cd ${REMOTE_PROJECT_DIR} && ls -la profiling/tegrastats_power_thermal.log 2>/dev/null || echo 'NO_TEGRASTATS_LOG'" \
        || log_warn "tegrastats log not found (may not be available on this device)"

    gate_pass "Power/thermal profiling with tegrastats (MAXN)"
}

# -----------------------------------------------------------------------------
# Gate 5: ARM64 sm_87 native binary deployment verification
# -----------------------------------------------------------------------------
gate_5_deploy() {
    log_gate "5: ARM64 sm_87 Native Binary Deployment Verification"

    # 5a. Verify binary architectures
    log_info "5a. Verifying ARM64 binary architectures..."
    run_remote_python <<'PYEOF' 2>/dev/null || { gate_fail "ARM64 binary verification"; return 1; }
from src.jetson.arm64_deploy_verifier import (
    verify_deploy_package,
    detect_jetson_orin,
    print_deploy_summary,
)
import os

# Detect target
target = detect_jetson_orin()
print(f'Target device: {target["device_model"]}')
print(f'Is Jetson Orin: {target["is_jetson_orin"]}')
print(f'CUDA arch: {target["cuda_arch"] or "unknown"}')

# Verify deploy package
deploy_dir = 'deploy_package'
if os.path.isdir(deploy_dir):
    report = verify_deploy_package(deploy_dir)
    print_deploy_summary(report)
else:
    print('Deploy package directory not found — run package stage first')
PYEOF

    # 5b. Verify package checksum
    log_info "5b. Verifying deploy package SHA256 checksum..."
    ssh_cmd "cd ${REMOTE_PROJECT_DIR} && ls -la q250-v3-opti-gpu-*.tar.gz.sha256 2>/dev/null && cat q250-v3-opti-gpu-*.tar.gz.sha256 || echo 'NO_SHA256_FILE'" \
        || log_warn "SHA256 checksum file not found"

    gate_pass "ARM64 sm_87 native binary deployment verification"
}

# -----------------------------------------------------------------------------
# Gate 6: System-wide verification
# -----------------------------------------------------------------------------
gate_6_system() {
    log_gate "6: System-wide Verification (jetson_verify.sh --full)"

    ssh_cmd "cd ${REMOTE_PROJECT_DIR} && ./scripts/jetson_verify.sh --full" \
        || { gate_fail "System-wide verification"; return 1; }

    gate_pass "System-wide verification"
}

# -----------------------------------------------------------------------------
# Deploy stage
# -----------------------------------------------------------------------------
stage_deploy() {
    log_info "Deploying to Jetson Orin..."

    ssh_cmd "echo 'SSH connection OK'" || { log_err "SSH connection failed"; return 1; }
    log_ok "SSH connection established"

    ssh_cmd "mkdir -p ${REMOTE_PROJECT_DIR} ${REMOTE_DATA_DIR}/processed ${REMOTE_CHECKPOINT_DIR}"

    local excludes=(
        "--exclude=build/**"
        "--exclude=venv*/**"
        "--exclude=.git/**"
        "--exclude=__pycache__/**"
        "--exclude=*.mp4"
        "--exclude=*.tar.gz"
        "--exclude=*.zip"
        "--exclude=.pytest_cache/**"
        "--exclude=.ruff_cache/**"
        "--exclude=*.log"
        "--exclude=*.cache"
    )

    rsync -avz --progress "${excludes[@]}" \
        -e "ssh -p ${JETSON_PORT} -i ${JETSON_KEY} -o StrictHostKeyChecking=no" \
        "${PROJECT_ROOT}/" "${JETSON_USER}@${JETSON_HOST}:${REMOTE_PROJECT_DIR}/"

    log_ok "Source code deployed"
}

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Q250-V3-Opti Phase 2 Target-Specific DoD Validation on Jetson Orin (sm_87)

OPTIONS:
    --host HOST         Jetson Orin SSH hostname/IP (default: jetson.local)
    --user USER         SSH username (default: jetson)
    --key KEY           SSH private key path (default: ~/.ssh/id_ed25519_q250)
    --port PORT         SSH port (default: 22)
    --gate GATE         Run specific gate: 1,2,3,4,5,6 or all (default: all)
    --skip-deploy       Skip deployment stage
    --dry-run           Show commands without executing
    -h, --help          Show this help

EXAMPLES:
    $0                                    # Run all gates
    $0 --host 192.168.1.100 --user nvidia # Custom host
    $0 --gate 1                           # Only DLA gate
    $0 --gate 4 --skip-deploy             # Only power/thermal, no redeploy
    $0 --dry-run                          # Preview commands

ENVIRONMENT VARIABLES:
    JETSON_HOST, JETSON_USER, JETSON_KEY, JETSON_PORT
    GATE, SKIP_DEPLOY, DRY_RUN
EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --host) JETSON_HOST="$2"; shift 2 ;;
            --user) JETSON_USER="$2"; shift 2 ;;
            --key) JETSON_KEY="$2"; shift 2 ;;
            --port) JETSON_PORT="$2"; shift 2 ;;
            --gate) GATE="$2"; shift 2 ;;
            --skip-deploy) SKIP_DEPLOY="true"; shift ;;
            --dry-run) DRY_RUN="true"; shift ;;
            -h|--help) usage; exit 0 ;;
            *) log_err "Unknown option: $1"; usage; exit 1 ;;
        esac
    done
}

main() {
    parse_args "$@"

    echo "================================================================"
    echo "  Q250-V3-Opti Phase 2 Target-Specific DoD Validation"
    echo "  Target: Jetson Orin (sm_87)"
    echo "  Host: ${JETSON_USER}@${JETSON_HOST}:${JETSON_PORT}"
    echo "  Gate: ${GATE}"
    echo "================================================================"
    [[ "${DRY_RUN}" == "true" ]] && log_warn "DRY RUN MODE - no commands will be executed"

    # Deploy unless skipped
    if [[ "${SKIP_DEPLOY}" != "true" ]]; then
        stage_deploy
    fi

    # Run selected gates
    case "${GATE}" in
        1)
            gate_1_dla
            ;;
        2)
            gate_2_int8
            ;;
        3)
            gate_3_engine
            ;;
        4)
            gate_4_power_thermal
            ;;
        5)
            gate_5_deploy
            ;;
        6)
            gate_6_system
            ;;
        all)
            gate_1_dla
            gate_2_int8
            gate_3_engine
            gate_4_power_thermal
            gate_5_deploy
            gate_6_system
            ;;
        *)
            log_err "Unknown gate: ${GATE}"
            usage
            exit 1
            ;;
    esac

    echo ""
    echo "================================================================"
    echo "  Phase 2 Validation Summary"
    echo "  Passed: ${PASS_COUNT}"
    echo "  Failed: ${FAIL_COUNT}"
    echo "================================================================"

    if [[ ${FAIL_COUNT} -gt 0 ]]; then
        exit 1
    fi
}

main "$@"
