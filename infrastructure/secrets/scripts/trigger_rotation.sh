#!/usr/bin/env bash
# Manual secret rotation trigger script
# Usage: ./trigger_rotation.sh [secret-name] [environment] [region]

set -euo pipefail

SECRET_NAME="${1:-}"
ENVIRONMENT="${2:-prod}"
REGION="${3:-us-east-1}"
PROJECT_NAME="q250-v3-opti"
LAMBDA_NAME="${PROJECT_NAME}-${ENVIRONMENT}-secrets-rotation"

if [[ -z "$SECRET_NAME" ]]; then
    echo "Usage: $0 <secret-name> [environment] [region]"
    echo "Example: $0 hermes/g5xlarge/aws-credentials prod us-east-1"
    exit 1
fi

echo "Triggering rotation for secret: $SECRET_NAME"
echo "Lambda: $LAMBDA_NAME"
echo "Region: $REGION"

aws lambda invoke \
    --function-name "$LAMBDA_NAME" \
    --payload "{\"SecretId\": \"$SECRET_NAME\"}" \
    --region "$REGION" \
    /tmp/rotation-output.json

echo "Rotation triggered. Output:"
cat /tmp/rotation-output.json | python3 -m json.tool