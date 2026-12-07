#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Verify AWS Credentials and GitHub PAT Configuration
# Run this to validate your setup before provisioning
# =============================================================================
set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

echo "============================================================"
echo "  Q250-V3-Opti AWS/GitHub Configuration Verification"
echo "============================================================"
echo ""

# --- Check 1: AWS Credentials File ---
log_info "Check 1: AWS Credentials File (~/.aws/credentials)"
if [[ -f "$HOME/.aws/credentials" ]]; then
    if grep -q "aws_access_key_id" "$HOME/.aws/credentials" && \
       grep -q "aws_secret_access_key" "$HOME/.aws/credentials"; then
        # Check if placeholder values
        if grep -q "YOUR_AWS" "$HOME/.aws/credentials"; then
            log_warn "  File exists but contains placeholder values"
            log_warn "  Edit ~/.aws/credentials with your actual AWS keys"
        else
            log_ok "  Credentials file exists with values"
        fi
    else
        log_err "  File exists but missing required fields"
    fi
else
    log_err "  ~/.aws/credentials not found"
    log_err "  Run: aws configure"
fi

# --- Check 2: AWS Config File ---
log_info "Check 2: AWS Config File (~/.aws/config)"
if [[ -f "$HOME/.aws/config" ]]; then
    if grep -q "region" "$HOME/.aws/config"; then
        REGION=$(grep "region" "$HOME/.aws/config" | head -1 | cut -d'=' -f2 | xargs)
        log_ok "  Config file exists, region: ${REGION}"
    else
        log_warn "  Config file exists but no region set"
    fi
else
    log_err "  ~/.aws/config not found"
fi

# --- Check 3: AWS CLI Validation ---
log_info "Check 3: AWS CLI Credential Validation"
if command -v aws &>/dev/null; then
    if aws sts get-caller-identity --region us-east-1 &>/dev/null; then
        ACCOUNT=$(aws sts get-caller-identity --query Account --output text --region us-east-1 2>/dev/null)
        ARN=$(aws sts get-caller-identity --query Arn --output text --region us-east-1 2>/dev/null)
        log_ok "  AWS credentials valid"
        log_ok "  Account: ${ACCOUNT}"
        log_ok "  Identity: ${ARN}"
    else
        log_err "  AWS credentials invalid or not configured"
        log_err "  Run: aws configure"
    fi
else
    log_err "  AWS CLI not installed"
    log_err "  Install: https://aws.amazon.com/cli/"
fi

# --- Check 4: GitHub PAT ---
log_info "Check 4: GitHub PAT Configuration"
ENV_FILE="/Users/amaster/Q250-V3-Opti/.env.aws-runner"
if [[ -f "$ENV_FILE" ]]; then
    source "$ENV_FILE"
    if [[ -n "${GITHUB_PAT:-}" ]]; then
        if [[ "$GITHUB_PAT" == ghp_* ]]; then
            log_ok "  GITHUB_PAT found (starts with ghp_)"
            
            # Test PAT with GitHub API
            if curl -s -H "Authorization: token $GITHUB_PAT" \
               https://api.github.com/user | grep -q '"login"'; then
                USER=$(curl -s -H "Authorization: token $GITHUB_PAT" \
                  https://api.github.com/user | grep '"login"' | head -1 | cut -d'"' -f4)
                log_ok "  GitHub PAT valid for user: ${USER}"
            else
                log_err "  GitHub PAT invalid or no 'repo' scope"
            fi
        else
            log_warn "  GITHUB_PAT found but doesn't start with 'ghp_' (classic token format)"
        fi
    else
        log_err "  GITHUB_PAT not set in $ENV_FILE"
    fi
    
    if [[ -n "${GITHUB_REPO_OWNER:-}" ]]; then
        log_ok "  GITHUB_REPO_OWNER: ${GITHUB_REPO_OWNER}"
    else
        log_err "  GITHUB_REPO_OWNER not set"
    fi
    
    if [[ -n "${GITHUB_REPO_NAME:-}" ]]; then
        log_ok "  GITHUB_REPO_NAME: ${GITHUB_REPO_NAME}"
    else
        log_warn "  GITHUB_REPO_NAME not set (default: Q250-V3-Opti)"
    fi
else
    log_err "  $ENV_FILE not found"
    log_err "  Copy from .env.aws-runner.template and fill in values"
fi

# --- Check 5: Repository Access ---
log_info "Check 5: Repository Access Test"
if [[ -n "${GITHUB_PAT:-}" && -n "${GITHUB_REPO_OWNER:-}" && -n "${GITHUB_REPO_NAME:-}" ]]; then
    REPO_URL="https://api.github.com/repos/${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}"
    if curl -s -H "Authorization: token $GITHUB_PAT" "$REPO_URL" | grep -q '"full_name"'; then
        log_ok "  Repository accessible: ${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}"
    else
        log_err "  Cannot access repository ${GITHUB_REPO_OWNER}/${GITHUB_REPO_NAME}"
        log_err "  Check PAT has 'repo' scope and you have admin access"
    fi
fi

# --- Check 6: Required Tools ---
log_info "Check 6: Required Tools"
for tool in aws jq curl; do
    if command -v $tool &>/dev/null; then
        log_ok "  $tool: $(which $tool)"
    else
        log_err "  $tool not found"
    fi
done

# --- Summary ---
echo ""
echo "============================================================"
echo "  Verification Complete"
echo "============================================================"
echo ""
echo "Next steps:"
echo "  1. Fix any [ERR] items above"
echo "  2. Run: source /Users/amaster/Q250-V3-Opti/.env.aws-runner"
echo "  3. Provision instance: ./scripts/aws/provision_g5_instance.sh"
echo "  4. SSH to instance and run: ./scripts/aws/setup_ci_runner.sh"
echo ""
echo "Full guide: /Users/amaster/Q250-V3-Opti/AWS_CI_RUNNER_SETUP.md"