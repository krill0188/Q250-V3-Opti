#!/usr/bin/env bash
# deploy_secrets_infra.sh - Deploy Q250-V3-Opti Secrets Infrastructure
#
# This script deploys the CloudFormation stack for secure credential management.
# It packages the Lambda function and deploys all resources.
#
# Usage:
#   ./deploy_secrets_infra.sh [environment] [region] [github-org] [github-repo] [notification-email]
#
# Example:
#   ./deploy_secrets_infra.sh prod us-east-1 myorg myrepo admin@example.com

set -euo pipefail

# Default values
ENVIRONMENT="${1:-prod}"
REGION="${2:-us-east-1}"
GITHUB_ORG="${3:-}"
GITHUB_REPO="${4:-}"
NOTIFICATION_EMAIL="${5:-}"
PROJECT_NAME="q250-v3-opti"
STACK_NAME="${PROJECT_NAME}-${ENVIRONMENT}-secrets-infra"
TEMPLATE_FILE="$(dirname "$0")/../templates/secrets-infrastructure.yaml"
LAMBDA_SOURCE="$(dirname "$0")/../lambdas/rotation_lambda.py"
LAMBDA_ZIP="/tmp/rotation_lambda.zip"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

log_info() { echo -e "${BLUE}[INFO]${NC} $*"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $*"; }
log_warning() { echo -e "${YELLOW}[WARNING]${NC} $*"; }
log_error() { echo -e "${RED}[ERROR]${NC} $*"; }

# Check prerequisites
check_prereqs() {
    log_info "Checking prerequisites..."

    if ! command -v aws &> /dev/null; then
        log_error "AWS CLI not found. Please install AWS CLI v2."
        exit 1
    fi

    if ! command -v python3 &> /dev/null; then
        log_error "Python 3 not found."
        exit 1
    fi

    # Check AWS credentials
    if ! aws sts get-caller-identity --region "$REGION" &> /dev/null; then
        log_error "AWS credentials not configured or invalid. Run 'aws configure'."
        exit 1
    fi

    ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text --region "$REGION")
    log_success "AWS Account: $ACCOUNT_ID, Region: $REGION"
}

# Package Lambda function
package_lambda() {
    log_info "Packaging Lambda function..."

    # Create a clean zip with the lambda code
    cd "$(dirname "$LAMBDA_SOURCE")"
    rm -f "$LAMBDA_ZIP"
    zip -q "$LAMBDA_ZIP" rotation_lambda.py

    if [[ ! -f "$LAMBDA_ZIP" ]]; then
        log_error "Failed to create Lambda zip package"
        exit 1
    fi

    log_success "Lambda packaged: $LAMBDA_ZIP"
}

# Deploy CloudFormation stack
deploy_stack() {
    log_info "Deploying CloudFormation stack: $STACK_NAME"

    # Build parameter list
    PARAMS=(
        "ProjectName=$PROJECT_NAME"
        "Environment=$ENVIRONMENT"
        "PrimaryRegion=$REGION"
        "DRRegion=us-west-2"
        "SecretsPrefix=hermes/g5xlarge"
        "RotationSchedule=rate(90 days)"
    )

    if [[ -n "$GITHUB_ORG" && -n "$GITHUB_REPO" ]]; then
        PARAMS+=("GitHubOrg=$GITHUB_ORG")
        PARAMS+=("GitHubRepo=$GITHUB_REPO")
    fi

    if [[ -n "$NOTIFICATION_EMAIL" ]]; then
        PARAMS+=("NotificationEmail=$NOTIFICATION_EMAIL")
    fi

    # Check if stack exists
    if aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" &> /dev/null; then
        log_info "Stack exists, updating..."
        OPERATION="update-stack"
        WAIT_CONDITION="stack-update-complete"
    else
        log_info "Stack does not exist, creating..."
        OPERATION="create-stack"
        WAIT_CONDITION="stack-create-complete"
    fi

    # Deploy
    aws cloudformation "$OPERATION" \
        --stack-name "$STACK_NAME" \
        --template-body "file://$TEMPLATE_FILE" \
        --parameters "${PARAMS[@]}" \
        --capabilities CAPABILITY_NAMED_IAM \
        --region "$REGION" \
        --tags \
            Key=Project,Value="$PROJECT_NAME" \
            Key=Environment,Value="$ENVIRONMENT" \
            Key=ManagedBy,Value=deploy_secrets_infra.sh

    log_info "Waiting for stack operation to complete..."
    aws cloudformation wait "$WAIT_CONDITION" --stack-name "$STACK_NAME" --region "$REGION"

    log_success "Stack $OPERATION completed successfully"
}

# Get stack outputs
show_outputs() {
    log_info "Stack outputs:"
    aws cloudformation describe-stacks \
        --stack-name "$STACK_NAME" \
        --region "$REGION" \
        --query 'Stacks[0].Outputs[*].[OutputKey,OutputValue]' \
        --output table
}

# Verify deployment
verify_deployment() {
    log_info "Verifying deployment..."

    # Check secrets exist
    for secret in "hermes/g5xlarge/aws-credentials" "hermes/g5xlarge/github-pat"; do
        if aws secretsmanager describe-secret --secret-id "$secret" --region "$REGION" &> /dev/null; then
            log_success "Secret exists: $secret"
        else
            log_warning "Secret not found: $secret (expected - will be created on first onboarding)"
        fi
    done

    # Check Lambda function
    LAMBDA_NAME="${PROJECT_NAME}-${ENVIRONMENT}-secrets-rotation"
    if aws lambda get-function --function-name "$LAMBDA_NAME" --region "$REGION" &> /dev/null; then
        log_success "Lambda function exists: $LAMBDA_NAME"
    else
        log_error "Lambda function not found: $LAMBDA_NAME"
        exit 1
    fi

    # Check EventBridge rule
    RULE_NAME="${PROJECT_NAME}-${ENVIRONMENT}-secrets-rotation-schedule"
    if aws events describe-rule --name "$RULE_NAME" --region "$REGION" &> /dev/null; then
        log_success "EventBridge rule exists: $RULE_NAME"
    else
        log_error "EventBridge rule not found: $RULE_NAME"
        exit 1
    fi

    # Check CloudTrail
    TRAIL_NAME="${PROJECT_NAME}-${ENVIRONMENT}-secrets-audit-trail"
    if aws cloudtrail describe-trails --trail-name-list "$TRAIL_NAME" --region "$REGION" --query 'trailList[0].Name' --output text 2>/dev/null | grep -q "$TRAIL_NAME"; then
        log_success "CloudTrail exists: $TRAIL_NAME"
    else
        log_warning "CloudTrail not found: $TRAIL_NAME"
    fi

    log_success "Deployment verification complete"
}

# Main
main() {
    echo "=========================================="
    echo "Q250-V3-Opti Secrets Infrastructure Deploy"
    echo "=========================================="
    echo "Environment: $ENVIRONMENT"
    echo "Region: $REGION"
    echo "GitHub Org: ${GITHUB_ORG:-'(not set)'}"
    echo "GitHub Repo: ${GITHUB_REPO:-'(not set)'}"
    echo "Notification Email: ${NOTIFICATION_EMAIL:-'(not set)'}"
    echo "=========================================="

    check_prereqs
    package_lambda
    deploy_stack
    show_outputs
    verify_deployment

    echo ""
    log_success "Deployment completed successfully!"
    echo ""
    echo "Next steps:"
    echo "1. Run the onboarding script to store credentials:"
    echo "   python3 $(dirname "$0")/../scripts/onboard_secrets.py --interactive"
    echo ""
    echo "2. Verify secrets are stored:"
    echo "   python3 $(dirname "$0")/../scripts/onboard_secrets.py --verify"
    echo ""
    echo "3. Test rotation Lambda manually:"
    echo "   aws lambda invoke --function-name ${PROJECT_NAME}-${ENVIRONMENT}-secrets-rotation --payload '{}' /tmp/rotation-output.json"
    echo ""
    echo "4. Configure GitHub Actions OIDC trust (if not done):"
    echo "   - Add OIDC provider: token.actions.githubusercontent.com"
    echo "   - Configure repository secrets for CI/CD"
}

main "$@"