#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Create Security Group and IAM Instance Profile for g5.xlarge
# Track A: AWS g5.xlarge (A10G, sm_86) Functional DoD Validation
# =============================================================================
# This script creates:
# 1. Security group allowing inbound HTTPS (443) from GitHub Actions IP ranges
#    and SSH (22) from approved admin CIDR only
# 2. IAM role/instance profile with ECR, S3, CloudWatch permissions
# Both resources tagged with project identifiers
# Outputs: Security Group ID and IAM Instance Profile ARN
# =============================================================================
set -euo pipefail

# --- Configuration -----------------------------------------------------------
SECURITY_GROUP_NAME="${SECURITY_GROUP_NAME:-q250-g5-functional-dod-sg}"
IAM_ROLE_NAME="${IAM_ROLE_NAME:-q250-g5-functional-dod-instance-role}"
IAM_INSTANCE_PROFILE_NAME="${IAM_INSTANCE_PROFILE_NAME:-q250-v3-opti-prod-g5-instance-profile}"
VPC_ID="${VPC_ID:-}"  # Optional: specify VPC, otherwise use default
REGION="${AWS_DEFAULT_REGION:-us-east-1}"
ADMIN_CIDR="${ADMIN_CIDR:-}"  # REQUIRED: admin SSH access CIDR
DRY_RUN="${DRY_RUN:-false}"

# Project tags
PROJECT_TAG="Q250-V3-Opti"
PURPOSE_TAG="Track-A-Functional-DoD"
ENVIRONMENT_TAG="validation"
GPU_TAG="A10G"
ARCH_TAG="sm_86"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Create Security Group and IAM Instance Profile for Q250-V3-Opti
AWS g5.xlarge (A10G, sm_86) Track A Functional DoD validation.

OPTIONS:
    --admin-cidr CIDR          Admin CIDR for SSH access (REQUIRED, e.g., 203.0.113.10/32)
    --region REGION            AWS region (default: us-east-1 or AWS_DEFAULT_REGION)
    --vpc-id VPC_ID            VPC ID (default: default VPC in region)
    --sg-name NAME             Security group name (default: q250-g5-functional-dod-sg)
    --role-name NAME           IAM role name (default: q250-g5-functional-dod-instance-role)
    --profile-name NAME        Instance profile name (default: q250-v3-opti-prod-g5-instance-profile)
    --dry-run                  Validate config without creating resources
    -h, --help                 Show this help

ENV VARS:
    ADMIN_CIDR                          Required: CIDR for SSH ingress (e.g., 203.0.113.10/32)
    AWS_DEFAULT_REGION                  AWS region
    VPC_ID, SECURITY_GROUP_NAME         Override defaults
    IAM_ROLE_NAME, IAM_INSTANCE_PROFILE_NAME  Override defaults

EXAMPLES:
    $0 --admin-cidr 203.0.113.10/32                     # Single admin IP
    $0 --admin-cidr "10.0.0.0/8,203.0.113.10/32"       # Multiple CIDRs (comma-separated)
    $0 --admin-cidr 203.0.113.10/32 --dry-run           # Validate only

NOTES:
    - ADMIN_CIDR must be provided by stakeholder (security requirement)
    - Security group allows:
        * TCP port 22 (SSH) from ADMIN_CIDR only
        * TCP port 443 (HTTPS) from GitHub Actions IP ranges (for webhook/callback)
        * All outbound (for runner to reach GitHub, ECR, S3, CloudWatch)
    - IAM profile includes: ECR Read, S3 Read/Write, CloudWatch Logs/Metrics
    - Resources tagged with Project=Q250-V3-Opti, Purpose=Track-A-Functional-DoD
EOF
}

# --- Argument parsing --------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --admin-cidr) ADMIN_CIDR="$2"; shift 2 ;;
        --region) REGION="$2"; shift 2 ;;
        --vpc-id) VPC_ID="$2"; shift 2 ;;
        --sg-name) SECURITY_GROUP_NAME="$2"; shift 2 ;;
        --role-name) IAM_ROLE_NAME="$2"; shift 2 ;;
        --profile-name) IAM_INSTANCE_PROFILE_NAME="$2"; shift 2 ;;
        --dry-run) DRY_RUN=true; shift ;;
        -h|--help) usage; exit 0 ;;
        *) log_err "Unknown option: $1"; usage; exit 1 ;;
    esac
done

# --- Validation --------------------------------------------------------------
if [[ -z "${ADMIN_CIDR}" ]]; then
    log_err "ADMIN_CIDR is required. Use --admin-cidr or set ADMIN_CIDR env var."
    log_err "This must be provided by the stakeholder (security requirement)."
    exit 1
fi

if ! command -v aws &>/dev/null; then
    log_err "AWS CLI not found. Install: https://aws.amazon.com/cli/"
    exit 1
fi

if ! command -v jq &>/dev/null; then
    log_err "jq not found. Install: https://jqlang.github.io/jq/"
    exit 1
fi

# Check AWS credentials
if ! aws sts get-caller-identity --region "${REGION}" &>/dev/null; then
    log_err "AWS credentials not configured or invalid for region ${REGION}"
    log_err "  Run: aws configure"
    exit 1
fi
log_ok "AWS credentials valid for region ${REGION}"

# --- Find VPC ----------------------------------------------------------------
if [[ -z "${VPC_ID}" ]]; then
    log_info "Finding default VPC in ${REGION}..."
    VPC_ID=$(aws ec2 describe-vpcs \
        --region "${REGION}" \
        --filters "Name=is-default,Values=true" \
        --query 'Vpcs[0].VpcId' \
        --output text 2>/dev/null || echo "None")

    if [[ -z "${VPC_ID}" || "${VPC_ID}" == "None" ]]; then
        log_err "No default VPC found in ${REGION}. Specify --vpc-id explicitly."
        exit 1
    fi
    log_ok "Using default VPC: ${VPC_ID}"
else
    # Verify VPC exists
    if ! aws ec2 describe-vpcs --region "${REGION}" --vpc-ids "${VPC_ID}" &>/dev/null; then
        log_err "VPC ${VPC_ID} not found in ${REGION}"
        exit 1
    fi
    log_ok "Using specified VPC: ${VPC_ID}"
fi

# --- Parse CIDR(s) -----------------------------------------------------------
# Support comma-separated CIDRs for admin access
IFS=',' read -ra ADMIN_CIDR_ARRAY <<< "${ADMIN_CIDR}"
log_info "Approved admin CIDR(s) for SSH access:"
for cidr in "${ADMIN_CIDR_ARRAY[@]}"; do
    log_info "  - ${cidr}"
done

# --- GitHub Actions IP Ranges (for inbound HTTPS/webhook) --------------------
# These are from https://api.github.com/meta "actions" array
# Large CIDR blocks used by GitHub Actions runners
GITHUB_ACTIONS_CIDRS=(
    "4.148.0.0/16"
    "4.149.0.0/18"
    "4.149.64.0/19"
    "4.149.96.0/19"
    "4.149.128.0/17"
    "4.150.0.0/18"
    "4.150.64.0/18"
    "4.150.128.0/18"
    "4.150.192.0/19"
    "4.150.224.0/19"
    "4.151.0.0/16"
    "4.152.0.0/15"
    "4.154.0.0/15"
    "4.156.0.0/15"
    "4.172.0.0/15"
    "4.174.0.0/16"
    "4.175.0.0/16"
    "4.180.0.0/16"
    "4.204.0.0/15"
    "4.206.0.0/16"
    "4.207.0.0/16"
    "4.208.0.0/15"
    "4.210.0.0/17"
    "4.210.128.0/17"
    "4.227.0.0/17"
    "4.227.128.0/17"
    "4.229.0.0/17"
    "4.229.128.0/17"
    "4.231.0.0/17"
    "4.231.128.0/17"
    "4.236.0.0/17"
    "4.236.128.0/17"
    "4.239.0.0/17"
    "4.239.128.0/17"
    "4.242.0.0/17"
    "4.242.128.0/17"
    "4.245.0.0/17"
    "4.245.128.0/17"
    "4.246.0.0/17"
    "4.246.128.0/17"
    "4.248.0.0/17"
    "4.248.128.0/17"
    "4.249.0.0/17"
    "4.249.128.0/17"
    "4.255.0.0/17"
    "4.255.128.0/17"
    "9.129.0.0/23"
    "9.129.2.0/23"
    "9.129.4.0/23"
    "9.129.6.0/23"
    "9.129.8.0/23"
    "9.129.10.0/23"
    "9.129.12.0/23"
    "9.129.14.0/23"
    "9.129.16.0/22"
    "9.129.20.0/23"
    "9.129.24.0/23"
)

# Also include hooks ranges for webhook callbacks
GITHUB_HOOKS_CIDRS=(
    "9.234.106.48/28"
    "9.234.98.160/28"
    "9.234.98.176/28"
    "192.30.252.0/22"
    "185.199.108.0/22"
    "140.82.112.0/20"
    "143.55.64.0/20"
)

# GitLab.com IP ranges (for completeness)
GITLAB_CIDRS=(
    "34.74.90.64/28"
    "34.74.226.0/24"
)

log_info "GitHub Actions CIDRs: ${#GITHUB_ACTIONS_CIDRS[@]} ranges"
log_info "GitHub Hooks CIDRs: ${#GITHUB_HOOKS_CIDRS[@]} ranges"
log_info "GitLab CIDRs: ${#GITLAB_CIDRS[@]} ranges"

# --- IAM Policy Document -----------------------------------------------------
IAM_POLICY_DOC=$(cat <<'POLICY_EOF'
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecr:GetAuthorizationToken",
        "ecr:BatchCheckLayerAvailability",
        "ecr:GetDownloadUrlForLayer",
        "ecr:BatchGetImage",
        "ecr:DescribeImages",
        "ecr:DescribeRepositories",
        "ecr:ListImages"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "s3:GetObject",
        "s3:PutObject",
        "s3:DeleteObject",
        "s3:ListBucket",
        "s3:GetBucketLocation",
        "s3:ListAllMyBuckets"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "cloudwatch:PutMetricData",
        "cloudwatch:GetMetricStatistics",
        "cloudwatch:ListMetrics",
        "logs:CreateLogGroup",
        "logs:CreateLogStream",
        "logs:PutLogEvents",
        "logs:DescribeLogGroups",
        "logs:DescribeLogStreams"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "ssm:GetParameter",
        "ssm:GetParameters",
        "ssm:GetParametersByPath",
        "secretsmanager:GetSecretValue",
        "secretsmanager:DescribeSecret"
      ],
      "Resource": "*"
    }
  ]
}
POLICY_EOF
)

# --- Trust Policy for EC2 ----------------------------------------------------
TRUST_POLICY_DOC=$(cat <<'TRUST_EOF'
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Service": "ec2.amazonaws.com"
      },
      "Action": "sts:AssumeRole"
    }
  ]
}
TRUST_EOF
)

# --- Tag specification -------------------------------------------------------
TAGS_JSON=$(cat <<TAGS_EOF
[
  {"Key": "Project", "Value": "${PROJECT_TAG}"},
  {"Key": "Purpose", "Value": "${PURPOSE_TAG}"},
  {"Key": "Environment", "Value": "${ENVIRONMENT_TAG}"},
  {"Key": "GPU", "Value": "${GPU_TAG}"},
  {"Key": "Arch", "Value": "${ARCH_TAG}"},
  {"Key": "ManagedBy", "Value": "hermes-devops"}
]
TAGS_EOF
)

# =============================================================================
# MAIN EXECUTION
# =============================================================================

log_info "================================================================="
log_info "Q250-V3-Opti: Create g5.xlarge Network & IAM Resources (Track A)"
log_info "Region: ${REGION}"
log_info "VPC: ${VPC_ID}"
log_info "Security Group: ${SECURITY_GROUP_NAME}"
log_info "IAM Role: ${IAM_ROLE_NAME}"
log_info "Instance Profile: ${IAM_INSTANCE_PROFILE_NAME}"
log_info "Dry Run: ${DRY_RUN}"
log_info "================================================================="

# -----------------------------------------------------------------------------
# 1. CREATE SECURITY GROUP
# -----------------------------------------------------------------------------
log_info "--- Creating Security Group: ${SECURITY_GROUP_NAME} ---"

# Check if security group already exists
EXISTING_SG_ID=$(aws ec2 describe-security-groups \
    --region "${REGION}" \
    --filters "Name=group-name,Values=${SECURITY_GROUP_NAME}" "Name=vpc-id,Values=${VPC_ID}" \
    --query 'SecurityGroups[0].GroupId' \
    --output text 2>/dev/null || echo "None")

if [[ -n "${EXISTING_SG_ID}" && "${EXISTING_SG_ID}" != "None" ]]; then
    log_warn "Security group already exists: ${EXISTING_SG_ID}"
    SG_ID="${EXISTING_SG_ID}"
else
    if [[ "${DRY_RUN}" == "true" ]]; then
        log_info "[DRY RUN] Would create security group: ${SECURITY_GROUP_NAME}"
        SG_ID="sg-dryrun"
    else
        log_info "Creating security group..."
        SG_ID=$(aws ec2 create-security-group \
            --region "${REGION}" \
            --group-name "${SECURITY_GROUP_NAME}" \
            --description "Q250-V3-Opti g5.xlarge Track A - HTTPS from GitHub/GitLab, SSH from admin CIDR" \
            --vpc-id "${VPC_ID}" \
            --tag-specifications "ResourceType=security-group,Tags=${TAGS_JSON}" \
            --query 'GroupId' --output text)
        log_ok "Security group created: ${SG_ID}"
    fi
fi

# -----------------------------------------------------------------------------
# 2. ADD INGRESS RULES
# -----------------------------------------------------------------------------
if [[ "${DRY_RUN}" == "true" ]]; then
    log_info "[DRY RUN] Would add SSH ingress rules for admin CIDRs: ${ADMIN_CIDR}"
    log_info "[DRY RUN] Would add HTTPS ingress rules for GitHub Actions CIDRs (${#GITHUB_ACTIONS_CIDRS[@]} ranges)"
    log_info "[DRY RUN] Would add HTTPS ingress rules for GitHub Hooks CIDRs (${#GITHUB_HOOKS_CIDRS[@]} ranges)"
    log_info "[DRY RUN] Would add HTTPS ingress rules for GitLab CIDRs (${#GITLAB_CIDRS[@]} ranges)"
    log_info "[DRY RUN] Would add allow-all egress rule"
else
    log_info "Adding SSH ingress rules from approved admin CIDR(s)..."

    for cidr in "${ADMIN_CIDR_ARRAY[@]}"; do
        # Trim whitespace
        cidr=$(echo "${cidr}" | xargs)

        # Check if rule already exists
        RULE_EXISTS=$(aws ec2 describe-security-group-rules \
            --region "${REGION}" \
            --filters "Name=group-id,Values=${SG_ID}" \
            --query "SecurityGroupRules[?IsEgress==\`false\` && FromPort==\`22\` && ToPort==\`22\` && CidrIpv4==\`${cidr}\`].SecurityGroupRuleId" \
            --output text 2>/dev/null || echo "")

        if [[ -n "${RULE_EXISTS}" ]]; then
            log_ok "SSH ingress rule already exists for ${cidr} (rule: ${RULE_EXISTS})"
        else
            aws ec2 authorize-security-group-ingress \
                --region "${REGION}" \
                --group-id "${SG_ID}" \
                --protocol tcp \
                --port 22 \
                --cidr "${cidr}" \
                --output text >/dev/null
            log_ok "Added SSH ingress rule for ${cidr}"
        fi
    done

    # Add HTTPS ingress from GitHub Actions CIDRs
    log_info "Adding HTTPS (443) ingress rules from GitHub Actions IP ranges..."
    for cidr in "${GITHUB_ACTIONS_CIDRS[@]}"; do
        RULE_EXISTS=$(aws ec2 describe-security-group-rules \
            --region "${REGION}" \
            --filters "Name=group-id,Values=${SG_ID}" \
            --query "SecurityGroupRules[?IsEgress==\`false\` && FromPort==\`443\` && ToPort==\`443\` && CidrIpv4==\`${cidr}\`].SecurityGroupRuleId" \
            --output text 2>/dev/null || echo "")

        if [[ -n "${RULE_EXISTS}" ]]; then
            log_ok "HTTPS ingress rule already exists for ${cidr} (rule: ${RULE_EXISTS})"
        else
            aws ec2 authorize-security-group-ingress \
                --region "${REGION}" \
                --group-id "${SG_ID}" \
                --protocol tcp \
                --port 443 \
                --cidr "${cidr}" \
                --output text >/dev/null 2>&1 || log_warn "Failed to add rule for ${cidr} (may already exist)"
            log_ok "Added HTTPS ingress rule for ${cidr}"
        fi
    done

    # Add HTTPS ingress from GitHub Hooks CIDRs
    log_info "Adding HTTPS (443) ingress rules from GitHub Hooks IP ranges..."
    for cidr in "${GITHUB_HOOKS_CIDRS[@]}"; do
        RULE_EXISTS=$(aws ec2 describe-security-group-rules \
            --region "${REGION}" \
            --filters "Name=group-id,Values=${SG_ID}" \
            --query "SecurityGroupRules[?IsEgress==\`false\` && FromPort==\`443\` && ToPort==\`443\` && CidrIpv4==\`${cidr}\`].SecurityGroupRuleId" \
            --output text 2>/dev/null || echo "")

        if [[ -n "${RULE_EXISTS}" ]]; then
            log_ok "HTTPS ingress rule already exists for ${cidr} (rule: ${RULE_EXISTS})"
        else
            aws ec2 authorize-security-group-ingress \
                --region "${REGION}" \
                --group-id "${SG_ID}" \
                --protocol tcp \
                --port 443 \
                --cidr "${cidr}" \
                --output text >/dev/null 2>&1 || log_warn "Failed to add rule for ${cidr} (may already exist)"
            log_ok "Added HTTPS ingress rule for ${cidr}"
        fi
    done

    # Add HTTPS ingress from GitLab CIDRs
    log_info "Adding HTTPS (443) ingress rules from GitLab IP ranges..."
    for cidr in "${GITLAB_CIDRS[@]}"; do
        RULE_EXISTS=$(aws ec2 describe-security-group-rules \
            --region "${REGION}" \
            --filters "Name=group-id,Values=${SG_ID}" \
            --query "SecurityGroupRules[?IsEgress==\`false\` && FromPort==\`443\` && ToPort==\`443\` && CidrIpv4==\`${cidr}\`].SecurityGroupRuleId" \
            --output text 2>/dev/null || echo "")

        if [[ -n "${RULE_EXISTS}" ]]; then
            log_ok "HTTPS ingress rule already exists for ${cidr} (rule: ${RULE_EXISTS})"
        else
            aws ec2 authorize-security-group-ingress \
                --region "${REGION}" \
                --group-id "${SG_ID}" \
                --protocol tcp \
                --port 443 \
                --cidr "${cidr}" \
                --output text >/dev/null 2>&1 || log_warn "Failed to add rule for ${cidr} (may already exist)"
            log_ok "Added HTTPS ingress rule for ${cidr}"
        fi
    done

    # Add allow-all egress
    log_info "Adding allow-all egress rule..."
    aws ec2 authorize-security-group-egress \
        --region "${REGION}" \
        --group-id "${SG_ID}" \
        --protocol -1 \
        --cidr 0.0.0.0/0 \
        --output text >/dev/null 2>&1 || log_warn "Egress rule may already exist"
    log_ok "Egress rule configured (allow all outbound)"

    # Verify rules
    log_info "Verifying security group rules..."
    aws ec2 describe-security-groups \
        --region "${REGION}" \
        --group-ids "${SG_ID}" \
        --query 'SecurityGroups[0].IpPermissions[?FromPort==`22` || FromPort==`443`].[FromPort,ToPort,IpProtocol,IpRanges[].CidrIp]' \
        --output table
fi

# -----------------------------------------------------------------------------
# 3. CREATE IAM ROLE
# -----------------------------------------------------------------------------
log_info "--- Creating IAM Role: ${IAM_ROLE_NAME} ---"

EXISTING_ROLE_ARN=$(aws iam get-role \
    --role-name "${IAM_ROLE_NAME}" \
    --query 'Role.Arn' \
    --output text 2>/dev/null || echo "None")

if [[ -n "${EXISTING_ROLE_ARN}" && "${EXISTING_ROLE_ARN}" != "None" ]]; then
    log_warn "IAM role already exists: ${EXISTING_ROLE_ARN}"
    ROLE_ARN="${EXISTING_ROLE_ARN}"
else
    if [[ "${DRY_RUN}" == "true" ]]; then
        log_info "[DRY RUN] Would create IAM role: ${IAM_ROLE_NAME}"
        ROLE_ARN="arn:aws:iam::123456789012:role/${IAM_ROLE_NAME}"
    else
        log_info "Creating IAM role with EC2 trust policy..."
        ROLE_ARN=$(aws iam create-role \
            --role-name "${IAM_ROLE_NAME}" \
            --assume-role-policy-document "${TRUST_POLICY_DOC}" \
            --description "Q250-V3-Opti g5.xlarge Track A instance role for ECR, S3, CloudWatch, Secrets Manager" \
            --tags Key=Project,Value="${PROJECT_TAG}" Key=Purpose,Value="${PURPOSE_TAG}" Key=Environment,Value="${ENVIRONMENT_TAG}" Key=GPU,Value="${GPU_TAG}" Key=Arch,Value="${ARCH_TAG}" Key=ManagedBy,Value=hermes-devops \
            --query 'Role.Arn' --output text)
        log_ok "IAM role created: ${ROLE_ARN}"
    fi
fi

# -----------------------------------------------------------------------------
# 4. CREATE/ATTACH IAM POLICY
# -----------------------------------------------------------------------------
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
POLICY_NAME="${IAM_ROLE_NAME}-policy"
POLICY_ARN="arn:aws:iam::${ACCOUNT_ID}:policy/${POLICY_NAME}"

EXISTING_POLYCY_ARN=$(aws iam get-policy \
    --policy-arn "${POLICY_ARN}" \
    --query 'Policy.Arn' \
    --output text 2>/dev/null || echo "None")

if [[ -n "${EXISTING_POLICY_ARN}" && "${EXISTING_POLICY_ARN}" != "None" ]]; then
    log_warn "IAM policy already exists: ${EXISTING_POLICY_ARN}"
else
    if [[ "${DRY_RUN}" == "true" ]]; then
        log_info "[DRY RUN] Would create IAM policy: ${POLICY_NAME}"
    else
        log_info "Creating IAM policy for ECR, S3, CloudWatch, Secrets Manager access..."
        aws iam create-policy \
            --policy-name "${POLICY_NAME}" \
            --policy-document "${IAM_POLICY_DOC}" \
            --description "Q250-V3-Opti g5.xlarge permissions: ECR Read, S3 Read/Write, CloudWatch Logs/Metrics, Secrets Manager" \
            --tags Key=Project,Value="${PROJECT_TAG}" Key=Purpose,Value="${PURPOSE_TAG}" >/dev/null
        log_ok "IAM policy created: ${POLICY_ARN}"
    fi
fi

# Attach policy to role
if [[ "${DRY_RUN}" == "true" ]]; then
    log_info "[DRY RUN] Would attach policy ${POLICY_ARN} to role ${IAM_ROLE_NAME}"
else
    log_info "Attaching policy to role..."
    aws iam attach-role-policy \
        --role-name "${IAM_ROLE_NAME}" \
        --policy-arn "${POLICY_ARN}" 2>/dev/null || log_warn "Policy may already be attached"
    log_ok "Policy attached to role"
fi

# -----------------------------------------------------------------------------
# 5. CREATE INSTANCE PROFILE
# -----------------------------------------------------------------------------
log_info "--- Creating Instance Profile: ${IAM_INSTANCE_PROFILE_NAME} ---"

EXISTING_PROFILE_ARN=$(aws iam get-instance-profile \
    --instance-profile-name "${IAM_INSTANCE_PROFILE_NAME}" \
    --query 'InstanceProfile.Arn' \
    --output text 2>/dev/null || echo "None")

if [[ -n "${EXISTING_PROFILE_ARN}" && "${EXISTING_PROFILE_ARN}" != "None" ]]; then
    log_warn "Instance profile already exists: ${EXISTING_PROFILE_ARN}"
    PROFILE_ARN="${EXISTING_PROFILE_ARN}"
else
    if [[ "${DRY_RUN}" == "true" ]]; then
        log_info "[DRY RUN] Would create instance profile: ${IAM_INSTANCE_PROFILE_NAME}"
        PROFILE_ARN="arn:aws:iam::123456789012:instance-profile/${IAM_INSTANCE_PROFILE_NAME}"
    else
        log_info "Creating instance profile..."
        PROFILE_ARN=$(aws iam create-instance-profile \
            --instance-profile-name "${IAM_INSTANCE_PROFILE_NAME}" \
            --tags Key=Project,Value="${PROJECT_TAG}" Key=Purpose,Value="${PURPOSE_TAG}" Key=Environment,Value="${ENVIRONMENT_TAG}" Key=GPU,Value="${GPU_TAG}" Key=Arch,Value="${ARCH_TAG}" Key=ManagedBy,Value=hermes-devops \
            --query 'InstanceProfile.Arn' --output text)
        log_ok "Instance profile created: ${PROFILE_ARN}"
    fi
fi

# Add role to instance profile
if [[ "${DRY_RUN}" == "true" ]]; then
    log_info "[DRY RUN] Would add role ${IAM_ROLE_NAME} to instance profile ${IAM_INSTANCE_PROFILE_NAME}"
else
    log_info "Adding role to instance profile..."
    aws iam add-role-to-instance-profile \
        --instance-profile-name "${IAM_INSTANCE_PROFILE_NAME}" \
        --role-name "${IAM_ROLE_NAME}" 2>/dev/null || log_warn "Role may already be in profile"
    log_ok "Role added to instance profile"

    # Wait for propagation
    log_info "Waiting for IAM propagation..."
    sleep 10
fi

# -----------------------------------------------------------------------------
# 6. OUTPUT RESULTS
# -----------------------------------------------------------------------------
echo ""
echo "================================================================="
echo "  Q250-V3-Opti g5.xlarge Network & IAM Resources Created (Track A)"
echo "================================================================="
echo "  Region:              ${REGION}"
echo "  VPC ID:              ${VPC_ID}"
echo ""
echo "  Security Group:"
echo "    Name:              ${SECURITY_GROUP_NAME}"
echo "    ID:                ${SG_ID}"
echo "    SSH Ingress:       ${ADMIN_CIDR} (TCP/22 only)"
echo "    HTTPS Ingress:     GitHub Actions + Hooks + GitLab CIDRs (TCP/443)"
echo "    Egress:            All (0.0.0.0/0)"
echo ""
echo "  IAM Instance Profile:"
echo "    Role Name:         ${IAM_ROLE_NAME}"
echo "    Role ARN:          ${ROLE_ARN}"
echo "    Profile Name:      ${IAM_INSTANCE_PROFILE_NAME}"
echo "    Profile ARN:       ${PROFILE_ARN}"
echo "    Permissions:       ECR Read, S3 Read/Write, CloudWatch Logs/Metrics, Secrets Manager"
echo ""
echo "  Tags Applied:"
echo "    Project:           ${PROJECT_TAG}"
echo "    Purpose:           ${PURPOSE_TAG}"
echo "    Environment:       ${ENVIRONMENT_TAG}"
echo "    GPU:               ${GPU_TAG}"
echo "    Arch:              ${ARCH_TAG}"
echo "    ManagedBy:         hermes-devops"
echo "================================================================="

# Save outputs for downstream tasks
OUTPUT_FILE="/tmp/q250_g5_network_iam_output.sh"
cat > "${OUTPUT_FILE}" <<EOF
export Q250_G5_SG_ID="${SG_ID}"
export Q250_G5_SG_NAME="${SECURITY_GROUP_NAME}"
export Q250_G5_IAM_ROLE_NAME="${IAM_ROLE_NAME}"
export Q250_G5_IAM_ROLE_ARN="${ROLE_ARN}"
export Q250_G5_IAM_PROFILE_NAME="${IAM_INSTANCE_PROFILE_NAME}"
export Q250_G5_IAM_PROFILE_ARN="${PROFILE_ARN}"
export Q250_G5_VPC_ID="${VPC_ID}"
export Q250_G5_REGION="${REGION}"
export Q250_G5_ADMIN_CIDR="${ADMIN_CIDR}"
EOF
log_ok "Outputs saved to ${OUTPUT_FILE}"

# Also save to project directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_OUTPUT="${SCRIPT_DIR}/.g5_network_iam_output"
cat > "${PROJECT_OUTPUT}" <<EOF
SG_ID="${SG_ID}"
SG_NAME="${SECURITY_GROUP_NAME}"
IAM_ROLE_NAME="${IAM_ROLE_NAME}"
IAM_ROLE_ARN="${ROLE_ARN}"
IAM_PROFILE_NAME="${IAM_INSTANCE_PROFILE_NAME}"
IAM_PROFILE_ARN="${PROFILE_ARN}"
VPC_ID="${VPC_ID}"
REGION="${REGION}"
ADMIN_CIDR="${ADMIN_CIDR}"
PROVISIONED_AT="$(date -u '+%Y-%m-%d %H:%M:%S UTC')"
EOF
log_ok "Outputs saved to project: ${PROJECT_OUTPUT}"

echo ""
echo "Next steps:"
echo "  1. Use SG_ID (${SG_ID}) and IAM_PROFILE_NAME (${IAM_INSTANCE_PROFILE_NAME}) in provision_g5_instance.sh"
echo "  2. Or set env vars: SECURITY_GROUP_NAME=${SECURITY_GROUP_NAME} IAM_INSTANCE_PROFILE=${IAM_INSTANCE_PROFILE_NAME}"
echo "  3. Run: ./scripts/aws/provision_g5_instance.sh --region ${REGION} --spot-price 0.50"

exit 0