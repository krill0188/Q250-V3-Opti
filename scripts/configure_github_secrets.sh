#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Configure GitHub Secrets for CloudJetson Access
# =============================================================================
# Sets up GitHub repository secrets required for CloudJetson AGX Orin access
# and CI/CD integration with the Jetson Orin validation pipeline.
#
# Prerequisites:
#   - gh CLI authenticated with repo and workflow scopes
#   - SSH key pair for CloudJetson access (~/.ssh/q250_jetson_orin_cloudjetson_key)
#   - CLOUDJETSON_API_KEY value (obtained from CloudJetson dashboard)
#
# Usage:
#   ./scripts/configure_github_secrets.sh
#
# Secrets configured:
#   JETSON_HOST        - Jetson Orin public IP / hostname
#   JETSON_USER        - SSH username (default: ubuntu)
#   JETSON_PORT        - SSH port (default: 22)
#   JETSON_KEY_BASE64  - base64-encoded SSH private key
#   JETSON_CALIB_DIR   - Remote calibration data directory
#   JETSON_CHECKPOINT_DIR - Remote checkpoint directory
#   CLOUDJETSON_API_KEY - CloudJetson API key (gpu:create, gpu:read, gpu:destroy)
# =============================================================================
set -euo pipefail

REPO="krill0188/Q250-V3-Opti"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

# Colors
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }
log_step()  { echo -e "\n${BLUE}===== $* =====${NC}\n"; }

# -----------------------------------------------------------------------------
# Prerequisite checks
# -----------------------------------------------------------------------------
check_prerequisites() {
    log_step "Checking Prerequisites"

    # Check gh CLI
    if ! command -v gh &> /dev/null; then
        log_err "gh CLI not found. Install from https://cli.github.com/"
        exit 1
    fi

    # Check gh authentication
    if ! gh auth status &> /dev/null; then
        log_err "gh CLI not authenticated. Run: gh auth login"
        exit 1
    fi

    # Check repo access
    if ! gh repo view "${REPO}" &> /dev/null; then
        log_err "Cannot access repository ${REPO}"
        exit 1
    fi

    # Check SSH key exists
    local ssh_key="${HOME}/.ssh/q250_jetson_orin_cloudjetson_key"
    if [[ ! -f "${ssh_key}" ]]; then
        log_warn "SSH key not found at ${ssh_key}"
        log_warn "JETSON_KEY_BASE64 secret will need to be set manually later"
    else
        log_ok "SSH key found: ${ssh_key}"
    fi

    log_ok "Prerequisites satisfied"
}

# -----------------------------------------------------------------------------
# List existing secrets
# -----------------------------------------------------------------------------
list_existing_secrets() {
    log_step "Existing GitHub Secrets (${REPO})"
    echo ""
    gh secret list --repo "${REPO}" 2>/dev/null || log_warn "Could not list secrets"
    echo ""
}

# -----------------------------------------------------------------------------
# Set a GitHub secret interactively
# -----------------------------------------------------------------------------
set_secret() {
    local name="$1"
    local description="$2"

    log_info "Setting secret: ${name}"
    log_info "  ${description}"
    echo ""
    echo "Please enter the value for ${name} (input will be hidden):"
    gh secret set "${name}" --repo "${REPO}" || {
        log_err "Failed to set secret ${name}"
        return 1
    }
    log_ok "Secret ${name} set successfully"
}

# -----------------------------------------------------------------------------
# Set JETSON_KEY_BASE64 from SSH key file
# -----------------------------------------------------------------------------
set_jetson_key_base64() {
    local ssh_key="${HOME}/.ssh/q250_jetson_orin_cloudjetson_key"

    if [[ ! -f "${ssh_key}" ]]; then
        log_warn "SSH key not found at ${ssh_key}, skipping JETSON_KEY_BASE64 auto-set"
        log_info "You can set it manually later with:"
        echo "  gh secret set JETSON_KEY_BASE64 --repo ${REPO} < <(base64 -w 0 < ~/.ssh/q250_jetson_orin_cloudjetson_key)"
        return 0
    fi

    log_step "Setting JETSON_KEY_BASE64 from SSH key"
    local key_b64
    # Cross-platform base64: GNU uses -w 0, BSD/macOS uses -b 0
    if base64 --help 2>&1 | grep -q -- '-w'; then
        key_b64=$(base64 -w 0 < "${ssh_key}")
    else
        key_b64=$(base64 -b 0 < "${ssh_key}")
    fi
    echo "${key_b64}" | gh secret set JETSON_KEY_BASE64 --repo "${REPO}"
    log_ok "JETSON_KEY_BASE64 set from ${ssh_key}"
}

# -----------------------------------------------------------------------------
# Verify all secrets are set
# -----------------------------------------------------------------------------
verify_secrets() {
    log_step "Verifying GitHub Secrets"

    local required_secrets=(
        JETSON_HOST
        JETSON_USER
        JETSON_PORT
        JETSON_KEY_BASE64
        JETSON_CALIB_DIR
        JETSON_CHECKPOINT_DIR
        CLOUDJETSON_API_KEY
    )

    local all_present=true
    for secret in "${required_secrets[@]}"; do
        if gh secret list --repo "${REPO}" 2>/dev/null | grep -qw "${secret}"; then
            log_ok "  ${secret} — present"
        else
            log_err "  ${secret} — MISSING"
            all_present=false
        fi
    done

    echo ""
    if [[ "${all_present}" == "true" ]]; then
        log_ok "All required secrets are configured"
    else
        log_err "Some secrets are missing. Run this script again to complete setup."
    fi

    return $([[ "${all_present}" == "true" ]] && echo 0 || echo 1)
}

# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------
main() {
    echo "================================================================"
    echo "  Q250-V3-Opti: Configure GitHub Secrets for CloudJetson"
    echo "================================================================"
    echo ""

    check_prerequisites
    list_existing_secrets

    # Set JETSON_KEY_BASE64 from SSH key if available
    set_jetson_key_base64

    # Set secrets that need user input
    echo ""
    log_step "Secrets requiring manual input"
    echo "The following secrets need values. You can obtain them from:"
    echo "  - JETSON_HOST, JETSON_USER, JETSON_PORT: from CloudJetson provision output"
    echo "  - JETSON_CALIB_DIR, JETSON_CHECKPOINT_DIR: remote paths on Jetson"
    echo "  - CLOUDJETSON_API_KEY: from CloudJetson dashboard (https://app.cloudj.net)"
    echo ""

    # CLOUDJETSON_API_KEY is the primary missing secret for CloudJetson access
    set_secret CLOUDJETSON_API_KEY "CloudJetson API key with gpu:create, gpu:read, gpu:destroy scopes"

    echo ""
    log_info "Other secrets (JETSON_HOST, JETSON_USER, JETSON_PORT, JETSON_CALIB_DIR, JETSON_CHECKPOINT_DIR)"
    log_info "are typically set after provisioning a CloudJetson instance."
    log_info "Run ./scripts/provision_cloudjetson.sh to obtain these values."

    # Verify
    verify_secrets

    echo ""
    log_step "Next Steps"
    echo "1. Provision a CloudJetson instance: ./scripts/provision_cloudjetson.sh"
    echo "2. Update JETSON_HOST, JETSON_USER, JETSON_PORT from provision output"
    echo "3. Run validation pipeline: ./scripts/ssh_jetson_setup.sh --stage all"
    echo ""
    echo "For rollback, see: docs/CLOUDJETSON_SECRETS_ROLLBACK.md"
}

main "$@"
