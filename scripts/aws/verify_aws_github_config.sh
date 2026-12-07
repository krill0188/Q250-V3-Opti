#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Verify AWS Credentials and GitHub PAT Configuration
# Validates secrets stored in AWS Secrets Manager (not local files)
# Run this to validate your setup before provisioning
# =============================================================================
set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'
log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

# Configuration
SECRETS_PREFIX="${SECRETS_PREFIX:-hermes/g5xlarge}"
AWS_CREDENTIALS_SECRET="${SECRETS_PREFIX}/aws-credentials"
GITHUB_PAT_SECRET="${SECRETS_PREFIX}/github-pat"
AWS_REGION="${AWS_REGION:-us-east-1}"
IAM_INSTANCE_PROFILE="${IAM_INSTANCE_PROFILE:-q250-v3-opti-prod-g5-instance-profile}"

echo "============================================================"
echo "  Q250-V3-Opti AWS/GitHub Configuration Verification"
echo "  Using AWS Secrets Manager: ${SECRETS_PREFIX}"
echo "============================================================"
echo ""

# --- Check 1: AWS CLI and Credentials for Secrets Manager Access ---
log_info "Check 1: AWS CLI and Credentials for Secrets Manager Access"
if command -v aws &>/dev/null; then
    log_ok "  AWS CLI: $(which aws)"
    
    # Check if we can authenticate (uses local AWS config or instance profile)
    if aws sts get-caller-identity --region "${AWS_REGION}" &>/dev/null; then
        ACCOUNT=$(aws sts get-caller-identity --query Account --output text --region "${AWS_REGION}" 2>/dev/null)
        ARN=$(aws sts get-caller-identity --query Arn --output text --region "${AWS_REGION}" 2>/dev/null)
        log_ok "  AWS credentials valid"
        log_ok "  Account: ${ACCOUNT}"
        log_ok "  Identity: ${ARN}"
    else
        log_err "  AWS credentials invalid or not configured"
        log_err "  Run: aws configure (for local) or ensure instance profile is attached"
    fi
else
    log_err "  AWS CLI not installed"
    log_err "  Install: https://aws.amazon.com/cli/"
fi

# --- Check 2: Secrets Manager Access ---
log_info "Check 2: AWS Secrets Manager Access"
if command -v aws &>/dev/null && aws sts get-caller-identity --region "${AWS_REGION}" &>/dev/null; then
    if aws secretsmanager describe-secret --secret-id "${AWS_CREDENTIALS_SECRET}" --region "${AWS_REGION}" &>/dev/null; then
        log_ok "  AWS credentials secret accessible: ${AWS_CREDENTIALS_SECRET}"
    else
        log_err "  AWS credentials secret NOT accessible: ${AWS_CREDENTIALS_SECRET}"
        log_err "  Ensure secret exists and credentials have secretsmanager:DescribeSecret permission"
    fi
    
    if aws secretsmanager describe-secret --secret-id "${GITHUB_PAT_SECRET}" --region "${AWS_REGION}" &>/dev/null; then
        log_ok "  GitHub PAT secret accessible: ${GITHUB_PAT_SECRET}"
    else
        log_err "  GitHub PAT secret NOT accessible: ${GITHUB_PAT_SECRET}"
        log_err "  Ensure secret exists and credentials have secretsmanager:DescribeSecret permission"
    fi
else
    log_warn "  Skipping Secrets Manager checks (no valid AWS credentials)"
fi

# --- Check 3: Secret Structure Validation (fail fast) ---
log_info "Check 3: Secret Structure Validation"
if command -v aws &>/dev/null && aws sts get-caller-identity --region "${AWS_REGION}" &>/dev/null; then
    # Validate AWS credentials secret structure
    AWS_CREDS_JSON=$(aws secretsmanager get-secret-value --secret-id "${AWS_CREDENTIALS_SECRET}" --region "${AWS_REGION}" --query 'SecretString' --output text 2>/dev/null || true)
    if [[ -z "${AWS_CREDS_JSON}" || "${AWS_CREDS_JSON}" == "None" ]]; then
        log_err "  AWS credentials secret value empty or not retrievable"
    elif echo "${AWS_CREDS_JSON}" | jq -e '.access_key_id and .secret_access_key and .region' &>/dev/null; then
        log_ok "  AWS credentials secret structure valid (access_key_id, secret_access_key, region)"
        # Verify key format without exposing values
        ACCESS_KEY=$(echo "${AWS_CREDS_JSON}" | jq -r '.access_key_id')
        if [[ "${ACCESS_KEY}" =~ ^(AKIA|AROA|ARQA|ASIA)[A-Z0-9]{16}$ ]]; then
            log_ok "  AWS Access Key ID format valid"
        else
            log_warn "  AWS Access Key ID format unexpected (not AKIA/AROA/ARQA/ASIA + 16 chars)"
        fi
        SECRET_KEY=$(echo "${AWS_CREDS_JSON}" | jq -r '.secret_access_key')
        if [[ "${SECRET_KEY}" =~ ^[A-Za-z0-9/+=]{40}$ ]]; then
            log_ok "  AWS Secret Access Key format valid"
        else
            log_warn "  AWS Secret Access Key format unexpected (not 40 chars)"
        fi
        REGION=$(echo "${AWS_CREDS_JSON}" | jq -r '.region')
        if [[ "${REGION}" =~ ^[a-z]{2}-[a-z]+-\d+$ ]]; then
            log_ok "  AWS Region format valid: ${REGION}"
        else
            log_warn "  AWS Region format unexpected: ${REGION}"
        fi
    else
        log_err "  AWS credentials secret malformed: missing required fields (access_key_id, secret_access_key, region)"
    fi
    
    # Validate GitHub PAT secret structure
    GITHUB_PAT_JSON=$(aws secretsmanager get-secret-value --secret-id "${GITHUB_PAT_SECRET}" --region "${AWS_REGION}" --query 'SecretString' --output text 2>/dev/null || true)
    if [[ -z "${GITHUB_PAT_JSON}" || "${GITHUB_PAT_JSON}" == "None" ]]; then
        log_err "  GitHub PAT secret value empty or not retrievable"
    elif echo "${GITHUB_PAT_JSON}" | jq -e '.pat and .scope' &>/dev/null; then
        log_ok "  GitHub PAT secret structure valid (pat, scope)"
        PAT=$(echo "${GITHUB_PAT_JSON}" | jq -r '.pat')
        if [[ "${PAT}" =~ ^ghp_[A-Za-z0-9]{36}$ ]]; then
            log_ok "  GitHub PAT format valid (classic token)"
        elif [[ "${PAT}" =~ ^github_pat_[A-Za-z0-9_]{82}$ ]]; then
            log_ok "  GitHub PAT format valid (fine-grained token)"
        else
            log_warn "  GitHub PAT format unexpected"
        fi
        SCOPE=$(echo "${GITHUB_PAT_JSON}" | jq -r '.scope')
        log_ok "  GitHub PAT scope: ${SCOPE}"
    else
        log_err "  GitHub PAT secret malformed: missing required fields (pat, scope)"
    fi
else
    log_warn "  Skipping secret structure validation (no valid AWS credentials)"
fi

# --- Check 4: IAM Instance Profile for g5.xlarge ---
log_info "Check 4: IAM Instance Profile for g5.xlarge Provisioning"
if command -v aws &>/dev/null && aws sts get-caller-identity --region "${AWS_REGION}" &>/dev/null; then
    if aws iam get-instance-profile --instance-profile-name "${IAM_INSTANCE_PROFILE}" --region "${AWS_REGION}" &>/dev/null; then
        log_ok "  IAM Instance Profile exists: ${IAM_INSTANCE_PROFILE}"
        ROLE_ARN=$(aws iam get-instance-profile --instance-profile-name "${IAM_INSTANCE_PROFILE}" --query 'InstanceProfile.Roles[0].Arn' --output text --region "${AWS_REGION}" 2>/dev/null)
        log_ok "  Attached role: ${ROLE_ARN}"
    else
        log_err "  IAM Instance Profile NOT found: ${IAM_INSTANCE_PROFILE}"
        log_err "  Deploy secrets infrastructure stack first (CloudFormation: q250-v3-opti-prod-secrets-infra)"
    fi
else
    log_warn "  Skipping IAM Instance Profile check (no valid AWS credentials)"
fi

# --- Check 5: Required Tools ---
log_info "Check 5: Required Tools"
for tool in aws jq curl; do
    if command -v $tool &>/dev/null; then
        log_ok "  $tool: $(which $tool)"
    else
        log_err "  $tool not found"
    fi
done

# --- Check 6: Repository Access (if GitHub PAT is valid) ---
log_info "Check 6: Repository Access Test"
if command -v aws &>/dev/null && aws sts get-caller-identity --region "${AWS_REGION}" &>/dev/null; then
    GITHUB_PAT_JSON=$(aws secretsmanager get-secret-value --secret-id "${GITHUB_PAT_SECRET}" --region "${AWS_REGION}" --query 'SecretString' --output text 2>/dev/null || true)
    if [[ -n "${GITHUB_PAT_JSON}" && "${GITHUB_PAT_JSON}" != "None" ]]; then
        PAT=$(echo "${GITHUB_PAT_JSON}" | jq -r '.pat // empty')
        if [[ -n "${PAT}" ]]; then
            REPO_OWNER="${GITHUB_REPO_OWNER:-krill0188}"
            REPO_NAME="${GITHUB_REPO_NAME:-Q250-V3-Opti}"
            REPO_URL="https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}"
            if curl -s -H "Authorization: token ${PAT}" "${REPO_URL}" | grep -q '"full_name"'; then
                log_ok "  Repository accessible: ${REPO_OWNER}/${REPO_NAME}"
            else
                log_err "  Cannot access repository ${REPO_OWNER}/${REPO_NAME}"
                log_err "  Check PAT has 'repo' scope and you have admin access"
            fi
        else
            log_warn "  Cannot test repository access (PAT not retrieved)"
        fi
    else
        log_warn "  Cannot test repository access (GitHub PAT secret not accessible)"
    fi
else
    log_warn "  Skipping repository access test (no valid AWS credentials)"
fi

# --- Summary ---
echo ""
echo "============================================================"
echo "  Verification Complete"
echo "============================================================"
echo ""
echo "Next steps:"
echo "  1. Fix any [ERR] items above"
echo "  2. Deploy secrets infrastructure if not done: ./infrastructure/secrets/scripts/deploy_secrets_infra.sh"
echo "  3. Onboard secrets: python3 infrastructure/secrets/scripts/onboard_secrets.py --interactive"
echo "  4. Provision instance: ./scripts/aws/provision_g5_instance.sh --validate-secrets"
echo "  5. Provision instance: ./scripts/aws/provision_g5_instance.sh"
echo "  6. SSH to instance and run: ./scripts/aws/setup_ci_runner.sh"
echo ""
echo "Full guide: /Users/amaster/Q250-V3-Opti/AWS_CI_RUNNER_SETUP.md"
