# Q250-V3-Opti Secrets Infrastructure

Secure credential management infrastructure for the Q250-V3-Opti project, implementing the architecture defined in **ADR-001**.

## Architecture Overview

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   Developer     │────▶│  AWS Secrets     │◀───▶│  Rotation       │
│  (Onboarding)   │     │  Manager         │     │  Lambda (90d)   │
└─────────────────┘     └────────┬─────────┘     └─────────────────┘
                                 │
                    ┌────────────┼────────────┐
                    ▼            ▼            ▼
            ┌─────────────┐ ┌──────────┐ ┌───────────┐
            │ g5.xlarge   │ │ GitHub   │ │ CloudTrail│
            │ (EC2 Role)  │ │ Actions  │ │ (Audit)   │
            └─────────────┘ └──────────┘ └───────────┘
```

## Components

| Component | Purpose |
|-----------|---------|
| **KMS Key** | Customer-managed key for envelope encryption (AES-256) |
| **IAM Roles** | Least-privilege roles for g5.xlarge, GitHub Actions, Rotation Lambda |
| **Secrets Manager** | Primary store: `hermes/g5xlarge/aws-credentials`, `hermes/g5xlarge/github-pat` |
| **Rotation Lambda** | Automated 90-day rotation via EventBridge schedule |
| **CloudTrail** | Audit logging to S3 (7-year Glacier Deep Archive) |
| **SNS** | Rotation success/failure notifications |

## Quick Start

### Prerequisites
- AWS CLI v2 configured with appropriate permissions
- Python 3.9+
- `boto3` library (`pip install boto3`)

### 1. Deploy Infrastructure
```bash
cd infrastructure/secrets/scripts
./deploy_secrets_infra.sh prod us-east-1 myorg myrepo admin@example.com
```

### 2. Onboard Credentials
```bash
# Interactive mode (recommended for first time)
python3 ../scripts/onboard_secrets.py --interactive

# Or non-interactive
python3 ../scripts/onboard_secrets.py \
    --aws-access-key-id AKIA... \
    --aws-secret-access-key ... \
    --region us-east-1 \
    --github-pat ghp_...
```

### 3. Verify
```bash
python3 ../scripts/onboard_secrets.py --verify
```

## Secret Naming Convention

```
hermes/g5xlarge/<purpose>
```

| Secret | Description |
|--------|-------------|
| `hermes/g5xlarge/aws-credentials` | AWS Access Key ID, Secret Access Key, Region |
| `hermes/g5xlarge/github-pat` | GitHub PAT with `repo`, `workflow` scopes |

## Rotation

### Automatic (90-day)
Triggered by EventBridge schedule → Lambda function

### Manual Trigger
```bash
./trigger_rotation.sh hermes/g5xlarge/aws-credentials prod us-east-1
```

### GitHub PAT Rotation
Requires manual generation at https://github.com/settings/tokens
Lambda sends notification when rotation is due.

## IAM Roles

| Role | Purpose | Key Permissions |
|------|---------|-----------------|
| `q250-v3-opti-prod-g5-instance-role` | g5.xlarge instances | `secretsmanager:GetSecretValue` on `hermes/g5xlarge/*` |
| `q250-v3-opti-prod-github-actions-role` | GitHub Actions OIDC | `secretsmanager:PutSecretValue` on `hermes/g5xlarge/github/*`, `sts:AssumeRole` for g5 role |
| `q250-v3-opti-prod-rotation-lambda-role` | Rotation Lambda | Full secrets rotation + IAM key management + KMS decrypt |

## Audit & Compliance

- **CloudTrail**: All `GetSecretValue`, `PutSecretValue`, `AssumeRole`, `CreateAccessKey` events
- **Log Retention**: 30 days hot (CloudWatch), 1 year warm (S3-IA), 7 years cold (Glacier Deep Archive)
- **Query**: Athena table `q250_audit_logs`

## Emergency Procedures

See [Credential Rotation Runbook](docs/credential-rotation-runbook.md) for:
- Suspected key compromise (break-glass)
- Secrets Manager region outage
- GitHub Actions OIDC failure
- Disaster recovery

## GitHub Actions Integration

Add these secrets to your repository (Settings → Secrets → Actions):

| Secret Name | Value Source |
|-------------|--------------|
| `Q250_AWS_ROLE_ARN` | Output: `GitHubActionsRoleArn` |
| `Q250_AWS_REGION` | `us-east-1` |
| `Q250_SECRETS_PREFIX` | `hermes/g5xlarge` |

Use in workflow:
```yaml
- name: Configure AWS Credentials
  uses: aws-actions/configure-aws-credentials@v4
  with:
    role-to-assume: ${{ secrets.Q250_AWS_ROLE_ARN }}
    aws-region: ${{ secrets.Q250_AWS_REGION }}

- name: Get Secrets
  run: |
    aws secretsmanager get-secret-value --secret-id ${{ secrets.Q250_SECRETS_PREFIX }}/aws-credentials --query SecretString --output text
```

## Directory Structure

```
infrastructure/secrets/
├── templates/
│   └── secrets-infrastructure.yaml    # CloudFormation template
├── scripts/
│   ├── deploy_secrets_infra.sh        # Deployment script
│   ├── onboard_secrets.py             # Secure credential onboarding
│   └── trigger_rotation.sh            # Manual rotation trigger
├── lambdas/
│   └── rotation_lambda.py             # Rotation Lambda function
└── docs/
    └── credential-rotation-runbook.md # Emergency procedures
```

## Security Considerations

- ✅ No plaintext logging in onboarding script
- ✅ Credentials cleared from memory after use
- ✅ KMS envelope encryption with customer-managed key
- ✅ Least-privilege IAM with condition keys
- ✅ Automated rotation with 90-day TTL
- ✅ Comprehensive audit logging
- ✅ Break-glass procedures documented

## Troubleshooting

### "AWS credentials not configured"
```bash
aws configure
# or
export AWS_PROFILE=your-profile
```

### "Access Denied" on secret operations
- Verify IAM role has `secretsmanager:GetSecretValue` on the secret ARN
- Check secret has `Project: Q250-V3-Opti` tag
- Check KMS key policy allows the role

### Rotation Lambda fails
```bash
# Check logs
aws logs tail /aws/lambda/q250-v3-opti-prod-secrets-rotation --since 1h

# Common issues:
# - IAM user for rotation doesn't exist
# - KMS key policy missing lambda role
# - EventBridge rule not triggering
```

## License

Internal use only - Q250-V3-Opti Project