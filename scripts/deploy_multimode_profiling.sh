#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Deploy Multi-Mode Power/Thermal Profiling to Jetson Orin
# =============================================================================
# Copies multi-mode profiling script to Jetson and runs 30+ minute profiling
# across ALL nvpmodel modes (MAXN, 15W, 30W).
#
# Usage (on host):
#   ./deploy_multimode_profiling.sh [--host HOST] [--user USER] [--key KEY] [--duration SECONDS] [--modes "MAXN 15W 30W"]
#
# Environment:
#   JETSON_HOST         Jetson hostname/IP (default: jetson-orin.local)
#   JETSON_USER         SSH username (default: jetson)
#   JETSON_PORT         SSH port (default: 22)
#   JETSON_KEY          SSH private key (default: ~/.ssh/id_ed25519_q250)
#   JETSON_PROJECT_DIR  Remote project directory (default: ~/Q250-V3-Opti)
#   DURATION            Profiling duration per mode in seconds (default: 1800 = 30 min)
#   WORKLOAD            Workload type: cuda, tensorrt, both (default: both)
#   MODES               Modes to test (default: "MAXN 15W 30W")
# =============================================================================

set -euo pipefail

# --- Configuration -----------------------------------------------------------
JETSON_HOST="${JETSON_HOST:-jetson-orin.local}"
JETSON_USER="${JETSON_USER:-jetson}"
JETSON_PORT="${JETSON_PORT:-22}"
JETSON_KEY="${JETSON_KEY:-${HOME}/.ssh/id_ed25519_q250}"
JETSON_PROJECT_DIR="${JETSON_PROJECT_DIR:-/home/${JETSON_USER}/Q250-V3-Opti}"
DURATION="${DURATION:-1800}"  # 30 minutes per mode
WORKLOAD="${WORKLOAD:-both}"
MODES="${MODES:-MAXN 15W 30W}"

# Colors
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; CYAN='\033[0;36m'; NC='\033[0m'

log_info() { echo -e "${BLUE}[INFO]${NC} $*"; }
log_ok()   { echo -e "${GREEN}[OK]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()  { echo -e "${RED}[ERR]${NC} $*" >&2; }
log_mode() { echo -e "${CYAN}[MODE]${NC} $*"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Deploy and run multi-mode power/thermal profiling on Jetson Orin.
Tests ALL nvpmodel modes (MAXN, 15W, 30W) with sustained workloads.

OPTIONS:
    --host HOST         Jetson hostname/IP (default: jetson-orin.local)
    --user USER         SSH username (default: jetson)
    --port PORT         SSH port (default: 22)
    --key PATH          SSH private key (default: ~/.ssh/id_ed25519_q250)
    --project-dir DIR   Remote project directory (default: ~/Q250-V3-Opti)
    --duration SECONDS  Profiling duration PER MODE in seconds (default: 1800 = 30 min)
    --workload TYPE     Workload: cuda, tensorrt, both (default: both)
    --modes "LIST"      Modes to test, space-separated (default: "MAXN 15W 30W")
    -h, --help          Show this help

EXAMPLES:
    $0                                    # Run all modes, 30 min each (~90 min total)
    $0 --duration 600                     # 10 min per mode for quick test
    $0 --host 192.168.1.100 --user nvidia # Custom host/user
    $0 --workload tensorrt                # TensorRT only
    $0 --modes "MAXN 15W"                 # Test only MAXN and 15W modes

NOTE: Total runtime = duration × number of modes. Default = 30min × 3 = 90 minutes.
EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --host) JETSON_HOST="$2"; shift 2 ;;
            --user) JETSON_USER="$2"; shift 2 ;;
            --port) JETSON_PORT="$2"; shift 2 ;;
            --key) JETSON_KEY="$2"; shift 2 ;;
            --project-dir) JETSON_PROJECT_DIR="$2"; shift 2 ;;
            --duration) DURATION="$2"; shift 2 ;;
            --workload) WORKLOAD="$2"; shift 2 ;;
            --modes) MODES="$2"; shift 2 ;;
            -h|--help) usage; exit 0 ;;
            *) log_err "Unknown option: $1"; usage; exit 1 ;;
        esac
    done
}

# SSH/SCP helpers
ssh_cmd() {
    ssh -i "${JETSON_KEY}" -p "${JETSON_PORT}" -o StrictHostKeyChecking=no -o ConnectTimeout=10 "${JETSON_USER}@${JETSON_HOST}" "$@"
}

scp_to() {
    scp -i "${JETSON_KEY}" -P "${JETSON_PORT}" -o StrictHostKeyChecking=no -o ConnectTimeout=10 "$1" "${JETSON_USER}@${JETSON_HOST}:$2"
}

main() {
    parse_args "$@"

    echo "============================================================"
    echo " Q250-V3-Opti Multi-Mode Power/Thermal Profiling Deployment"
    echo "============================================================"
    echo " Host: ${JETSON_HOST}"
    echo " User: ${JETSON_USER}"
    echo " Project: ${JETSON_PROJECT_DIR}"
    echo " Duration per mode: ${DURATION}s ($((DURATION/60)) min)"
    echo " Workload: ${WORKLOAD}"
    echo " Modes: ${MODES}"
    echo " Total estimated time: $((DURATION/60 * $(echo $MODES | wc -w))) minutes"
    echo ""

    # Check SSH key
    if [[ ! -f "${JETSON_KEY}" ]]; then
        log_err "SSH key not found: ${JETSON_KEY}"
        log_err "Run: ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_q250 -C 'q250-jetson'"
        log_err "Then: ssh-copy-id -i ~/.ssh/id_ed25519_q250.pub ${JETSON_USER}@${JETSON_HOST}"
        exit 1
    fi

    # Test connection
    log_info "Testing SSH connection..."
    if ! ssh_cmd "echo 'SSH OK'" 2>/dev/null; then
        log_err "Cannot connect to ${JETSON_USER}@${JETSON_HOST}:${JETSON_PORT}"
        exit 1
    fi
    log_ok "SSH connection verified"

    # Check if project exists on Jetson
    log_info "Checking remote project directory..."
    if ! ssh_cmd "test -d ${JETSON_PROJECT_DIR} && echo 'EXISTS'" 2>/dev/null | grep -q EXISTS; then
        log_warn "Project directory not found on Jetson: ${JETSON_PROJECT_DIR}"
        log_info "Deploying project from local..."

        # Create project directory
        ssh_cmd "mkdir -p ${JETSON_PROJECT_DIR}"

        # Copy profiling scripts
        LOCAL_DIR="$(dirname "$0")"
        for script in power_thermal_profiling_multimode.py requirements_profiling.txt; do
            LOCAL_SCRIPT="${LOCAL_DIR}/${script}"
            if [[ -f "${LOCAL_SCRIPT}" ]]; then
                scp_to "${LOCAL_SCRIPT}" "${JETSON_PROJECT_DIR}/profiling/"
                log_ok "Deployed: ${script}"
            else
                log_err "Local script not found: ${LOCAL_SCRIPT}"
                exit 1
            fi
        done
    else
        log_ok "Project directory exists on Jetson"
    fi

    # Install dependencies on Jetson
    log_info "Installing Python dependencies on Jetson..."
    ssh_cmd "pip3 install pandas matplotlib --quiet" || log_warn "pip install had issues (may already be installed)"

    # Run multi-mode profiling on Jetson
    log_info "Starting multi-mode power/thermal profiling on Jetson Orin..."
    log_info "This will run for ${DURATION} seconds PER MODE ($(echo $MODES | wc -w) modes = $((DURATION/60 * $(echo $MODES | wc -w))) minutes total)..."
    log_info "Monitor progress in another terminal with: tail -f ${JETSON_PROJECT_DIR}/profiling/mode_*/tegrastats_*.log"
    echo ""

    # Build mode argument string
    MODE_ARGS=""
    for mode in ${MODES}; do
        MODE_ARGS="${MODE_ARGS} --modes ${mode}"
    done

    # Run with sudo on Jetson (must be interactive for sudo)
    ssh_cmd -t "cd ${JETSON_PROJECT_DIR} && sudo python3 profiling/power_thermal_profiling_multimode.py \
        --duration ${DURATION} \
        --workload ${WORKLOAD} \
        --project-dir ${JETSON_PROJECT_DIR} \
        --output-dir ${JETSON_PROJECT_DIR}/profiling \
        ${MODE_ARGS}" 2>&1 | tee /tmp/multimode_profiling_output.log

    EXIT_CODE=${PIPESTATUS[0]}

    if [[ ${EXIT_CODE} -eq 0 ]]; then
        log_ok "Multi-mode profiling completed successfully!"
    else
        log_err "Multi-mode profiling failed with exit code ${EXIT_CODE}"
    fi

    # Download results
    log_info "Downloading profiling results..."
    LOCAL_RESULTS_DIR="${HOME}/Q250-V3-Opti/multimode_profiling_results_$(date +%Y%m%d_%H%M%S)"
    mkdir -p "${LOCAL_RESULTS_DIR}"

    # Use rsync for efficient download
    rsync -avz -e "ssh -i ${JETSON_KEY} -p ${JETSON_PORT} -o StrictHostKeyChecking=no" \
        "${JETSON_USER}@${JETSON_HOST}:${JETSON_PROJECT_DIR}/profiling/" \
        "${LOCAL_RESULTS_DIR}/" 2>/dev/null || {
        log_warn "rsync failed, trying scp..."
        scp -r -i "${JETSON_KEY}" -P "${JETSON_PORT}" -o StrictHostKeyChecking=no \
            "${JETSON_USER}@${JETSON_HOST}:${JETSON_PROJECT_DIR}/profiling/*" \
            "${LOCAL_RESULTS_DIR}/" 2>/dev/null || log_err "Failed to download results"
    }

    log_ok "Results downloaded to: ${LOCAL_RESULTS_DIR}"

    # Show summary
    if [[ -f "${LOCAL_RESULTS_DIR}/multimode_profiling_report.md" ]]; then
        echo ""
        echo "============================================================"
        echo " MULTI-MODE PROFILING REPORT SUMMARY"
        echo "============================================================"
        head -80 "${LOCAL_RESULTS_DIR}/multimode_profiling_report.md"
        echo ""
        echo "Full report: ${LOCAL_RESULTS_DIR}/multimode_profiling_report.md"
        echo "Plots: ${LOCAL_RESULTS_DIR}/plots/"
        echo "JSON summary: ${LOCAL_RESULTS_DIR}/multimode_profiling_summary.json"
    fi

    exit ${EXIT_CODE}
}

main "$@"
