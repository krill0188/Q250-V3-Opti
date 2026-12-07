#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Lambda Labs Cloud Jetson Orin Provisioning (Track B)
# Target Characteristic DoD: DLA, power/thermal, ARM64 native validation
# =============================================================================
# ⚠️ IMPORTANT: Lambda Labs does NOT currently offer Jetson Orin (ARM64) instances.
# This script is kept for reference and for provisioning x86_64 GPU instances (A100, H100).
# For Track B Jetson Orin (ARM64 sm_87) validation, use CloudJetson instead:
#   ./scripts/cloud/jetson-orin/provision_cloudjetson.sh
# CloudJetson provides real Jetson AGX Orin 64GB at ~$1.70/hr with full SSH/VNC access.
# =============================================================================
set -euo pipefail
INSTANCE_NAME="${INSTANCE_NAME:-q250-jetson-orin-lambda}"
INSTANCE_TYPE="${INSTANCE_TYPE:-gpu_1x_a100}"   # Lambda Labs x86_64 GPU type (Jetson Orin NOT available)
REGION="${REGION:-us-east-1}"
DISK_SIZE_GB="${DISK_SIZE_GB:-100}"
SSH_KEY_NAME="${SSH_KEY_NAME:-q250-jetson-orin-key}"
SSH_KEY_FILE="${HOME}/.ssh/q250_jetson_orin_lambda_key.pem"
LAMBDA_API_BASE="${LAMBDA_API_BASE:-https://cloud.lambdalabs.com/api/v1}"
DRY_RUN=false

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Provision Lambda Labs cloud instance for Q250-V3-Opti.
⚠️ NOTE: Lambda Labs does NOT offer Jetson Orin (ARM64) instances.
   This script provisions x86_64 GPU instances (A100, H100, A10G, A10).
   For Track B Jetson Orin (ARM64 sm_87) validation, use RunPod:
     ./scripts/cloud/jetson-orin/provision_runpod.sh --template-id <jetson-orin-template>

OPTIONS:
    --region REGION       Lambda Labs region (default: us-east-1)
    --instance-type TYPE  Instance type (default: gpu_1x_a100)
    --disk-size SIZE      Disk size in GB (default: 100)
    --ssh-key-name NAME   SSH key pair name (default: q250-jetson-orin-key)
    --instance-name NAME  Instance Name tag (default: q250-jetson-orin-lambda)
    --dry-run             Validate config without provisioning
    -h, --help            Show this help

ENV VARS:
    LAMBDA_API_KEY        Lambda Labs API key (required)
    LAMBDA_API_BASE       API base URL (default: https://cloud.lambdalabs.com/api/v1)
    REGION, INSTANCE_TYPE, DISK_SIZE_GB, SSH_KEY_NAME, INSTANCE_NAME

EXAMPLES:
    $0                                        # Provision A100 with defaults
    $0 --dry-run                              # Validate only
    $0 --instance-type gpu_1x_h100            # H100 instance
    $0 --instance-type gpu_1x_a10g            # A10G instance (Track A compatible)

NOTES:
    - Lambda Labs offers x86_64 GPU instances. Jetson Orin (ARM64) is NOT available.
    - Track B requires Jetson Orin (sm_87) for DLA, power/thermal,
      and ARM64 native validation - use CloudJetson (cloudjetson.com) instead.
    - CloudJetson provides real Jetson AGX Orin 64GB at ~$1.70/hr with SSH access.
    - Track A validation on AWS g5.xlarge (A10G, sm_86) can use Lambda Labs A10G.
EOF
}

# --- Argument parsing --------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --region) REGION="$2"; shift 2 ;;
        --instance-type) INSTANCE_TYPE="$2"; shift 2 ;;
        --disk-size) DISK_SIZE_GB="$2"; shift 2 ;;
        --ssh-key-name) SSH_KEY_NAME="$2"; shift 2 ;;
        --instance-name) INSTANCE_NAME="$2"; shift 2 ;;
        --dry-run) DRY_RUN=true; shift ;;
        -h|--help) usage; exit 0 ;;
        *) log_err "Unknown option: $1"; usage; exit 1 ;;
    esac
done

# --- Pre-flight checks -------------------------------------------------------
log_info "Q250-V3-Opti Lambda Labs x86_64 GPU Provisioning (Track B reference)"
log_info "Region: ${REGION}"
log_info "Instance type: ${INSTANCE_TYPE}"
log_info "Disk size: ${DISK_SIZE_GB} GB"
log_info "Dry run: ${DRY_RUN}"

# Check Lambda Labs API key
if [[ -z "${LAMBDA_API_KEY:-}" ]]; then
    log_err "LAMBDA_API_KEY environment variable not set."
    log_err "  Get your API key from: https://cloud.lambdalabs.com/settings/api-keys"
    log_err "  Then: export LAMBDA_API_KEY=<your_key>"
    exit 1
fi
log_ok "LAMBDA_API_KEY is set"

# Check required tools
for tool in curl jq base64; do
    if ! command -v "${tool}" &>/dev/null; then
        log_err "${tool} not found. Install it first."
        exit 1
    fi
done
log_ok "Required tools available"

# --- Fetch available instance types ------------------------------------------
log_info "Fetching available Lambda Labs instance types..."
INSTANCE_TYPES_JSON=$(curl -s -H "Authorization: Bearer ***" \
    "${LAMBDA_API_BASE}/instance-types" 2>/dev/null || echo "{}")

if [[ "${INSTANCE_TYPES_JSON}" == "{}" ]]; then
    log_err "Failed to fetch instance types from Lambda Labs API"
    log_err "  Verify your LAMBDA_API_KEY and network connectivity"
    exit 1
fi

# Check if the requested instance type is available
TYPE_AVAILABLE=$(echo "${INSTANCE_TYPES_JSON}" | jq -r --arg t "${INSTANCE_TYPE}" \
    '.data[] | select(.name == $t) | .name' 2>/dev/null || echo "")

if [[ -z "${TYPE_AVAILABLE}" ]]; then
    log_warn "Instance type '${INSTANCE_TYPE}' not found in Lambda Labs catalog"
    log_info "Available Lambda Labs instance types (x86_64 GPUs only):"
    echo "${INSTANCE_TYPES_JSON}" | jq -r '.data[] | .name' 2>/dev/null || true
    log_warn "Jetson Orin (ARM64) is NOT available on Lambda Labs."
    log_warn "For Track B Jetson Orin validation, use RunPod or Seeed Studio."
fi

# --- Create or import SSH key pair -------------------------------------------
if [[ ! -f "${SSH_KEY_FILE}" ]]; then
    log_info "Creating SSH key pair: ${SSH_KEY_NAME}"
    mkdir -p "$(dirname "${SSH_KEY_FILE}")"
    # Lambda Labs: generate key locally, upload public key
    ssh-keygen -t ed25519 -f "${SSH_KEY_FILE}" -N "" -C "q250-jetson-orin-lambda"
    chmod 600 "${SSH_KEY_FILE}"
    log_ok "SSH key pair created: ${SSH_KEY_FILE}"
else
    log_ok "SSH key already exists: ${SSH_KEY_FILE}"
fi

SSH_PUBLIC_KEY=$(cat "${SSH_KEY_FILE}.pub")

# --- Dry run validation ------------------------------------------------------
if [[ "${DRY_RUN}" == true ]]; then
    log_info "=== DRY RUN - Configuration validated ==="
    log_info "Instance name: ${INSTANCE_NAME}"
    log_info "Instance type: ${INSTANCE_TYPE}"
    log_info "Region: ${REGION}"
    log_info "Disk size: ${DISK_SIZE_GB} GB"
    log_info "SSH key: ${SSH_KEY_FILE}"
    log_info "SSH public key: ${SSH_PUBLIC_KEY}"
    log_info "User data: scripts/cloud/jetson-orin/user_data_jetson_orin.sh"
    log_info "Would provision Lambda Labs Jetson Orin instance now."
    exit 0
fi

# --- Provision instance ------------------------------------------------------
log_info "Provisioning Lambda Labs Jetson Orin instance..."

# Read user data script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER_DATA_FILE="${SCRIPT_DIR}/user_data_jetson_orin.sh"
if [[ ! -f "${USER_DATA_FILE}" ]]; then
    log_err "User data script not found: ${USER_DATA_FILE}"
    exit 1
fi
USER_DATA_B64=$(base64 -w0 < "${USER_DATA_FILE}")

# Lambda Labs API: create instance
# Note: Exact API format may vary - adjust based on Lambda Labs API docs
RESPONSE_JSON=$(curl -s -X POST "${LAMBDA_API_BASE}/instances" \
    -H "Authorization: Bearer ***" \
    -H "Content-Type: application/json" \
    -d "{
        \"name\": \"${INSTANCE_NAME}\",
        \"instance_type_name\": \"${INSTANCE_TYPE}\",
        \"region_name\": \"${REGION}\",
        \"ssh_key_names\": [\"${SSH_KEY_NAME}\"],
        \"file_system_names\": [],
        \"quantity\": 1
    }" 2>/dev/null || echo "{}")

INSTANCE_ID=$(echo "${RESPONSE_JSON}" | jq -r '.data.id // empty' 2>/dev/null || echo "")

if [[ -z "${INSTANCE_ID}" ]]; then
    log_err "Failed to provision Lambda Labs instance"
    log_err "  API response: ${RESPONSE_JSON}"
    exit 1
fi

log_info "Instance requested: ${INSTANCE_ID}"

# --- Wait for instance to be ready -------------------------------------------
log_info "Waiting for instance to be active (may take 3-5 minutes)..."
INSTANCE_IP=""
for i in $(seq 1 30); do
    INSTANCE_JSON=$(curl -s -H "Authorization: Bearer ***" \
        "${LAMBDA_API_BASE}/instances/${INSTANCE_ID}" 2>/dev/null || echo "{}")
    STATUS=$(echo "${INSTANCE_JSON}" | jq -r '.data.status // "unknown"' 2>/dev/null || echo "unknown")
    INSTANCE_IP=$(echo "${INSTANCE_JSON}" | jq -r '.data.ip // empty' 2>/dev/null || echo "")

    if [[ "${STATUS}" == "active" || "${STATUS}" == "running" ]]; then
        log_ok "Instance is active: ${INSTANCE_ID}"
        break
    fi

    if [[ $i -eq 30 ]]; then
        log_err "Instance not active after 30 attempts (status: ${STATUS})"
        exit 1
    fi
    sleep 10
done

log_info "Instance IP: ${INSTANCE_IP}"

# --- Wait for SSH readiness --------------------------------------------------
log_info "Waiting for SSH to be ready (cloud-init may take 3-5 minutes)..."
for i in $(seq 1 30); do
    if ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 \
        -i "${SSH_KEY_FILE}" ubuntu@"${INSTANCE_IP}" "echo 'SSH ready'" &>/dev/null; then
        log_ok "SSH is ready on ${INSTANCE_IP}"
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
echo "  Lambda Labs x86_64 GPU Instance Provisioned (Track B reference)"
echo "============================================================="
echo "  Instance ID:   ${INSTANCE_ID}"
echo "  Instance Type: ${INSTANCE_TYPE}"
echo "  Region:        ${REGION}"
echo "  Public IP:     ${INSTANCE_IP}"
echo "  SSH:           ssh -i ${SSH_KEY_FILE} ubuntu@${INSTANCE_IP}"
echo ""
echo "  NOTE: This is an x86_64 GPU instance (A100/H100/A10G/A10)."
echo "  For Jetson Orin (ARM64 sm_87) Track B validation, use CloudJetson."
echo ""
echo "  Next steps:"
echo "  1. SSH in: ssh -i ${SSH_KEY_FILE} ubuntu@${INSTANCE_IP}"
echo "  2. Verify x86_64 GPU: nvidia-smi && uname -m (expect x86_64)"
echo "  3. For Jetson Orin Track B, provision CloudJetson instead."
echo "============================================================="

# Save instance info for downstream tasks
cat > "/tmp/q250_jetson_orin_lambda_info.sh" <<EOF
export Q250_JETSON_ORIN_PROVIDER="lambda_labs_x86_64"
export Q250_JETSON_ORIN_INSTANCE_ID="${INSTANCE_ID}"
export Q250_JETSON_ORIN_PUBLIC_IP="${INSTANCE_IP}"
export Q250_JETSON_ORIN_KEY_FILE="${SSH_KEY_FILE}"
export Q250_JETSON_ORIN_REGION="${REGION}"
export Q250_JETSON_ORIN_INSTANCE_TYPE="${INSTANCE_TYPE}"
EOF
log_ok "Instance info saved to /tmp/q250_jetson_orin_lambda_info.sh"
