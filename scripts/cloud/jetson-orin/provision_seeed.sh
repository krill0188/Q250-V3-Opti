#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Seeed Studio Cloud Jetson Orin Provisioning (Track B)
# Target Characteristic DoD: DLA, power/thermal, ARM64 native validation
# =============================================================================
set -euo pipefail

# --- Configuration -----------------------------------------------------------
DEVICE_NAME="${DEVICE_NAME:-q250-jetson-orin-seeed}"
DEVICE_TYPE="${DEVICE_TYPE:-jetson-orin}"   # Seeed Jetson Orin device type
REGION="${REGION:-us-east-1}"
DISK_SIZE_GB="${DISK_SIZE_GB:-100}"
SSH_KEY_NAME="${SSH_KEY_NAME:-q250-jetson-orin-key}"
SSH_KEY_FILE="${HOME}/.ssh/q250_jetson_orin_seeed_key.pem"
SEEED_API_BASE="${SEEED_API_BASE:-https://api.seeed.com/v1}"
DRY_RUN=false

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Provision Seeed Studio cloud Jetson Orin instance for Q250-V3-Opti
Track B Target Characteristic DoD validation.

OPTIONS:
    --device-name NAME    Device name (default: q250-jetson-orin-seeed)
    --device-type TYPE    Seeed device type (default: jetson-orin)
    --region REGION       Seeed region (default: us-east-1)
    --disk-size SIZE      Disk size in GB (default: 100)
    --ssh-key-name NAME   SSH key pair name (default: q250-jetson-orin-key)
    --dry-run             Validate config without provisioning
    -h, --help            Show this help

ENV VARS:
    SEEED_API_KEY         Seeed Studio API key (required)
    SEEED_API_BASE        API base URL (default: https://api.seeed.com/v1)
    DEVICE_NAME, DEVICE_TYPE, REGION, DISK_SIZE_GB, SSH_KEY_NAME

EXAMPLES:
    $0                                        # Provision with defaults
    $0 --dry-run                              # Validate only
    $0 --device-type jetson-orin-nx           # Jetson Orin NX variant

NOTES:
    - Seeed Studio is an NVIDIA Jetson ecosystem partner offering
      Jetson Orin hardware (Orin Nano, Orin NX, AGX Orin).
    - Cloud rental availability depends on Seeed's device cloud service.
    - Track B requires Jetson Orin (sm_87) for DLA, power/thermal,
      and ARM64 native validation.
EOF
}

# --- Argument parsing --------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --device-name) DEVICE_NAME="$2"; shift 2 ;;
        --device-type) DEVICE_TYPE="$2"; shift 2 ;;
        --region) REGION="$2"; shift 2 ;;
        --disk-size) DISK_SIZE_GB="$2"; shift 2 ;;
        --ssh-key-name) SSH_KEY_NAME="$2"; shift 2 ;;
        --dry-run) DRY_RUN=true; shift ;;
        -h|--help) usage; exit 0 ;;
        *) log_err "Unknown option: $1"; usage; exit 1 ;;
    esac
done

# --- Pre-flight checks -------------------------------------------------------
log_info "Q250-V3-Opti Seeed Studio Jetson Orin Provisioning (Track B)"
log_info "Device name: ${DEVICE_NAME}"
log_info "Device type: ${DEVICE_TYPE}"
log_info "Region: ${REGION}"
log_info "Disk size: ${DISK_SIZE_GB} GB"
log_info "Dry run: ${DRY_RUN}"

# Check Seeed API key
if [[ -z "${SEEED_API_KEY:-}" ]]; then
    log_err "SEEED_API_KEY environment variable not set."
    log_err "  Get your API key from Seeed Studio developer portal."
    log_err "  Then: export SEEED_API_KEY=<your_key>"
    exit 1
fi
log_ok "SEEED_API_KEY is set"

# Check required tools
for tool in curl jq base64; do
    if ! command -v "${tool}" &>/dev/null; then
        log_err "${tool} not found. Install it first."
        exit 1
    fi
done
log_ok "Required tools available"

# --- Fetch available devices -------------------------------------------------
log_info "Fetching available Seeed Studio Jetson Orin devices..."
DEVICES_JSON=$(curl -s -H "Authorization: Bearer ***" \
    "${SEEED_API_BASE}/devices" 2>/dev/null || echo "{}")

if [[ "${DEVICES_JSON}" == "{}" ]]; then
    log_err "Failed to fetch devices from Seeed Studio API"
    log_err "  Verify your SEEED_API_KEY and network connectivity"
    exit 1
fi

# Check if the requested device type is available
TYPE_AVAILABLE=$(echo "${DEVICES_JSON}" | jq -r --arg t "${DEVICE_TYPE}" \
    '.data[] | select(.type == $t) | .type' 2>/dev/null || echo "")

if [[ -z "${TYPE_AVAILABLE}" ]]; then
    log_warn "Device type '${DEVICE_TYPE}' not found in Seeed Studio catalog"
    log_info "Available device types:"
    echo "${DEVICES_JSON}" | jq -r '.data[] | .type' 2>/dev/null || true
    log_warn "Jetson Orin cloud rental availability varies by region."
fi

# --- Create or import SSH key pair -------------------------------------------
if [[ ! -f "${SSH_KEY_FILE}" ]]; then
    log_info "Creating SSH key pair: ${SSH_KEY_NAME}"
    mkdir -p "$(dirname "${SSH_KEY_FILE}")"
    ssh-keygen -t ed25519 -f "${SSH_KEY_FILE}" -N "" -C "q250-jetson-orin-seeed"
    chmod 600 "${SSH_KEY_FILE}"
    log_ok "SSH key pair created: ${SSH_KEY_FILE}"
else
    log_ok "SSH key already exists: ${SSH_KEY_FILE}"
fi

SSH_PUBLIC_KEY=$(cat "${SSH_KEY_FILE}.pub")

# --- Dry run validation ------------------------------------------------------
if [[ "${DRY_RUN}" == true ]]; then
    log_info "=== DRY RUN - Configuration validated ==="
    log_info "Device name: ${DEVICE_NAME}"
    log_info "Device type: ${DEVICE_TYPE}"
    log_info "Region: ${REGION}"
    log_info "Disk size: ${DISK_SIZE_GB} GB"
    log_info "SSH key: ${SSH_KEY_FILE}"
    log_info "SSH public key: ${SSH_PUBLIC_KEY}"
    log_info "User data: scripts/cloud/jetson-orin/user_data_jetson_orin.sh"
    log_info "Would provision Seeed Studio Jetson Orin device now."
    exit 0
fi

# --- Provision device --------------------------------------------------------
log_info "Provisioning Seeed Studio Jetson Orin device..."

# Read user data script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER_DATA_FILE="${SCRIPT_DIR}/user_data_jetson_orin.sh"
if [[ ! -f "${USER_DATA_FILE}" ]]; then
    log_err "User data script not found: ${USER_DATA_FILE}"
    exit 1
fi
USER_DATA_B64=$(base64 -w0 < "${USER_DATA_FILE}")

# Seeed Studio API: create device
# Note: Exact API format may vary - adjust based on Seeed Studio API docs
RESPONSE_JSON=$(curl -s -X POST "${SEEED_API_BASE}/devices" \
    -H "Authorization: Bearer ***" \
    -H "Content-Type: application/json" \
    -d "{
        \"name\": \"${DEVICE_NAME}\",
        \"device_type\": \"${DEVICE_TYPE}\",
        \"region\": \"${REGION}\",
        \"disk_size_gb\": ${DISK_SIZE_GB},
        \"ssh_public_key\": \"${SSH_PUBLIC_KEY}\",
        \"user_data\": \"${USER_DATA_B64}\"
    }" 2>/dev/null || echo "{}")

DEVICE_ID=$(echo "${RESPONSE_JSON}" | jq -r '.data.id // empty' 2>/dev/null || echo "")

if [[ -z "${DEVICE_ID}" ]]; then
    log_err "Failed to provision Seeed Studio device"
    log_err "  API response: ${RESPONSE_JSON}"
    exit 1
fi

log_info "Device requested: ${DEVICE_ID}"

# --- Wait for device to be ready ---------------------------------------------
log_info "Waiting for device to be active (may take 3-5 minutes)..."
DEVICE_IP=""
for i in $(seq 1 30); do
    DEVICE_JSON=$(curl -s -H "Authorization: Bearer ***" \
        "${SEEED_API_BASE}/devices/${DEVICE_ID}" 2>/dev/null || echo "{}")
    STATUS=$(echo "${DEVICE_JSON}" | jq -r '.data.status // "unknown"' 2>/dev/null || echo "unknown")
    DEVICE_IP=$(echo "${DEVICE_JSON}" | jq -r '.data.ip_address // empty' 2>/dev/null || echo "")

    if [[ "${STATUS}" == "active" || "${STATUS}" == "running" ]]; then
        log_ok "Device is active: ${DEVICE_ID}"
        break
    fi

    if [[ $i -eq 30 ]]; then
        log_err "Device not active after 30 attempts (status: ${STATUS})"
        exit 1
    fi
    sleep 10
done

log_info "Device IP: ${DEVICE_IP}"

# --- Wait for SSH readiness --------------------------------------------------
log_info "Waiting for SSH to be ready (cloud-init may take 3-5 minutes)..."
for i in $(seq 1 30); do
    if ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 \
        -i "${SSH_KEY_FILE}" ubuntu@"${DEVICE_IP}" "echo 'SSH ready'" &>/dev/null; then
        log_ok "SSH is ready on ${DEVICE_IP}"
        break
    fi
    if [[ $i -eq 30 ]]; then
        log_err "SSH not ready after 30 attempts"
        exit 1
    fi
    sleep 10
done

# --- Summary -----------------------------------------------------------------
echo ""
echo "============================================================="
echo "  Seeed Studio Jetson Orin Device Provisioned (Track B)"
echo "============================================================="
echo "  Device ID:     ${DEVICE_ID}"
echo "  Device Type:   ${DEVICE_TYPE}"
echo "  Region:        ${REGION}"
echo "  IP Address:    ${DEVICE_IP}"
echo "  SSH:           ssh -i ${SSH_KEY_FILE} ubuntu@${DEVICE_IP}"
echo ""
echo "  Next steps:"
echo "  1. SSH in: ssh -i ${SSH_KEY_FILE} ubuntu@${DEVICE_IP}"
echo "  2. Verify Jetson Orin: nvidia-smi && uname -m (expect aarch64)"
echo "  3. Run Target Characteristic DoD:"
echo "     ./scripts/cloud/jetson-orin/validate_target_characteristic_dod.sh"
echo "============================================================="

# Save instance info for downstream tasks
cat > "/tmp/q250_jetson_orin_seeed_info.sh" <<EOF
export Q250_JETSON_ORIN_PROVIDER="seeed"
export Q250_JETSON_ORIN_DEVICE_ID="${DEVICE_ID}"
export Q250_JETSON_ORIN_DEVICE_NAME="${DEVICE_NAME}"
export Q250_JETSON_ORIN_PUBLIC_IP="${DEVICE_IP}"
export Q250_JETSON_ORIN_KEY_FILE="${SSH_KEY_FILE}"
export Q250_JETSON_ORIN_REGION="${REGION}"
export Q250_JETSON_ORIN_DEVICE_TYPE="${DEVICE_TYPE}"
EOF
log_ok "Instance info saved to /tmp/q250_jetson_orin_seeed_info.sh"
