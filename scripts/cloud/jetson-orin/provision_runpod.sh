#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: RunPod Cloud Jetson Orin Provisioning (Track B)
# Target Characteristic DoD: DLA, power/thermal, ARM64 native validation
# =============================================================================
# ⚠️ IMPORTANT: RunPod does NOT offer Jetson Orin (ARM64) instances.
# RunPod offers x86_64 datacenter GPUs (A100, H100, RTX, etc.) only.
# For Track B Jetson Orin (ARM64 sm_87), use CloudJetson: cloudjetson.com
# =============================================================================
set -euo pipefail

# --- Configuration -----------------------------------------------------------
POD_NAME="${POD_NAME:-q250-jetson-orin-runpod}"
GPU_TYPE_ID="${GPU_TYPE_ID:-}"  # RunPod GPU type ID (e.g., "NVIDIA Jetson Orin" if available)
TEMPLATE_ID="${TEMPLATE_ID:-}"  # RunPod template ID (Jetson Orin ARM64 image)
DATA_CENTER_ID="${DATA_CENTER_ID:-}"  # Optional: specific data center
VOLUME_SIZE_GB="${VOLUME_SIZE_GB:-100}"
CONTAINER_DISK_SIZE_GB="${CONTAINER_DISK_SIZE_GB:-20}"
VCPU_COUNT="${VCPU_COUNT:-6}"
MEMORY_GB="${MEMORY_GB:-32}"
PORT="${SSH_PORT:-22}"
RUNPOD_API_BASE="${RUNPOD_API_BASE:-https://api.runpod.io/graphql}"
SSH_KEY_NAME="${SSH_KEY_NAME:-q250-jetson-orin-key}"
SSH_KEY_FILE="${HOME}/.ssh/q250_jetson_orin_runpod_key.pem"
DRY_RUN=false

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Provision RunPod cloud Jetson Orin instance for Q250-V3-Opti
Track B Target Characteristic DoD validation.

OPTIONS:
    --pod-name NAME       Pod name (default: q250-jetson-orin-runpod)
    --gpu-type ID         RunPod GPU type ID
    --template-id ID      RunPod template ID (Jetson Orin ARM64 image)
    --data-center ID      Data center ID (optional)
    --volume-size SIZE    Volume size in GB (default: 100)
    --container-disk SIZE Container disk size in GB (default: 20)
    --vcpu COUNT          vCPU count (default: 6)
    --memory SIZE         Memory in GB (default: 32)
    --ssh-key-name NAME   SSH key pair name (default: q250-jetson-orin-key)
    --dry-run             Validate config without provisioning
    -h, --help            Show this help

ENV VARS:
    RUNPOD_API_KEY        RunPod API key (required)
    RUNPOD_API_BASE       GraphQL API base URL
    POD_NAME, GPU_TYPE_ID, TEMPLATE_ID, DATA_CENTER_ID
    VOLUME_SIZE_GB, CONTAINER_DISK_SIZE_GB, VCPU_COUNT, MEMORY_GB
    SSH_KEY_NAME

EXAMPLES:
    $0                                        # Provision with defaults
    $0 --dry-run                              # Validate only
    $0 --template-id <jetson-orin-template-id>  # Use Jetson Orin template

NOTES:
    - RunPod offers GPU cloud instances via GraphQL API (x86_64 only).
    - RunPod does NOT offer Jetson Orin (ARM64) instances.
    - For Jetson Orin (sm_87) Track B validation, use CloudJetson: https://cloudjetson.com
    - CloudJetson provides real Jetson AGX Orin 64GB at ~$1.70/hr with SSH access.
    - This script is kept for reference and x86_64 GPU provisioning.
EOF
}

# --- Argument parsing --------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --pod-name) POD_NAME="$2"; shift 2 ;;
        --gpu-type) GPU_TYPE_ID="$2"; shift 2 ;;
        --template-id) TEMPLATE_ID="$2"; shift 2 ;;
        --data-center) DATA_CENTER_ID="$2"; shift 2 ;;
        --volume-size) VOLUME_SIZE_GB="$2"; shift 2 ;;
        --container-disk) CONTAINER_DISK_SIZE_GB="$2"; shift 2 ;;
        --vcpu) VCPU_COUNT="$2"; shift 2 ;;
        --memory) MEMORY_GB="$2"; shift 2 ;;
        --ssh-key-name) SSH_KEY_NAME="$2"; shift 2 ;;
        --dry-run) DRY_RUN=true; shift ;;
        -h|--help) usage; exit 0 ;;
        *) log_err "Unknown option: $1"; usage; exit 1 ;;
    esac
done

# --- Pre-flight checks -------------------------------------------------------
log_info "Q250-V3-Opti RunPod Jetson Orin Provisioning (Track B)"
log_info "Pod name: ${POD_NAME}"
log_info "GPU type ID: ${GPU_TYPE_ID:-<auto>}"
log_info "Template ID: ${TEMPLATE_ID:-<auto>}"
log_info "vCPU: ${VCPU_COUNT}, Memory: ${MEMORY_GB} GB"
log_info "Dry run: ${DRY_RUN}"

# Check RunPod API key
if [[ -z "${RUNPOD_API_KEY:-}" ]]; then
    log_err "RUNPOD_API_KEY environment variable not set."
    log_err "  Get your API key from: https://runpod.io/console/user/settings"
    log_err "  Then: export RUNPOD_API_KEY=<your_key>"
    exit 1
fi
log_ok "RUNPOD_API_KEY is set"

# Check required tools
for tool in curl jq base64; do
    if ! command -v "${tool}" &>/dev/null; then
        log_err "${tool} not found. Install it first."
        exit 1
    fi
done
log_ok "Required tools available"

# --- Fetch available GPU types -----------------------------------------------
log_info "Fetching available RunPod GPU types..."
GPU_TYPES_JSON=$(curl -s -X POST "${RUNPOD_API_BASE}" \
    -H "Authorization: Bearer ***" \
    -H "Content-Type: application/json" \
    -d '{"query": "{ gpuTypes { id name displayName memory minPrice maxPrice } }"}' 2>/dev/null || echo "{}")

if [[ "${GPU_TYPES_JSON}" == "{}" ]]; then
    log_err "Failed to fetch GPU types from RunPod API"
    exit 1
fi

log_info "Available GPU types:"
echo "${GPU_TYPES_JSON}" | jq -r '.data.gpuTypes[] | "  \(.id): \(.name) (\(.displayName)) - \(.memory)MB"' 2>/dev/null || true

# Check for Jetson Orin in GPU types
HAS_JETSON_ORIN=$(echo "${GPU_TYPES_JSON}" | jq -r '.data.gpuTypes[] | select(.name | test("orin|jetson|arm64"; "i")) | .name' 2>/dev/null || echo "")
if [[ -n "${HAS_JETSON_ORIN}" ]]; then
    log_ok "Jetson Orin-compatible GPU types found: ${HAS_JETSON_ORIN}"
else
    log_warn "No Jetson Orin-specific GPU types found on RunPod"
    log_warn "RunPod primarily offers x86_64 NVIDIA GPUs (A100, H100, RTX, etc.)"
    log_warn "Jetson Orin (ARM64) may require a custom ARM64 container template"
fi

# --- Create or import SSH key pair -------------------------------------------
if [[ ! -f "${SSH_KEY_FILE}" ]]; then
    log_info "Creating SSH key pair: ${SSH_KEY_NAME}"
    mkdir -p "$(dirname "${SSH_KEY_FILE}")"
    ssh-keygen -t ed25519 -f "${SSH_KEY_FILE}" -N "" -C "q250-jetson-orin-runpod"
    chmod 600 "${SSH_KEY_FILE}"
    log_ok "SSH key pair created: ${SSH_KEY_FILE}"
else
    log_ok "SSH key already exists: ${SSH_KEY_FILE}"
fi

SSH_PUBLIC_KEY=$(cat "${SSH_KEY_FILE}.pub")

# --- Dry run validation ------------------------------------------------------
if [[ "${DRY_RUN}" == true ]]; then
    log_info "=== DRY RUN - Configuration validated ==="
    log_info "Pod name: ${POD_NAME}"
    log_info "GPU type ID: ${GPU_TYPE_ID:-<auto>}"
    log_info "Template ID: ${TEMPLATE_ID:-<auto>}"
    log_info "Data center: ${DATA_CENTER_ID:-<auto>}"
    log_info "Volume size: ${VOLUME_SIZE_GB} GB"
    log_info "Container disk: ${CONTAINER_DISK_SIZE_GB} GB"
    log_info "vCPU: ${VCPU_COUNT}, Memory: ${MEMORY_GB} GB"
    log_info "SSH key: ${SSH_KEY_FILE}"
    log_info "User data: scripts/cloud/jetson-orin/user_data_jetson_orin.sh"
    log_info "Would provision RunPod Jetson Orin pod now."
    exit 0
fi

# --- Provision pod -----------------------------------------------------------
log_info "Provisioning RunPod Jetson Orin pod..."

# RunPod GraphQL: create pod
# Note: Exact mutation format may vary based on RunPod API version
QUERY='mutation($input: PodCreateInput!) { createPod(input: $input) { id name desiredStatus machine { podHostId } } }'

# Build variables - Jetson Orin requires ARM64-compatible template
VARIABLES=$(cat <<VARS_JSON
{
  "input": {
    "name": "${POD_NAME}",
    "gpuTypeId": "${GPU_TYPE_ID}",
    "templateId": "${TEMPLATE_ID}",
    "dataCenterId": ${DATA_CENTER_ID:-null},
    "volumeSize": ${VOLUME_SIZE_GB},
    "containerDiskSize": ${CONTAINER_DISK_SIZE_GB},
    "vcpuCount": ${VCPU_COUNT},
    "memoryInGb": ${MEMORY_GB},
    "ports": [{"port": ${PORT}, "isPublic": true, "containerPort": 22}],
    "env": [
      {"key": "SSH_PUBLIC_KEY", "value": "${SSH_PUBLIC_KEY}"},
      {"key": "Q250_PROJECT", "value": "Q250-V3-Opti"},
      {"key": "Q250_TARGET", "value": "jetson-orin"}
    ]
  }
}
VARS_JSON
)

RESPONSE_JSON=$(curl -s -X POST "${RUNPOD_API_BASE}" \
    -H "Authorization: Bearer ***" \
    -H "Content-Type: application/json" \
    -d "{\"query\": \"${QUERY}\", \"variables\": ${VARIABLES}}" 2>/dev/null || echo "{}")

POD_ID=$(echo "${RESPONSE_JSON}" | jq -r '.data.createPod.id // empty' 2>/dev/null || echo "")

if [[ -z "${POD_ID}" ]]; then
    log_err "Failed to provision RunPod pod"
    log_err "  API response: ${RESPONSE_JSON}"
    exit 1
fi

log_info "Pod requested: ${POD_ID}"

# --- Wait for pod to be ready ------------------------------------------------
log_info "Waiting for pod to be running (may take 2-5 minutes)..."
POD_IP=""
POD_PORT=""
for i in $(seq 1 30); do
    POD_JSON=$(curl -s -X POST "${RUNPOD_API_BASE}" \
        -H "Authorization: Bearer ***" \
        -H "Content-Type: application/json" \
        -d '{"query": "{ pod(input: { id: "'"${POD_ID}"'" }) { id desiredStatus machine { publicIp sshPort } } }"}' 2>/dev/null || echo "{}")

    STATUS=$(echo "${POD_JSON}" | jq -r '.data.pod.desiredStatus // "unknown"' 2>/dev/null || echo "unknown")
    POD_IP=$(echo "${POD_JSON}" | jq -r '.data.pod.machine.publicIp // empty' 2>/dev/null || echo "")
    POD_PORT=$(echo "${POD_JSON}" | jq -r '.data.pod.machine.sshPort // empty' 2>/dev/null || echo "")

    if [[ "${STATUS}" == "RUNNING" || "${STATUS}" == "running" ]]; then
        if [[ -n "${POD_IP}" && -n "${POD_PORT}" ]]; then
            log_ok "Pod is running: ${POD_ID}"
            break
        fi
    fi

    if [[ $i -eq 30 ]]; then
        log_err "Pod not running after 30 attempts (status: ${STATUS})"
        exit 1
    fi
    sleep 10
done

log_info "Pod IP: ${POD_IP}:${POD_PORT}"

# --- Wait for SSH readiness --------------------------------------------------
log_info "Waiting for SSH to be ready (cloud-init may take 3-5 minutes)..."
for i in $(seq 1 30); do
    if ssh -o StrictHostKeyChecking=no -o ConnectTimeout=5 \
        -p "${POD_PORT}" -i "${SSH_KEY_FILE}" root@"${POD_IP}" "echo 'SSH ready'" &>/dev/null; then
        log_ok "SSH is ready on ${POD_IP}:${POD_PORT}"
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
echo "  RunPod Jetson Orin Pod Provisioned (Track B)"
echo "============================================================="
echo "  Pod ID:        ${POD_ID}"
echo "  Pod Name:      ${POD_NAME}"
echo "  IP:Port:       ${POD_IP}:${POD_PORT}"
echo "  SSH:           ssh -p ${POD_PORT} -i ${SSH_KEY_FILE} root@${POD_IP}"
echo ""
echo "  Next steps:"
echo "  1. SSH in: ssh -p ${POD_PORT} -i ${SSH_KEY_FILE} root@${POD_IP}"
echo "  2. Verify Jetson Orin: uname -m (expect aarch64)"
echo "  3. Run Target Characteristic DoD:"
echo "     ./scripts/cloud/jetson-orin/validate_target_characteristic_dod.sh"
echo "============================================================="

# Save instance info for downstream tasks
cat > "/tmp/q250_jetson_orin_runpod_info.sh" <<EOF
export Q250_JETSON_ORIN_PROVIDER="runpod"
export Q250_JETSON_ORIN_POD_ID="${POD_ID}"
export Q250_JETSON_ORIN_POD_NAME="${POD_NAME}"
export Q250_JETSON_ORIN_PUBLIC_IP="${POD_IP}"
export Q250_JETSON_ORIN_SSH_PORT="${POD_PORT}"
export Q250_JETSON_ORIN_KEY_FILE="${SSH_KEY_FILE}"
EOF
log_ok "Instance info saved to /tmp/q250_jetson_orin_runpod_info.sh"
