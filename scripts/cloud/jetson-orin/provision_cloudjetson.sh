#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: CloudJetson Cloud Jetson Orin Provisioning (Track B)
# Target Characteristic DoD: DLA, power/thermal, ARM64 native validation
# Primary provider for sm_87 hardware access at ~$1.70/hour
# =============================================================================
set -euo pipefail

# --- Configuration -----------------------------------------------------------
INSTANCE_NAME="${INSTANCE_NAME:-q250-jetson-orin-cloudjetson}"
INSTANCE_TYPE="${INSTANCE_TYPE:-jetson-agx-orin-64gb}"  # CloudJetson instance type
REGION="${REGION:-us-west-2}"
DISK_SIZE_GB="${DISK_SIZE_GB:-200}"
SSH_KEY_NAME="${SSH_KEY_NAME:-q250-jetson-orin-cj-key}"
SSH_KEY_FILE="${HOME}/.ssh/q250_jetson_orin_cloudjetson_key"
CLOUDJETSON_API_BASE="${CLOUDJETSON_API_BASE:-https://api.cloudjetson.com/v1}"
DRY_RUN=false

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Provision CloudJetson cloud Jetson Orin instance for Q250-V3-Opti
Track B Target Characteristic DoD validation.

OPTIONS:
    --region REGION       CloudJetson region (default: us-west-2)
    --instance-type TYPE  Instance type (default: jetson-agx-orin-64gb)
    --disk-size SIZE      Disk size in GB (default: 200)
    --ssh-key-name NAME   SSH key pair name (default: q250-jetson-orin-cj-key)
    --instance-name NAME  Instance Name tag (default: q250-jetson-orin-cloudjetson)
    --dry-run             Validate config without provisioning
    -h, --help            Show this help

ENV VARS:
    CLOUDJETSON_API_KEY   CloudJetson API key (required)
    CLOUDJETSON_API_BASE  API base URL (default: https://api.cloudjetson.com/v1)
    REGION, INSTANCE_TYPE, DISK_SIZE_GB, SSH_KEY_NAME, INSTANCE_NAME

EXAMPLES:
    $0                                        # Provision with defaults
    $0 --dry-run                              # Validate only
    $0 --instance-type jetson-orin-nx-16gb    # Jetson Orin NX 16GB variant

NOTES:
    - CloudJetson is the primary verified provider for Jetson AGX Orin (sm_87) rental
    - Cost: ~\$1.70/hour for AGX Orin 64GB
    - Track B requires Jetson Orin (sm_87) for DLA, power/thermal, and ARM64 native validation
    - Instance typically ready in 3-5 minutes after provisioning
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
log_info "Q250-V3-Opti CloudJetson Jetson Orin Provisioning (Track B)"
log_info "Region: ${REGION}"
log_info "Instance type: ${INSTANCE_TYPE}"
log_info "Disk size: ${DISK_SIZE_GB} GB"
log_info "Dry run: ${DRY_RUN}"

# Check CloudJetson API key
if [[ -z "${CLOUDJETSON_API_KEY:-}" ]]; then
    log_err "CLOUDJETSON_API_KEY environment variable not set."
    log_err "  Get your API key from: https://cloudjetson.com/settings/api-keys"
    log_err "  Then: export CLOUDJETSON_API_KEY=<your_key>"
    exit 1
fi
log_ok "CLOUDJETSON_API_KEY is set"

# Check required tools
for tool in curl jq base64 ssh-keygen; do
    if ! command -v "${tool}" &>/dev/null; then
        log_err "${tool} not found. Install it first."
        exit 1
    fi
done
log_ok "Required tools available"

# --- Fetch available instance types ------------------------------------------
log_info "Fetching available CloudJetson instance types..."
INSTANCE_TYPES_JSON=$(curl -s -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
    "${CLOUDJETSON_API_BASE}/instance-types" 2>/dev/null || echo "{}")

if [[ "${INSTANCE_TYPES_JSON}" == "{}" ]]; then
    log_err "Failed to fetch instance types from CloudJetson API"
    log_err "  Verify your CLOUDJETSON_API_KEY and network connectivity"
    exit 1
fi

# Check if the requested instance type is available
TYPE_AVAILABLE=$(echo "${INSTANCE_TYPES_JSON}" | jq -r --arg t "${INSTANCE_TYPE}" \
    '.data[] | select(.name == $t) | .name' 2>/dev/null || echo "")

if [[ -z "${TYPE_AVAILABLE}" ]]; then
    log_warn "Instance type '${INSTANCE_TYPE}' not found in CloudJetson catalog"
    log_info "Available instance types:"
    echo "${INSTANCE_TYPES_JSON}" | jq -r '.data[] | .name' 2>/dev/null || true
    log_warn "Available Jetson Orin types typically include:"
    log_warn "  - jetson-agx-orin-64gb (AGX Orin 64GB, 2 DLA cores)"
    log_warn "  - jetson-orin-nx-16gb (Orin NX 16GB, 1 DLA core)"
    log_warn "  - jetson-orin-nx-8gb (Orin NX 8GB, 0-1 DLA cores)"
fi

# --- Create or import SSH key pair -------------------------------------------
if [[ ! -f "${SSH_KEY_FILE}" ]]; then
    log_info "Creating SSH key pair: ${SSH_KEY_NAME}"
    mkdir -p "$(dirname "${SSH_KEY_FILE}")"
    ssh-keygen -t ed25519 -f "${SSH_KEY_FILE}" -N "" -C "q250-jetson-orin-cloudjetson"
    chmod 600 "${SSH_KEY_FILE}"
    log_ok "SSH key pair created: ${SSH_KEY_FILE}"
else
    log_ok "SSH key already exists: ${SSH_KEY_FILE}"
fi

SSH_PUBLIC_KEY=$(cat "${SSH_KEY_FILE}.pub")

# --- Upload SSH public key to CloudJetson ------------------------------------
log_info "Uploading SSH public key to CloudJetson..."
KEY_RESPONSE=$(curl -s -X POST "${CLOUDJETSON_API_BASE}/ssh-keys" \
    -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
    -H "Content-Type: application/json" \
    -d "{
        \"name\": \"${SSH_KEY_NAME}\",
        \"public_key\": \"${SSH_PUBLIC_KEY}\"
    }" 2>/dev/null || echo "{}")

KEY_ID=$(echo "${KEY_RESPONSE}" | jq -r '.data.id // empty' 2>/dev/null || echo "")

if [[ -z "${KEY_ID}" ]]; then
    # Key might already exist, try to list keys
    KEY_LIST=$(curl -s -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
        "${CLOUDJETSON_API_BASE}/ssh-keys" 2>/dev/null || echo "{}")
    KEY_ID=$(echo "${KEY_LIST}" | jq -r --arg n "${SSH_KEY_NAME}" \
        '.data[] | select(.name == $n) | .id' 2>/dev/null || echo "")
    
    if [[ -z "${KEY_ID}" ]]; then
        log_warn "Could not upload or find SSH key, continuing anyway..."
    else
        log_ok "Using existing SSH key: ${KEY_ID}"
    fi
else
    log_ok "SSH key uploaded: ${KEY_ID}"
fi

# --- Read user data script ---------------------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
USER_DATA_FILE="${SCRIPT_DIR}/user_data_jetson_orin.sh"
if [[ ! -f "${USER_DATA_FILE}" ]]; then
    log_err "User data script not found: ${USER_DATA_FILE}"
    exit 1
fi
USER_DATA_B64=$(base64 -w0 < "${USER_DATA_FILE}")

# --- Dry run validation ------------------------------------------------------
if [[ "${DRY_RUN}" == true ]]; then
    log_info "=== DRY RUN - Configuration validated ==="
    log_info "Instance name: ${INSTANCE_NAME}"
    log_info "Instance type: ${INSTANCE_TYPE}"
    log_info "Region: ${REGION}"
    log_info "Disk size: ${DISK_SIZE_GB} GB"
    log_info "SSH key: ${SSH_KEY_FILE}"
    log_info "SSH public key: ${SSH_PUBLIC_KEY}"
    log_info "User data: ${USER_DATA_FILE}"
    log_info "Would provision CloudJetson Jetson Orin instance now."
    exit 0
fi

# --- Provision instance ------------------------------------------------------
log_info "Provisioning CloudJetson Jetson Orin instance..."

RESPONSE_JSON=$(curl -s -X POST "${CLOUDJETSON_API_BASE}/instances" \
    -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
    -H "Content-Type: application/json" \
    -d "{
        \"name\": \"${INSTANCE_NAME}\",
        \"instance_type\": \"${INSTANCE_TYPE}\",
        \"region\": \"${REGION}\",
        \"ssh_key_id\": \"${KEY_ID}\",
        \"disk_size_gb\": ${DISK_SIZE_GB},
        \"user_data\": \"${USER_DATA_B64}\",
        \"quantity\": 1
    }" 2>/dev/null || echo "{}")

INSTANCE_ID=$(echo "${RESPONSE_JSON}" | jq -r '.data.id // empty' 2>/dev/null || echo "")

if [[ -z "${INSTANCE_ID}" ]]; then
    log_err "Failed to provision CloudJetson instance"
    log_err "  API response: ${RESPONSE_JSON}"
    exit 1
fi

log_info "Instance requested: ${INSTANCE_ID}"

# --- Wait for instance to be ready -------------------------------------------
log_info "Waiting for instance to be active (may take 3-5 minutes)..."
INSTANCE_IP=""
for i in $(seq 1 30); do
    INSTANCE_JSON=$(curl -s -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
        "${CLOUDJETSON_API_BASE}/instances/${INSTANCE_ID}" 2>/dev/null || echo "{}")
    STATUS=$(echo "${INSTANCE_JSON}" | jq -r '.data.status // "unknown"' 2>/dev/null || echo "unknown")
    INSTANCE_IP=$(echo "${INSTANCE_JSON}" | jq -r '.data.public_ip // empty' 2>/dev/null || echo "")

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

# --- Verify Jetson Orin hardware ---------------------------------------------
log_info "Verifying Jetson Orin hardware on provisioned instance..."
VERIFICATION=$(ssh -o StrictHostKeyChecking=no -i "${SSH_KEY_FILE}" ubuntu@"${INSTANCE_IP}" "
    echo 'Architecture:' \$(uname -m)
    echo 'Jetson Model:' \$(cat /proc/device-tree/model 2>/dev/null | tr -d '\0' || echo 'Unknown')
    echo 'GPU:' \$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null || echo 'N/A')
    echo 'Compute Capability:' \$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null || echo 'N/A')
    echo 'JetPack:' \$(dpkg -l | grep nvidia-jetpack | awk '{print \$3}' | head -1 || echo 'Unknown')
    echo 'CUDA:' \$(nvcc --version 2>/dev/null | grep release | awk '{print \$5}' | head -1 || echo 'N/A')
    echo 'DLA Cores:' \$(python3 -c \"import tensorrt as trt; l=trt.Logger(trt.Logger.WARNING); b=trt.Builder(l); print(b.num_DLA_cores)\" 2>/dev/null || echo 'TensorRT not available')
" 2>&1 || echo "Verification failed")

echo "${VERIFICATION}"

if echo "${VERIFICATION}" | grep -q "aarch64"; then
    log_ok "ARM64 architecture confirmed"
else
    log_warn "ARM64 not confirmed - check instance type"
fi

if echo "${VERIFICATION}" | grep -q "8.7"; then
    log_ok "sm_87 compute capability confirmed"
else
    log_warn "sm_87 not confirmed - check GPU"
fi

# --- Summary -----------------------------------------------------------------
echo ""
echo "============================================================="
echo "  CloudJetson Jetson Orin Instance Provisioned (Track B)"
echo "============================================================="
echo "  Instance ID:   ${INSTANCE_ID}"
echo "  Instance Type: ${INSTANCE_TYPE}"
echo "  Region:        ${REGION}"
echo "  Public IP:     ${INSTANCE_IP}"
echo "  SSH:           ssh -i ${SSH_KEY_FILE} ubuntu@${INSTANCE_IP}"
echo "  Est. Cost:     ~$1.70/hour (AGX Orin 64GB)"
echo ""
echo "  Next steps:"
echo "  1. SSH in: ssh -i ${SSH_KEY_FILE} ubuntu@${INSTANCE_IP}"
echo "  2. Verify Jetson Orin: nvidia-smi && uname -m (expect aarch64)"
echo "  3. Deploy Q250-V3-Opti:"
echo "     ./scripts/ssh_jetson_setup.sh --host ${INSTANCE_IP} --user ubuntu --key ${SSH_KEY_FILE} --stage deploy"
echo "  4. Build CUDA kernels:"
echo "     ./scripts/ssh_jetson_setup.sh --host ${INSTANCE_IP} --user ubuntu --key ${SSH_KEY_FILE} --stage build"
echo "  5. Run Track B Phase 2 validation:"
echo "     ./scripts/ssh_jetson_setup.sh --host ${INSTANCE_IP} --user ubuntu --key ${SSH_KEY_FILE} --stage all"
echo "============================================================="

# Save instance info for downstream tasks
cat > "/tmp/q250_jetson_orin_cloudjetson_info.sh" <<EOF
export Q250_JETSON_ORIN_PROVIDER="cloudjetson"
export Q250_JETSON_ORIN_INSTANCE_ID="${INSTANCE_ID}"
export Q250_JETSON_ORIN_PUBLIC_IP="${INSTANCE_IP}"
export Q250_JETSON_ORIN_KEY_FILE="${SSH_KEY_FILE}"
export Q250_JETSON_ORIN_REGION="${REGION}"
export Q250_JETSON_ORIN_INSTANCE_TYPE="${INSTANCE_TYPE}"
EOF
log_ok "Instance info saved to /tmp/q250_jetson_orin_cloudjetson_info.sh"

# Also save to project directory for CI/CD
cat > "${SCRIPT_DIR}/../../../.cloudjetson_instance_info" <<EOF
INSTANCE_ID="${INSTANCE_ID}"
PUBLIC_IP="${INSTANCE_IP}"
KEY_FILE="${SSH_KEY_FILE}"
REGION="${REGION}"
INSTANCE_TYPE="${INSTANCE_TYPE}"
PROVISIONED_AT="$(date -u '+%Y-%m-%d %H:%M:%S UTC')"
EOF
log_ok "Instance info saved to project .cloudjetson_instance_info"
