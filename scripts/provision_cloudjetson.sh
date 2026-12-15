#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: CloudJetson AGX Orin 64GB Instance Provisioning
# =============================================================================
# Provisions a Jetson AGX Orin 64GB instance on CloudJetson via REST API.
#
# Requires:
#   - CLOUDJETSON_API_KEY environment variable (with gpu:create, gpu:read, gpu:destroy scopes)
#   - jq for JSON parsing
#   - curl for HTTP requests
#
# Usage:
#   ./scripts/provision_cloudjetson.sh [--region REGION] [--template TEMPLATE] [--hours HOURS]
#
#   --region REGION    CloudJetson region/zone (default: auto-select from catalog)
#   --template TEMPLATE  Software template ID (default: JetPack 6.x with CUDA/TensorRT)
#   --hours HOURS      Rental duration in hours (default: 4)
#   --wait             Wait for instance to be ready and output SSH host (default: true)
#   --no-wait          Don't wait, just output instance ID
#   -h, --help         Show help
#
# Outputs:
#   - Instance ID, public IP, SSH connection info
#   - Sets JETSON_HOST environment variable for downstream scripts
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# Default configuration
CLOUDJETSON_API_BASE="https://app.cloudj.net/v1"
REGION="${REGION:-}"
TEMPLATE="${TEMPLATE:-}"
HOURS="${HOURS:-4}"
WAIT_FOR_READY="${WAIT_FOR_READY:-true}"
DRY_RUN="${DRY_RUN:-false}"

# Colors
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

# All log functions write to stderr so that command substitution
# (e.g. catalog_json=$(get_gpu_catalog)) captures only return values.
log_info()  { echo -e "${BLUE}[INFO]${NC}  $*" >&2; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*" >&2; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*" >&2; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*" >&2; }
log_step()  { echo -e "\n${BLUE}===== $* =====${NC}\n" >&2; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Q250-V3-Opti CloudJetson AGX Orin 64GB Provisioning

OPTIONS:
    --region REGION       CloudJetson region/zone (default: auto-select)
    --template TEMPLATE   Software template ID (default: JetPack 6.x with CUDA/TensorRT)
    --hours HOURS         Rental duration in hours (default: 4)
    --wait                Wait for instance to be ready (default)
    --no-wait             Don't wait, just output instance ID
    --dry-run             Show API calls without executing
    -h, --help            Show this help

ENVIRONMENT VARIABLES:
    CLOUDJETSON_API_KEY   CloudJetson API key (required, needs gpu:create, gpu:read, gpu:destroy scopes)
    REGION, TEMPLATE, HOURS, WAIT_FOR_READY, DRY_RUN

EXAMPLES:
    $0                                    # Provision AGX Orin 64GB, wait for ready
    $0 --hours 8 --region us-west-1       # 8-hour rental in specific region
    $0 --no-wait                          # Just create, don't wait
    DRY_RUN=true $0                       # Preview API calls

PREREQUISITES:
    - CLOUDJETSON_API_KEY must be set in environment
    - jq and curl must be installed
    - API key needs gpu:create, gpu:read, gpu:destroy scopes
EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case $1 in
            --region) REGION="$2"; shift 2 ;;
            --template) TEMPLATE="$2"; shift 2 ;;
            --hours) HOURS="$2"; shift 2 ;;
            --wait) WAIT_FOR_READY="true"; shift ;;
            --no-wait) WAIT_FOR_READY="false"; shift ;;
            --dry-run) DRY_RUN="true"; shift ;;
            -h|--help) usage; exit 0 ;;
            *) log_err "Unknown option: $1"; usage; exit 1 ;;
        esac
    done
}

# -----------------------------------------------------------------------------
# API Helpers
# -----------------------------------------------------------------------------
api_get() {
    local endpoint="$1"
    local url="${CLOUDJETSON_API_BASE}${endpoint}"
    
    if [[ "${DRY_RUN}" == "true" ]]; then
        echo "[DRY-RUN] GET ${url}"
        return 0
    fi
    
    curl -sS -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
             -H "Accept: application/json" \
             "${url}"
}

api_post() {
    local endpoint="$1"
    local data="$2"
    local url="${CLOUDJETSON_API_BASE}${endpoint}"
    local idempotency_key="${3:-$(uuidgen 2>/dev/null || echo "q250-$(date +%s)-$$")}"
    
    if [[ "${DRY_RUN}" == "true" ]]; then
        echo "[DRY-RUN] POST ${url}"
        echo "[DRY-RUN]   Data: ${data}"
        echo "[DRY-RUN]   Idempotency-Key: ${idempotency_key}"
        return 0
    fi
    
    curl -sS -X POST \
             -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
             -H "Accept: application/json" \
             -H "Content-Type: application/json" \
             -H "Idempotency-Key: ${idempotency_key}" \
             -d "${data}" \
             "${url}"
}

api_delete() {
    local endpoint="$1"
    local url="${CLOUDJETSON_API_BASE}${endpoint}"
    local idempotency_key="${2:-$(uuidgen 2>/dev/null || echo "q250-del-$(date +%s)-$$")}"
    
    if [[ "${DRY_RUN}" == "true" ]]; then
        echo "[DRY-RUN] DELETE ${url}"
        echo "[DRY-RUN]   Idempotency-Key: ${idempotency_key}"
        return 0
    fi
    
    curl -sS -X DELETE \
             -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}" \
             -H "Accept: application/json" \
             -H "Idempotency-Key: ${idempotency_key}" \
             "${url}"
}

# -----------------------------------------------------------------------------
# Check prerequisites
# -----------------------------------------------------------------------------
check_prerequisites() {
    log_step "Checking Prerequisites"
    
    # Check API key (skip in dry-run since no real API call is made)
    if [[ "${DRY_RUN}" != "true" && -z "${CLOUDJETSON_API_KEY:-}" ]]; then
        log_err "CLOUDJETSON_API_KEY environment variable not set"
        log_err "Please set it: export CLOUDJETSON_API_KEY='your-api-key'"
        return 1
    fi
    if [[ "${DRY_RUN}" == "true" ]]; then
        log_info "DRY RUN - skipping CLOUDJETSON_API_KEY check (no real API call)"
    else
        log_ok "CLOUDJETSON_API_KEY is set"
    fi
    
    # Check tools
    for tool in curl jq; do
        if ! command -v "${tool}" &>/dev/null; then
            log_err "${tool} not found. Please install it."
            return 1
        fi
    done
    log_ok "Required tools (curl, jq) available"
}

# -----------------------------------------------------------------------------
# Get GPU catalog and find AGX Orin 64GB configuration
# -----------------------------------------------------------------------------
get_gpu_catalog() {
    log_step "Fetching GPU Catalog"
    
    local response
    response=$(api_get "/gpu/catalog")
    
    if [[ "${DRY_RUN}" == "true" ]]; then
        echo '{"configurations": [{"id": "agx-orin-64gb", "name": "AGX Orin 64GB", "gpu_model": "AGX Orin", "memory_gb": 64, "price_hourly_usd": 1.70, "regions": ["us-east-1", "us-west-1"]}, {"id": "orin-nx-16gb", "name": "Orin NX 16GB", "gpu_model": "Orin NX", "memory_gb": 16, "price_hourly_usd": 1.25, "regions": ["us-east-1"]}], "templates": [{"id": "jetpack-6.0-cuda-tensorrt", "name": "JetPack 6.0 + CUDA + TensorRT", "os": "Ubuntu 22.04", "cuda": "12.x", "tensorrt": "8.x"}]}'
        return 0
    fi
    
    echo "${response}"
}

find_agx_orin_config() {
    local catalog_json="$1"
    
    # Find AGX Orin 64GB configuration
    local config_id
    config_id=$(echo "${catalog_json}" | jq -r '
        .configurations[] 
        | select(.name | test("AGX Orin 64GB|AGX Orin.*64")) 
        | .id
    ' | head -1)
    
    if [[ -z "${config_id}" || "${config_id}" == "null" ]]; then
        log_err "AGX Orin 64GB configuration not found in catalog"
        echo "${catalog_json}" | jq '.configurations[] | {id, name, gpu_model, memory_gb, price_hourly_usd}'
        return 1
    fi
    
    log_ok "Found AGX Orin 64GB configuration: ${config_id}"
    echo "${config_id}"
}

find_template() {
    local catalog_json="$1"
    local template_id
    
    if [[ -n "${TEMPLATE}" ]]; then
        echo "${TEMPLATE}"
        return 0
    fi
    
    # Find JetPack template with CUDA/TensorRT
    template_id=$(echo "${catalog_json}" | jq -r '
        .templates[] 
        | select(.name | test("JetPack.*CUDA.*TensorRT|JetPack.*6")) 
        | .id
    ' | head -1)
    
    if [[ -z "${template_id}" || "${template_id}" == "null" ]]; then
        # Fallback to first template
        template_id=$(echo "${catalog_json}" | jq -r '.templates[0].id')
    fi
    
    log_ok "Using template: ${template_id}"
    echo "${template_id}"
}

find_region() {
    local config_id="$1"
    local catalog_json="$2"
    local region_id
    
    if [[ -n "${REGION}" ]]; then
        echo "${REGION}"
        return 0
    fi
    
    # Get regions for the AGX Orin config
    region_id=$(echo "${catalog_json}" | jq -r "
        .configurations[] 
        | select(.id == \"${config_id}\") 
        | .regions[0]
    ")
    
    if [[ -z "${region_id}" || "${region_id}" == "null" ]]; then
        # Fallback to first available region from catalog
        region_id=$(echo "${catalog_json}" | jq -r '.configurations[0].regions[0]')
    fi
    
    log_ok "Using region: ${region_id}"
    echo "${region_id}"
}

# -----------------------------------------------------------------------------
# Get quote for GPU rental
# -----------------------------------------------------------------------------
get_gpu_quote() {
    local config_id="$1"
    local region_id="$2"
    local template_id="$3"
    
    log_step "Getting GPU Rental Quote"
    
    # The CloudJetson API uses POST /v1/gpu with a quote, but we need to understand the quote format
    # Based on the API docs, we might need to use a quote from the catalog or a separate quote endpoint
    # Let's try the public GPU price list first to understand the configuration
    
    local quote_data
    quote_data=$(jq -n \
        --arg config_id "${config_id}" \
        --arg region_id "${region_id}" \
        --arg template_id "${template_id}" \
        --arg hours "${HOURS}" \
        '{
            configuration_id: $config_id,
            region: $region_id,
            template_id: $template_id,
            hours: ($hours | tonumber),
            billing_cycle: "hourly"
        }')
    
    local response
    response=$(api_post "/gpu/quote" "${quote_data}")
    
    if [[ "${DRY_RUN}" == "true" ]]; then
        echo '{"quote_id": "dry-run-quote-123", "total_cents": 170, "hourly_cents": 170, "configuration_id": "'${config_id}'", "region": "'${region_id}'", "template_id": "'${template_id}'"}'
        return 0
    fi
    
    echo "${response}"
}

# -----------------------------------------------------------------------------
# Rent GPU instance
# -----------------------------------------------------------------------------
rent_gpu_instance() {
    local quote_id="$1"
    
    log_step "Renting GPU Instance (AGX Orin 64GB)"
    
    local rent_data
    rent_data=$(jq -n --arg quote_id "${quote_id}" '{quote_id: $quote_id}')
    
    local response
    response=$(api_post "/gpu" "${rent_data}")
    
    if [[ "${DRY_RUN}" == "true" ]]; then
        echo '{"id": "dry-run-instance-456", "state": "provisioning", "configuration_id": "agx-orin-64gb", "region": "us-east-1", "publicip": "203.0.113.100", "ssh_port": 22}'
        return 0
    fi
    
    echo "${response}"
}

# -----------------------------------------------------------------------------
# Wait for instance to be ready
# -----------------------------------------------------------------------------
wait_for_instance_ready() {
    local instance_id="$1"
    local max_wait=600  # 10 minutes
    local poll_interval=15
    local elapsed=0
    
    log_step "Waiting for Instance to be Ready (max ${max_wait}s)"
    
    while [[ ${elapsed} -lt ${max_wait} ]]; do
        local response
        response=$(api_get "/gpu/${instance_id}")
        
        if [[ "${DRY_RUN}" == "true" ]]; then
            response='{"id": "dry-run-instance-456", "state": "running", "configuration_id": "agx-orin-64gb", "region": "us-east-1", "publicip": "203.0.113.100", "ssh_port": 22, "intent": null}'
        fi
        
        local state
        state=$(echo "${response}" | jq -r '.state // "unknown"')
        local intent
        intent=$(echo "${response}" | jq -r '.intent // "none"')
        local publicip
        publicip=$(echo "${response}" | jq -r '.publicip // ""')
        local ssh_port
        ssh_port=$(echo "${response}" | jq -r '.ssh_port // 22')
        
        log_info "Instance state: ${state} (intent: ${intent}) - elapsed: ${elapsed}s"
        
        if [[ "${state}" == "running" && -n "${publicip}" && "${publicip}" != "null" ]]; then
            log_ok "Instance is ready!"
            log_ok "Public IP: ${publicip}"
            log_ok "SSH Port: ${ssh_port}"
            
            # Output instance info for downstream use
            echo "${response}" | jq '{id, state, publicip, ssh_port, configuration_id, region}'
            return 0
        fi
        
        if [[ "${state}" == "failed" || "${state}" == "error" ]]; then
            log_err "Instance entered failed state: ${state}"
            echo "${response}" | jq '.'
            return 1
        fi
        
        sleep ${poll_interval}
        elapsed=$((elapsed + poll_interval))
    done
    
    log_err "Timeout waiting for instance to be ready after ${max_wait}s"
    return 1
}

# -----------------------------------------------------------------------------
# Configure SSH for the instance
# -----------------------------------------------------------------------------
configure_ssh() {
    local instance_id="$1"
    local publicip="$2"
    local ssh_port="$3"

    log_step "Configuring SSH Access"

    # CloudJetson instances typically use 'ubuntu' or 'jetson' user
    # The SSH key should be added via the API or be pre-configured
    local ssh_user="ubuntu"
    local ssh_key="${HOME}/.ssh/q250_jetson_orin_cloudjetson_key"

    if [[ "${DRY_RUN}" == "true" ]]; then
        log_info "DRY RUN - skipping SSH connection test"
        log_info "SSH would be: ssh -p ${ssh_port} -i <key> ${ssh_user}@${publicip}"
        return 0
    fi

    if [[ ! -f "${ssh_key}" ]]; then
        ssh_key="${HOME}/.ssh/id_ed25519_q250"
    fi
    
    if [[ ! -f "${ssh_key}" ]]; then
        log_warn "SSH key not found at ${ssh_key}"
        log_warn "You may need to add your SSH key via CloudJetson dashboard or API"
        return 0
    fi
    
    # Test SSH connection
    log_info "Testing SSH connection to ${ssh_user}@${publicip}:${ssh_port}..."
    
    local ssh_opts=(
        -o StrictHostKeyChecking=no
        -o UserKnownHostsFile=/dev/null
        -o ConnectTimeout=10
        -o BatchMode=yes
        -i "${ssh_key}"
        -p "${ssh_port}"
    )
    
    # Wait for SSH to be available
    local ssh_attempts=0
    local max_ssh_attempts=20
    
    while [[ ${ssh_attempts} -lt ${max_ssh_attempts} ]]; do
        if ssh "${ssh_opts[@]}" "${ssh_user}@${publicip}" "echo 'SSH connection successful'" 2>/dev/null; then
            log_ok "SSH connection established"
            
            # Set up Jetson environment
            ssh "${ssh_opts[@]}" "${ssh_user}@${publicip}" "
                sudo nvpmodel -m 0 2>/dev/null || nvpmodel -m 0
                echo 'MAXN mode set'
                mkdir -p ~/Q250-V3-Opti ~/data/drone_datasets/processed ~/checkpoints
            " 2>/dev/null || log_warn "Some setup commands failed (may need manual setup)"
            
            return 0
        fi
        
        ssh_attempts=$((ssh_attempts + 1))
        log_info "SSH not ready yet, waiting... (attempt ${ssh_attempts}/${max_ssh_attempts})"
        sleep 10
    done
    
    log_err "SSH connection failed after ${max_ssh_attempts} attempts"
    log_err "You may need to:"
    log_err "  1. Add SSH key via CloudJetson dashboard: https://app.cloudj.net"
    log_err "  2. Or use the SSH console: ssh ${ssh_user}@${publicip} -p ${ssh_port} -i ${ssh_key}"
    return 1
}

# -----------------------------------------------------------------------------
# Output connection info for downstream scripts
# -----------------------------------------------------------------------------
output_connection_info() {
    local instance_id="$1"
    local publicip="$2"
    local ssh_port="$3"
    local ssh_user="ubuntu"
    local ssh_key="${HOME}/.ssh/q250_jetson_orin_cloudjetson_key"
    
    if [[ ! -f "${ssh_key}" ]]; then
        ssh_key="${HOME}/.ssh/id_ed25519_q250"
    fi
    
    log_step "Connection Information"
    
    cat <<EOF

================================================================================
CLOUDJETSON AGX ORIN 64GB INSTANCE PROVISIONED
================================================================================

Instance ID:  ${instance_id}
Public IP:    ${publicip}
SSH Port:     ${ssh_port}
SSH User:     ${ssh_user}
SSH Key:      ${ssh_key}

SSH Command:
  ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \\
      -p ${ssh_port} -i ${ssh_key} ${ssh_user}@${publicip}

Environment for validation scripts:
  export JETSON_HOST="${publicip}"
  export JETSON_USER="${ssh_user}"
  export JETSON_PORT="${ssh_port}"
  export JETSON_KEY="${ssh_key}"

Run Track B validation:
  ./scripts/jetson_phase2_validate.sh \\
    --host "${publicip}" \\
    --user "${ssh_user}" \\
    --port "${ssh_port}" \\
    --key "${ssh_key}"

================================================================================

EOF
}

# -----------------------------------------------------------------------------
# Cleanup on failure
# -----------------------------------------------------------------------------
cleanup_on_failure() {
    local instance_id="$1"
    
    if [[ -n "${instance_id}" && "${instance_id}" != "dry-run-*" ]]; then
        log_warn "Cleaning up failed instance: ${instance_id}"
        api_delete "/gpu/${instance_id}" >/dev/null 2>&1 || true
    fi
}

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
main() {
    parse_args "$@"
    
    echo "================================================================="
    echo "  Q250-V3-Opti CloudJetson AGX Orin 64GB Provisioning"
    echo "  Region: ${REGION:-auto}, Template: ${TEMPLATE:-auto}, Hours: ${HOURS}"
    echo "================================================================="
    [[ "${DRY_RUN}" == "true" ]] && log_warn "DRY RUN MODE - no API calls will be made"
    
    # Check prerequisites
    check_prerequisites || exit 1
    
    # Get GPU catalog
    local catalog_json
    catalog_json=$(get_gpu_catalog) || exit 1
    
    # Find AGX Orin 64GB configuration
    local config_id
    config_id=$(find_agx_orin_config "${catalog_json}") || exit 1
    
    # Find template
    local template_id
    template_id=$(find_template "${catalog_json}") || exit 1
    
    # Find region
    local region_id
    region_id=$(find_region "${config_id}" "${catalog_json}") || exit 1
    
    # Get quote
    local quote_response
    quote_response=$(get_gpu_quote "${config_id}" "${region_id}" "${template_id}") || exit 1
    
    local quote_id
    quote_id=$(echo "${quote_response}" | jq -r '.quote_id // .id // ""')
    
    if [[ -z "${quote_id}" || "${quote_id}" == "null" ]]; then
        log_err "Failed to get quote ID from response"
        echo "${quote_response}" | jq '.'
        exit 1
    fi
    
    log_ok "Got quote: ${quote_id}"
    
    # Rent instance
    local rent_response
    rent_response=$(rent_gpu_instance "${quote_id}") || exit 1
    
    local instance_id
    instance_id=$(echo "${rent_response}" | jq -r '.id // ""')
    
    if [[ -z "${instance_id}" || "${instance_id}" == "null" ]]; then
        log_err "Failed to get instance ID from response"
        echo "${rent_response}" | jq '.'
        exit 1
    fi
    
    log_ok "Instance created: ${instance_id}"
    
    # Wait for ready if requested
    if [[ "${WAIT_FOR_READY}" == "true" ]]; then
        local ready_response
        ready_response=$(wait_for_instance_ready "${instance_id}") || {
            cleanup_on_failure "${instance_id}"
            exit 1
        }
        
        local publicip
        publicip=$(echo "${ready_response}" | jq -r '.publicip // ""')
        local ssh_port
        ssh_port=$(echo "${ready_response}" | jq -r '.ssh_port // 22')
        
        if [[ -z "${publicip}" || "${publicip}" == "null" ]]; then
            log_err "Instance ready but no public IP"
            exit 1
        fi
        
        # Configure SSH
        configure_ssh "${instance_id}" "${publicip}" "${ssh_port}" || {
            log_warn "SSH configuration had issues, but instance is running"
        }
        
        # Output connection info
        output_connection_info "${instance_id}" "${publicip}" "${ssh_port}"
        
        # Export for downstream scripts
        export JETSON_HOST="${publicip}"
        export JETSON_USER="ubuntu"
        export JETSON_PORT="${ssh_port}"
        export JETSON_KEY="${HOME}/.ssh/q250_jetson_orin_cloudjetson_key"
        [[ ! -f "${JETSON_KEY}" ]] && export JETSON_KEY="${HOME}/.ssh/id_ed25519_q250"
        
        log_ok "Provisioning complete! Instance ready for Track B validation."
    else
        log_info "Instance created (not waiting for ready). Instance ID: ${instance_id}"
        log_info "Poll for readiness with: ./scripts/provision_cloudjetson.sh --wait --instance ${instance_id}"
    fi
}

# Handle --instance flag for polling existing instance
if [[ "${1:-}" == "--instance" ]]; then
    INSTANCE_ID="$2"
    check_prerequisites || exit 1
    ready_response=$(wait_for_instance_ready "${INSTANCE_ID}") || exit 1
    publicip=$(echo "${ready_response}" | jq -r '.publicip // ""')
    ssh_port=$(echo "${ready_response}" | jq -r '.ssh_port // 22')
    configure_ssh "${INSTANCE_ID}" "${publicip}" "${ssh_port}" || exit 1
    output_connection_info "${INSTANCE_ID}" "${publicip}" "${ssh_port}"
    exit 0
fi

main "$@"