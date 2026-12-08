#!/usr/bin/env bash
# =============================================================================
# Q250-V3-Opti: Create Security Group and IAM Instance Profile for Jetson Orin
# Track B: CloudJetson AGX Orin 64GB (sm_87) provisioning prerequisites
# =============================================================================
# This script creates:
# 1. Security group allowing inbound SSH (port 22) from approved CIDR only
# 2. IAM role/instance profile with SSM, CloudWatch, ECR read permissions
# Both resources tagged with project identifiers
# Outputs: Security Group ID and IAM Instance Profile ARN
# =============================================================================
set -euo pipefail

# --- Configuration -----------------------------------------------------------
SECURITY_GROUP_NAME="${SECURITY_GROUP_NAME:-q250-jetson-orin-sg}"
IAM_ROLE_NAME="${IAM_ROLE_NAME:-q250-jetson-orin-instance-role}"
IAM_INSTANCE_PROFILE_NAME="${IAM_INSTANCE_PROFILE_NAME:-q250-jetson-orin-instance-profile}"
VPC_ID="${VPC_ID:-}"  # Optional: specify VPC, otherwise use default
REGION="${AWS_DEFAULT_REGION:-us-west-2}"
APPROVED_CIDR="${APPROVED_CIDR:-}"  # REQUIRED: must be provided
DRY_RUN="${DRY_RUN:-false}"

# Project tags
PROJECT_TAG="Q250-V3-Opti"
PURPOSE_TAG="Track-B-Target-Characteristic-DoD"
ENVIRONMENT_TAG="validation"
GPU_TAG="AGX-Orin-64GB"
ARCH_TAG="sm_87"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

log_info()  { echo -e "${BLUE}[INFO]${NC}  $*"; }
log_ok()    { echo -e "${GREEN}[OK]${NC}   $*"; }
log_warn()  { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()   { echo -e "${RED}[ERR]${NC}  $*"; }

usage() {
    cat <<EOF
Usage: $0 [OPTIONS]

Create Security Group and IAM Instance Profile for Q250-V3-Opti
CloudJetson AGX Orin 64GB (sm_87) Track B provisioning.

OPTIONS:
    --cidr CIDR              Approved CIDR range for SSH access (REQUIRED)
    --region REGION          AWS region (default: us-west-2 or AWS_DEFAULT_REGION)
    --vpc-id VPC_ID          VPC ID (default: default VPC in region)
    --sg-name NAME           Security group name (default: q250-jetson-orin-sg)
    --role-name NAME         IAM role name (default: q250-jetson-orin-instance-role)
    --profile-name NAME      Instance profile name (default: q250-jetson-orin-instance-profile)
    --dry-run                Validate config without creating resources
    -h, --help               Show this help

ENV VARS:
    APPROVED_CIDR                     Required: CIDR for SSH ingress (e.g., 203.0.113.10/32)
    AWS_DEFAULT_REGION                AWS region
    VPC_ID, SECURITY_GROUP_NAME       Override defaults
    IAM_ROLE_NAME, IAM_INSTANCE_PROFILE_NAME  Override defaults

EXAMPLES:
    $0 --cidr 203.0.113.10/32                     # Single IP
    $0 --cidr "10.0.0.0/8,203.0.113.10/32"       # Multiple CIDRs (comma-separated)
    $0 --cidr 203.0.113.10/32 --dry-run           # Validate only

NOTES:
    - APPROVED_CIDR must be provided by stakeholder (security requirement)
    - Security group allows ONLY TCP port 22 from the approved CIDR(s)
    - IAM profile includes: SSM, CloudWatch Logs/Metrics, ECR Read
    - Resources tagged with Project=Q250-V3-Opti, Purpose=Track-B...
EOF
}

# --- Argument parsing --------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --cidr) APPROVED_CIDR="$2"; shift 2 ;;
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
if [[ -z "${APPROVED_CIDR}" ]]; then
    log_err "APPROVED_CIDR is required. Use --cidr or set APPROVED_CIDR env var."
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
# Support comma-separated CIDRs
IFS=',' read -ra CIDR_ARRAY <<< "${APPROVED_CIDR}"
log_info "Approved CIDR(s) for SSH access:"
for cidr in "${CIDR_ARRAY[@]}"; do
    log_info "  - ${cidr}"
done

# --- IAM Policy Document -----------------------------------------------------
IAM_POLICY_DOC=$(cat <<'POLICY_EOF'
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ssm:DescribeAssociation",
        "ssm:GetDeployablePatchSnapshotForInstance",
        "ssm:GetDocument",
        "ssm:DescribeDocument",
        "ssm:GetManifest",
        "ssm:GetParameter",
        "ssm:GetParameters",
        "ssm:GetParametersByPath",
        "ssm:ListAssociations",
        "ssm:ListInstanceAssociations",
        "ssm:PutInventory",
        "ssm:PutComplianceItems",
        "ssm:PutConfigurePackageResult",
        "ssm:UpdateAssociationStatus",
        "ssm:UpdateInstanceAssociationStatus",
        "ssm:UpdateInstanceInformation"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "ecr:GetAuthorizationToken",
        "ecr:BatchCheckLayerAvailability",
        "ecr:GetDownloadUrlForLayer",
        "ecr:BatchGetImage",
        "ecr:DescribeImages",
        "ecr:DescribeRepositories"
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

log_info "================================================================"
log_info "Q250-V3-Opti: Create Jetson Orin Network & IAM Resources"
log_info "Region: ${REGION}"
log_info "VPC: ${VPC_ID}"
log_info "Security Group: ${SECURITY_GROUP_NAME}"
log_info "IAM Role: ${IAM_ROLE_NAME}"
log_info "Instance Profile: ${IAM_INSTANCE_PROFILE_NAME}"
log_info "Dry Run: ${DRY_RUN}"
log_info "================================================================"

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
            --description "Q250-V3-Opti Jetson Orin Track B - SSH from approved CIDR only" \
            --vpc-id "${VPC_ID}" \
            --tag-specifications "ResourceType=security-group,Tags=${TAGS_JSON}" \
            --query 'GroupId' --output text)
        log_ok "Security group created: ${SG_ID}"
    fi
fi

# -----------------------------------------------------------------------------
# 2. ADD INGRESS RULES (SSH from approved CIDR only)
# -----------------------------------------------------------------------------
if [[ "${DRY_RUN}" == "true" ]]; then
    log_info "[DRY RUN] Would add SSH ingress rules for CIDRs: ${APPROVED_CIDR}"
else
    log_info "Adding SSH ingress rules from approved CIDR(s)..."
    
    for cidr in "${CIDR_ARRAY[@]}"; do
        # Trim whitespace
        cidr=$(echo "${cidr}" | xargs)
        
        # Check if rule already exists
        RULE_EXISTS=$(aws ec2 describe-security-group-rules \
            --region "${REGION}" \
            --filters "Name=group-id,Values=${SG_ID}" \
            --query "SecurityGroupRules[?IsEgress==\`false\` && FromPort==\`22\` && ToPort==\`22\` && CidrIpv4==\`${cidr}\`].SecurityGroupRuleId" \
            --output text 2>/dev/null || echo "")
        
        if [[ -n "${RULE_EXISTS}" ]]; then
            log_ok "Ingress rule already exists for ${cidr} (rule: ${RULE_EXISTS})"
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
    
    # Verify rules
    log_info "Verifying security group rules..."
    aws ec2 describe-security-groups \
        --region "${REGION}" \
        --group-ids "${SG_ID}" \
        --query 'SecurityGroups[0].IpPermissions[?FromPort==`22`].[FromPort,ToPort,IpProtocol,IpRanges[].CidrIp]' \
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
            --description "Q250-V3-Opti Jetson Orin Track B instance role for SSM, CloudWatch, ECR" \
            --tags Key=Project,Value="${PROJECT_TAG}" Key=Purpose,Value="${PURPOSE_TAG}" Key=Environment,Value="${ENVIRONMENT_TAG}" Key=GPU,Value="${GPU_TAG}" Key=Arch,Value="${ARCH_TAG}" Key=ManagedBy,Value=hermes-devops \
            --query 'Role.Arn' --output text)
        log_ok "IAM role created: ${ROLE_ARN}"
    fi
fi

# -----------------------------------------------------------------------------
# 4. CREATE/ATTACH IAM POLICY
# -----------------------------------------------------------------------------
POLICY_NAME="${IAM_ROLE_NAME}-policy"
POLICY_ARN="arn:aws:iam::$(aws sts get-caller-identity --query Account --output text):policy/${POLICY_NAME}"

EXISTING_POLICY_ARN=$(aws iam get-policy \
    --policy-arn "${POLICY_ARN}" \
    --query 'Policy.Arn' \
    --output text 2>/dev/null || echo "None")

if [[ -n "${EXISTING_POLICY_ARN}" && "${EXISTING_POLICY_ARN}" != "None" ]]; then
    log_warn "IAM policy already exists: ${EXISTING_POLICY_ARN}"
else
    if [[ "${DRY_RUN}" == "true" ]]; then
        log_info "[DRY RUN] Would create IAM policy: ${POLICY_NAME}"
    else
        log_info "Creating IAM policy for SSM, CloudWatch, ECR access..."
        aws iam create-policy \
            --policy-name "${POLICY_NAME}" \
            --policy-document "${IAM_POLICY_DOC}" \
            --description "Q250-V3-Opti Jetson Orin permissions: SSM, CloudWatch Logs/Metrics, ECR Read" \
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
echo "================================================================"
echo "  Q250-V3-Opti Jetson Orin Network & IAM Resources Created"
echo "================================================================"
echo "  Region:              ${REGION}"
echo "  VPC ID:              ${VPC_ID}"
echo ""
echo "  Security Group:"
echo "    Name:              ${SECURITY_GROUP_NAME}"
echo "    ID:                ${SG_ID}"
echo "    SSH Ingress:       ${APPROVED_CIDR} (TCP/22 only)"
echo ""
echo "  IAM Instance Profile:"
echo "    Role Name:         ${IAM_ROLE_NAME}"
echo "    Role ARN:          ${ROLE_ARN}"
echo "    Profile Name:      ${IAM_INSTANCE_PROFILE_NAME}"
echo "    Profile ARN:       ${PROFILE_ARN}"
echo "    Permissions:       SSM, CloudWatch Logs/Metrics, ECR Read"
echo ""
echo "  Tags Applied:"
echo "    Project:           ${PROJECT_TAG}"
echo "    Purpose:           ${PURPOSE_TAG}"
echo "    Environment:       ${ENVIRONMENT_TAG}"
echo "    GPU:               ${GPU_TAG}"
echo "    Arch:              ${ARCH_TAG}"
echo "    ManagedBy:         hermes-devops"
echo "================================================================"

# Save outputs for downstream tasks
OUTPUT_FILE="/tmp/q250_jetson_orin_network_iam_output.sh"
cat > "${OUTPUT_FILE}" <<EOF
export Q250_JETSON_ORIN_SG_ID="${SG_ID}"
export Q250_JETSON_ORIN_SG_NAME="${SECURITY_GROUP_NAME}"
export Q250_JETSON_ORIN_IAM_ROLE_NAME="${IAM_ROLE_NAME}"
export Q250_JETSON_ORIN_IAM_ROLE_ARN="${ROLE_ARN}"
export Q250_JETSON_ORIN_IAM_PROFILE_NAME="${IAM_INSTANCE_PROFILE_NAME}"
export Q250_JETSON_ORIN_IAM_PROFILE_ARN="${PROFILE_ARN}"
export Q250_JETSON_ORIN_VPC_ID="${VPC_ID}"
export Q250_JETSON_ORIN_REGION="${REGION}"
export Q250_JETSON_ORIN_APPROVED_CIDR="${APPROVED_CIDR}"
EOF
log_ok "Outputs saved to ${OUTPUT_FILE}"

# Also save to project directory
PROJECT_OUTPUT="${SCRIPT_DIR:-/Users/amaster/Q250-V3-Opti}/scripts/cloud/jetson-orin/.network_iam_output"
cat > "${PROJECT_OUTPUT}" <<EOF
SG_ID="${SG_ID}"
SG_NAME="${SECURITY_GROUP_NAME}"
IAM_ROLE_NAME="${IAM_ROLE_NAME}"
IAM_ROLE_ARN="${ROLE_ARN}"
IAM_PROFILE_NAME="${IAM_INSTANCE_PROFILE_NAME}"
IAM_PROFILE_ARN="${PROFILE_ARN}"
VPC_ID="${VPC_ID}"
REGION="${REGION}"
APPROVED_CIDR="${APPROVED_CIDR}"
PROVISIONED_AT="$(date -u '+%Y-%m-%d %H:%M:%S UTC')"
EOF
log_ok "Outputs saved to project: ${PROJECT_OUTPUT}"

echo ""
echo "Next steps:"
echo "  1. Use SG_ID (${SG_ID}) and IAM_PROFILE_ARN (${PROFILE_ARN}) in provision_cloudjetson.sh"
echo "  2. Or set env vars: SECURITY_GROUP_NAME=${SECURITY_GROUP_NAME} IAM_INSTANCE_PROFILE=${IAM_INSTANCE_PROFILE_NAME}"
echo "  3. Run: ./scripts/cloud/jetson-orin/provision_cloudjetson.sh"

exit 0