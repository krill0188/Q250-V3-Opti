#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: CloudJetson Jetson Orin Provisioning + Calibration Deployment
# Track B: ARM64 sm_87 validation (DLA, INT8 cache, power/thermal, deploy)
# =============================================================================
# This script provisions a CloudJetson AGX Orin 64GB instance, configures SSH,
# and deploys calibration datasets for TensorRT INT8 calibration.
#
# Usage:
#   ./provision_jetson.sh [OPTIONS]
#
# Options:
#   --api-key KEY          CloudJetson API key (or set CLOUDJETSON_API_KEY env)
#   --region REGION        CloudJetson region (default: us-west-2)
#   --instance-type TYPE   Instance type (default: jetson-agx-orin-64gb)
#   --disk-size SIZE       Disk size in GB (default: 200)
#   --instance-name NAME   Instance name tag (default: q250-jetson-orin-track-b)
#   --ssh-key-file PATH    SSH private key path (default: ~/.ssh/q250_jetson_orin_cloudjetson_key)
#   --calib-data PATH      Local calibration data path (default: ~/data/drone_datasets/processed/drone_audio)
#   --skip-calib-deploy    Skip calibration data deployment
#   --dry-run              Validate config without provisioning
#   -h, --help             Show this help
#
# Environment Variables (alternative to CLI options):
#   CLOUDJETSON_API_KEY    CloudJetson API key (required)
#   CLOUDJETSON_API_BASE   API base URL (default: https://api.cloudjetson.com/v1)
#   REGION, INSTANCE_TYPE, DISK_SIZE_GB, INSTANCE_NAME
#   SSH_KEY_FILE, CALIB_DATA_PATH
#
# Prerequisites:
#   - CloudJetson API key from https://cloudjetson.com/settings/api-keys
#   - curl, jq, ssh-keygen, rsync, base64 installed
#   - Calibration data at ~/data/drone_datasets/processed/drone_audio (or custom path)
#
# Outputs:
#   - Instance info saved to .cloudjetson_instance_info in project root
#   - SSH config hint for ~/.config/q250/jetson.env
#   - Calibration data deployed to Jetson at /home/ubuntu/data/drone_datasets/processed/drone_audio
# =============================================================================

set -euo pipefail

# --- Default Configuration ----------------------------------------------------
INSTANCE_NAME="${INSTANCE_NAME:-q250-jetson-orin-track-b}"
INSTANCE_TYPE="${INSTANCE_TYPE:-jetson-agx-orin-64gb}"
REGION="${REGION:-us-west-2}"
DISK_SIZE_GB="${DISK_SIZE_GB:-200}"
SSH_KEY_FILE="${SSH_KEY_FILE:-${HOME}/.ssh/q250_jetson_orin_cloudjetson_key}"
CALIB_DATA_PATH="${CALIB_DATA_PATH:-${HOME}/data/drone_datasets/processed/drone_audio}"
CLOUDJETSON_API_BASE="${CLOUDJETSON_API_BASE:-https://api.cloudjetson.com/v1}"
SKIP_CALIB_DEPLOY=false
DRY_RUN=false

# Colors
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }
log_stage() { echo -e "\n${BLUE}========== $* ==========${NC}\n"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Provision CloudJetson Jetson AGX Orin 64GB (sm_87) for Q250-V3-Opti
Track B Target Characteristic DoD validation (6 Critical Gates).

OPTIONS:
    --api-key KEY            CloudJetson API key (or CLOUDJETSON_API_KEY env)
    --region REGION          CloudJetson region (default: us-west-2)
    --instance-type TYPE     Instance type (default: jetson-agx-orin-64gb)
    --disk-size SIZE         Disk size in GB (default: 200)
    --instance-name NAME     Instance name tag (default: q250-jetson-orin-track-b)
    --ssh-key-file PATH      SSH private key path (default: ~/.ssh/q250_jetson_orin_cloudjetson_key)
    --calib-data PATH        Local calibration data (default: ~/data/drone_datasets/processed/drone_audio)
    --skip-calib-deploy      Skip calibration data deployment
    --dry-run                Validate config without provisioning
    -h, --help               Show this help

ENVIRONMENT VARIABLES:
    CLOUDJETSON_API_KEY      CloudJetson API key (required)
    CLOUDJETSON_API_BASE     API base URL (default: https://api.cloudjetson.com/v1)
    REGION, INSTANCE_TYPE, DISK_SIZE_GB, INSTANCE_NAME
    SSH_KEY_FILE, CALIB_DATA_PATH

EXAMPLES:
    $0                                    # Provision with defaults
    $0 --dry-run                          # Validate config only
    $0 --api-key \$KEY --region eu-west-1 # Custom region
    $0 --skip-calib-deploy                # Provision only, deploy calib later

CRITICAL GATES VALIDATED (Track B):
    1. DLA Execution             - Deep Learning Accelerator cores + benchmarks
    2. Native INT8 .calib Cache  - Entropy + percentile 99.9 calibration + engine
    3. ARM64 sm_87 Engine        - TensorRT engine on ARM64 + FP16/INT8 benchmarks
    4. Power/Thermal Profiling   - MAXN mode tegrastats 60s, 0 throttling, ≤85°C
    5. ARM64 Binary Deployment   - ARM64 .so/.engine + SHA256/MANIFEST + execution
    6. End-to-End Integration    - jetson_verify.sh --full PASS

COST: ~\$1.70/hour for AGX Orin 64GB | Time: ~3-5 min provision + 30-60 min validation
EOF
}

# --- Argument Parsing ---------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --api-key) CLOUDJETSON_API_KEY="$2"; shift 2 ;;
        --region) REGION="$2"; shift 2 ;;
        --instance-type) INSTANCE_TYPE="$2"; shift 2 ;;
        --disk-size) DISK_SIZE_GB="$2"; shift 2 ;;
        --instance-name) INSTANCE_NAME="$2"; shift 2 ;;
        --ssh-key-file) SSH_KEY_FILE="$2"; shift 2 ;;
        --calib-data) CALIB_DATA_PATH="$2"; shift 2 ;;
        --skip-calib-deploy) SKIP_CALIB_DEPLOY=true; shift ;;
        --dry-run) DRY_RUN=true; shift ;;
        -h|--help) usage; exit 0 ;;
        *) log_err "Unknown option: $1"; usage; exit 1 ;;
    esac
done

# --- Load .env.cloudjetson if exists -----------------------------------------
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# PROJECT_ROOT should be the Q250-V3-Opti project root, not the kanban workspace
# Try to find it relative to common locations
if [[ -f "${SCRIPT_DIR}/../../../.env.cloudjetson" ]]; then
    PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
elif [[ -f "${HOME}/Q250-V3-Opti/.env.cloudjetson" ]]; then
    PROJECT_ROOT="${HOME}/Q250-V3-Opti"
elif [[ -f "/Users/amaster/Q250-V3-Opti/.env.cloudjetson" ]]; then
    PROJECT_ROOT="/Users/amaster/Q250-V3-Opti"
else
    PROJECT_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd 2>/dev/null || echo "${SCRIPT_DIR}")"
fi
ENV_FILE="${PROJECT_ROOT}/.env.cloudjetson"
if [[ -f "${ENV_FILE}" ]]; then
    log_info "Loading environment from ${ENV_FILE}"
    # shellcheck source=/dev/null
    source "${ENV_FILE}"
fi

# --- Pre-flight Checks --------------------------------------------------------
log_stage "Pre-flight Checks"

log_info "Q250-V3-Opti CloudJetson Jetson Orin Provisioning (Track B)"
log_info "Instance: ${INSTANCE_NAME} | Type: ${INSTANCE_TYPE} | Region: ${REGION} | Disk: ${DISK_SIZE_GB}GB"
log_info "Dry run: ${DRY_RUN} | Skip calib deploy: ${SKIP_CALIB_DEPLOY}"

# Check CloudJetson API key (skip for dry-run)
if [[ "${DRY_RUN}" == false && -z "${CLOUDJETSON_API_KEY:-}" ]]; then
    log_err "CLOUDJETSON_API_KEY not set."
    log_err "  Get your API key from: https://cloudjetson.com/settings/api-keys"
    log_err "  Then: export CLOUDJETSON_API_KEY=<your_key> or use --api-key"
    exit 1
fi
if [[ -n "${CLOUDJETSON_API_KEY:-}" ]]; then
    log_ok "CLOUDJETSON_API_KEY is set"
else
    log_warn "CLOUDJETSON_API_KEY not set (dry-run mode, skipping API calls)"
fi

# Check required tools
for tool in curl jq base64 ssh-keygen rsync; do
    if ! command -v "${tool}" &>/dev/null; then
        log_err "${tool} not found. Install it first."
        exit 1
    fi
done
log_ok "Required tools available (curl, jq, base64, ssh-keygen, rsync)"

# Verify calibration data exists if deploying
if [[ "${SKIP_CALIB_DEPLOY}" == false ]]; then
    if [[ ! -d "${CALIB_DATA_PATH}" ]]; then
        log_err "Calibration data not found at: ${CALIB_DATA_PATH}"
        log_err "  Run package_datasets_for_transfer.sh or specify --calib-data"
        exit 1
    fi
    # Check for features.npz in binary/train and multiclass/train
    if [[ ! -f "${CALIB_DATA_PATH}/binary/train/features.npz" ]] || \
       [[ ! -f "${CALIB_DATA_PATH}/multiclass/train/features.npz" ]]; then
        log_warn "Expected features.npz not found in binary/train or multiclass/train"
        log_warn "Calibration may fail. Verify data structure."
    else
        log_ok "Calibration data verified at ${CALIB_DATA_PATH}"
    fi
fi

# --- Fetch Available Instance Types -------------------------------------------
log_stage "Fetching CloudJetson Instance Catalog"

if [[ "${DRY_RUN}" == true ]]; then
    log_info "Dry run: skipping API call to fetch instance types"
    log_info "Assuming instance type '${INSTANCE_TYPE}' is available"
else
    log_info "Querying CloudJetson API for available instance types..."
    INSTANCE_TYPES_JSON=$(curl -s -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
        "${CLOUDJETSON_API_BASE}/instance-types" 2>/dev/null || echo "{}")

    if [[ "${INSTANCE_TYPES_JSON}" == "{}" ]] || [[ -z "${INSTANCE_TYPES_JSON}" ]]; then
        log_err "Failed to fetch instance types from CloudJetson API"
        log_err "  Verify your CLOUDJETSON_API_KEY and network connectivity"
        exit 1
    fi

    # Check if requested instance type is available
    TYPE_AVAILABLE=$(echo "${INSTANCE_TYPES_JSON}" | jq -r --arg t "${INSTANCE_TYPE}" \
        '.data[] | select(.name == $t) | .name' 2>/dev/null || echo "")

    if [[ -z "${TYPE_AVAILABLE}" ]]; then
        log_warn "Instance type '${INSTANCE_TYPE}' not found in CloudJetson catalog"
        log_info "Available instance types:"
        echo "${INSTANCE_TYPES_JSON}" | jq -r '.data[] | "  - \(.name) (\(.gpu // "N/A"))"' 2>/dev/null || true
        log_warn "Common Jetson Orin types:"
        log_warn "  - jetson-agx-orin-64gb (AGX Orin 64GB, 2 DLA cores) - RECOMMENDED"
        log_warn "  - jetson-orin-nx-16gb (Orin NX 16GB, 1 DLA core)"
        log_warn "  - jetson-orin-nx-8gb (Orin NX 8GB, 0-1 DLA cores)"
        log_err "Use --dry-run to validate or specify a valid --instance-type"
        exit 1
    else
        log_ok "Instance type '${INSTANCE_TYPE}' is available"
    fi
fi

# --- Create or Import SSH Key Pair --------------------------------------------
log_stage "SSH Key Management"

if [[ ! -f "${SSH_KEY_FILE}" ]]; then
    log_info "Creating SSH key pair: $(basename "${SSH_KEY_FILE}")"
    mkdir -p "$(dirname "${SSH_KEY_FILE}")"
    ssh-keygen -t ed25519 -f "${SSH_KEY_FILE}" -N "" -C "q250-jetson-orin-cloudjetson"
    chmod 600 "${SSH_KEY_FILE}"
    log_ok "SSH key pair created: ${SSH_KEY_FILE}"
else
    log_ok "SSH key already exists: ${SSH_KEY_FILE}"
fi

SSH_PUBLIC_KEY=$(cat "${SSH_KEY_FILE}.pub")

# --- Upload SSH Public Key to CloudJetson -------------------------------------
log_stage "Uploading SSH Key to CloudJetson"

if [[ "${DRY_RUN}" == true ]]; then
    log_info "Dry run: skipping SSH key upload to CloudJetson"
    KEY_ID="dry-run-key-id"
else
    log_info "Uploading SSH public key..."
    KEY_RESPONSE=$(curl -s -X POST "${CLOUDJETSON_API_BASE}/ssh-keys" \
        -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
        -H "Content-Type: application/json" \
        -d "{
            \"name\": \"q250-jetson-orin-cj-key\",
            \"public_key\": \"${SSH_PUBLIC_KEY}\"
        }" 2>/dev/null || echo "{}")

    KEY_ID=$(echo "${KEY_RESPONSE}" | jq -r '.data.id // empty' 2>/dev/null || echo "")

    if [[ -z "${KEY_ID}" ]]; then
        log_warn "Could not upload new SSH key, checking for existing..."
        KEY_LIST=$(curl -s -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
            "${CLOUDJETSON_API_BASE}/ssh-keys" 2>/dev/null || echo "{}")
        KEY_ID=$(echo "${KEY_LIST}" | jq -r --arg n "q250-jetson-orin-cj-key" \
            '.data[] | select(.name == $n) | .id' 2>/dev/null || echo "")

        if [[ -z "${KEY_ID}" ]]; then
            log_warn "Could not find existing SSH key either, continuing anyway..."
        else
            log_ok "Using existing SSH key: ${KEY_ID}"
        fi
    else
        log_ok "SSH key uploaded: ${KEY_ID}"
    fi
fi

# --- Read User Data Script ----------------------------------------------------
log_stage "Preparing Cloud-init User Data"

USER_DATA_FILE="${SCRIPT_DIR}/user_data_jetson_orin.sh"
if [[ ! -f "${USER_DATA_FILE}" ]]; then
    # Try project location
    USER_DATA_FILE="${PROJECT_ROOT}/scripts/cloud/jetson-orin/user_data_jetson_orin.sh"
fi

if [[ ! -f "${USER_DATA_FILE}" ]]; then
    log_err "User data script not found. Tried:"
    log_err "  ${SCRIPT_DIR}/user_data_jetson_orin.sh"
    log_err "  ${PROJECT_ROOT}/scripts/cloud/jetson-orin/user_data_jetson_orin.sh"
    exit 1
fi

USER_DATA_B64=$(base64 < "${USER_DATA_FILE}" | tr -d '\n')
log_ok "User data script loaded: ${USER_DATA_FILE}"

# --- Dry Run Validation -------------------------------------------------------
if [[ "${DRY_RUN}" == true ]]; then
    log_stage "DRY RUN - Configuration Validated"
    log_info "Instance name:      ${INSTANCE_NAME}"
    log_info "Instance type:      ${INSTANCE_TYPE}"
    log_info "Region:             ${REGION}"
    log_info "Disk size:          ${DISK_SIZE_GB} GB"
    log_info "SSH key file:       ${SSH_KEY_FILE}"
    log_info "Calibration data:   ${CALIB_DATA_PATH} (deploy: $( [[ "${SKIP_CALIB_DEPLOY}" == false ]] && echo yes || echo no ))"
    log_info "User data script:   ${USER_DATA_FILE}"
    log_info "API base:           ${CLOUDJETSON_API_BASE}"
    log_info ""
    log_info "Would provision CloudJetson Jetson Orin instance now."
    exit 0
fi

# --- Provision Instance -------------------------------------------------------
log_stage "Provisioning CloudJetson Jetson Orin Instance"

log_info "Requesting instance provisioning..."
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

# --- Wait for Instance to be Active -------------------------------------------
log_stage "Waiting for Instance Activation (3-5 minutes)"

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
    log_info "  Status: ${STATUS} (attempt $i/30)..."
    sleep 10
done

log_info "Instance IP: ${INSTANCE_IP}"

# --- Wait for SSH Readiness ---------------------------------------------------
log_stage "Waiting for SSH Readiness (cloud-init: 3-5 minutes)"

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
    log_info "  Waiting for SSH... (attempt $i/30)"
    sleep 10
done

# --- Verify Jetson Orin Hardware ----------------------------------------------
log_stage "Verifying Jetson Orin Hardware (ARM64, sm_87)"

log_info "Running hardware verification on provisioned instance..."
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

ARM64_CONFIRMED=false
SM87_CONFIRMED=false
DLA_CORES=0

if echo "${VERIFICATION}" | grep -q "aarch64"; then
    ARM64_CONFIRMED=true
    log_ok "ARM64 architecture confirmed"
else
    log_warn "ARM64 not confirmed - check instance type"
fi

if echo "${VERIFICATION}" | grep -q "8.7"; then
    SM87_CONFIRMED=true
    log_ok "sm_87 compute capability confirmed"
else
    log_warn "sm_87 not confirmed - check GPU"
fi

# Extract DLA cores if available
DLA_LINE=$(echo "${VERIFICATION}" | grep "DLA Cores:" | head -1)
if echo "${DLA_LINE}" | grep -qE "[0-9]+"; then
    DLA_CORES=$(echo "${DLA_LINE}" | grep -oE "[0-9]+" | head -1)
    if [[ "${DLA_CORES}" -gt 0 ]]; then
        log_ok "DLA cores detected: ${DLA_CORES}"
    else
        log_warn "DLA cores: 0 (Orin NX variant or DLA not exposed)"
    fi
fi

# --- Deploy Calibration Data --------------------------------------------------
if [[ "${SKIP_CALIB_DEPLOY}" == false ]]; then
    log_stage "Deploying Calibration Data to Jetson"

    REMOTE_DATA_DIR="/home/ubuntu/data/drone_datasets/processed/drone_audio"

    log_info "Creating remote directory structure..."
    ssh -o StrictHostKeyChecking=no -i "${SSH_KEY_FILE}" ubuntu@"${INSTANCE_IP}" \
        "mkdir -p ${REMOTE_DATA_DIR}/binary/train ${REMOTE_DATA_DIR}/binary/val ${REMOTE_DATA_DIR}/binary/test ${REMOTE_DATA_DIR}/multiclass/train ${REMOTE_DATA_DIR}/multiclass/val ${REMOTE_DATA_DIR}/multiclass/test"

    log_info "Syncing calibration data via rsync..."
    rsync -avz --progress \
        -e "ssh -i ${SSH_KEY_FILE} -o StrictHostKeyChecking=no" \
        "${CALIB_DATA_PATH}/" \
        "ubuntu@${INSTANCE_IP}:${REMOTE_DATA_DIR}/"

    # Verify deployment
    log_info "Verifying calibration data on Jetson..."
    VERIFY=$(ssh -o StrictHostKeyChecking=no -i "${SSH_KEY_FILE}" ubuntu@"${INSTANCE_IP}" "
        ls -la ${REMOTE_DATA_DIR}/binary/train/features.npz 2>/dev/null && echo 'binary OK' || echo 'binary MISSING'
        ls -la ${REMOTE_DATA_DIR}/multiclass/train/features.npz 2>/dev/null && echo 'multiclass OK' || echo 'multiclass MISSING'
        du -sh ${REMOTE_DATA_DIR}
    " 2>&1)
    echo "${VERIFY}"

    if echo "${VERIFY}" | grep -q "binary OK" && echo "${VERIFY}" | grep -q "multiclass OK"; then
        log_ok "Calibration data deployed and verified"
    else
        log_warn "Calibration data deployment may be incomplete - verify manually"
    fi
else
    log_info "Skipping calibration data deployment (--skip-calib-deploy)"
fi

# --- Save Instance Info -------------------------------------------------------
log_stage "Saving Instance Information"

# Save to /tmp for immediate use
cat > "/tmp/q250_jetson_orin_cloudjetson_info.sh" <<EOF
export Q250_JETSON_ORIN_PROVIDER="cloudjetson"
export Q250_JETSON_ORIN_INSTANCE_ID="${INSTANCE_ID}"
export Q250_JETSON_ORIN_PUBLIC_IP="${INSTANCE_IP}"
export Q250_JETSON_ORIN_KEY_FILE="${SSH_KEY_FILE}"
export Q250_JETSON_ORIN_REGION="${REGION}"
export Q250_JETSON_ORIN_INSTANCE_TYPE="${INSTANCE_TYPE}"
export Q250_JETSON_ORIN_ARM64_CONFIRMED="${ARM64_CONFIRMED}"
export Q250_JETSON_ORIN_SM87_CONFIRMED="${SM87_CONFIRMED}"
export Q250_JETSON_ORIN_DLA_CORES="${DLA_CORES}"
export Q250_JETSON_ORIN_CALIB_DEPLOYED="$( [[ "${SKIP_CALIB_DEPLOY}" == false ]] && echo true || echo false )"
export Q250_JETSON_ORIN_PROVISIONED_AT="$(date -u '+%Y-%m-%d %H:%M:%S UTC')"
EOF
log_ok "Instance info saved to /tmp/q250_jetson_orin_cloudjetson_info.sh"

# Save to project directory for CI/CD persistence
cat > "${PROJECT_ROOT}/.cloudjetson_instance_info" <<EOF
INSTANCE_ID="${INSTANCE_ID}"
PUBLIC_IP="${INSTANCE_IP}"
KEY_FILE="${SSH_KEY_FILE}"
REGION="${REGION}"
INSTANCE_TYPE="${INSTANCE_TYPE}"
ARM64_CONFIRMED="${ARM64_CONFIRMED}"
SM87_CONFIRMED="${SM87_CONFIRMED}"
DLA_CORES="${DLA_CORES}"
CALIB_DEPLOYED="$( [[ "${SKIP_CALIB_DEPLOY}" == false ]] && echo true || echo false )"
PROVISIONED_AT="$(date -u '+%Y-%m-%d %H:%M:%S UTC')"
EOF
log_ok "Instance info saved to ${PROJECT_ROOT}/.cloudjetson_instance_info"

# --- Summary ------------------------------------------------------------------
echo ""
echo "============================================================="
echo "  CloudJetson Jetson Orin Instance Provisioned (Track B)"
echo "============================================================="
echo "  Instance ID:     ${INSTANCE_ID}"
echo "  Instance Type:   ${INSTANCE_TYPE}"
echo "  Region:          ${REGION}"
echo "  Public IP:       ${INSTANCE_IP}"
echo "  SSH Key:         ${SSH_KEY_FILE}"
echo "  ARM64:           ${ARM64_CONFIRMED}"
echo "  sm_87:           ${SM87_CONFIRMED}"
echo "  DLA Cores:       ${DLA_CORES}"
echo "  Calib Deployed:  $( [[ "${SKIP_CALIB_DEPLOY}" == false ]] && echo YES || echo SKIPPED )"
echo "  Est. Cost:       ~\$1.70/hour (AGX Orin 64GB)"
echo ""
echo "  Next Steps:"
echo "  1. SSH in:"
echo "     ssh -i ${SSH_KEY_FILE} ubuntu@${INSTANCE_IP}"
echo ""
echo "  2. Verify Jetson Orin:"
echo "     nvidia-smi && uname -m  # expect aarch64"
echo ""
echo "  3. Update SSH config for pipeline scripts:"
echo "     mkdir -p ~/.config/q250"
echo "     cat > ~/.config/q250/jetson.env <<EOF"
echo "export JETSON_HOST=\"${INSTANCE_IP}\""
echo "export JETSON_USER=\"ubuntu\""
echo "export JETSON_KEY=\"${SSH_KEY_FILE}\""
echo "EOF"
echo ""
echo "  4. Run Track B validation (6 Critical Gates):"
echo "     ./scripts/ssh_jetson_setup.sh --host ${INSTANCE_IP} --user ubuntu --key ${SSH_KEY_FILE} --stage all"
echo ""
echo "  5. Or run specific gates:"
echo "     ./scripts/ssh_jetson_setup.sh --host ${INSTANCE_IP} --user ubuntu --key ${SSH_KEY_FILE} --stage calibrate  # Gate 2"
echo "     ./scripts/ssh_jetson_setup.sh --host ${INSTANCE_IP} --user ubuntu --key ${SSH_KEY_FILE} --stage dla         # Gate 1"
echo "     ./scripts/ssh_jetson_setup.sh --host ${INSTANCE_IP} --user ubuntu --key ${SSH_KEY_FILE} --stage power_thermal # Gate 4"
echo ""
echo "  6. Deprovision when done (stop billing):"
echo "     gh workflow run cloudjetson-provision.yml -f action=deprovision"
echo "     # Or via API: curl -X DELETE .../instances/${INSTANCE_ID}"
echo "============================================================="