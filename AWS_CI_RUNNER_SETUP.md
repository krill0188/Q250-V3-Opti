# AWS g5.xlarge CI Runner Provisioning Setup Guide

This document explains how to provision g5.xlarge self-hosted CI runners for Q250-V3-Opti using the **secrets-first architecture** (AWS Secrets Manager + GitHub Actions OIDC).

## Architecture Overview

```
+-----------------+     OIDC Token      +----------------------+
| GitHub Actions  | ------------------> | AWS STS              |
| Workflow        |                     | AssumeRoleWithWebID  |
+-----------------+                     +----------+-----------+
                                                |
                                         Temporary Credentials
                                                |
                                                v
                                         +----------------------+
                                         | AWS Secrets Manager  |
                                         | hermes/g5xlarge/     |
                                         |   aws-credentials    |
                                         |   github-pat         |
                                         +----------------------+
```

**No local credentials, no .env files, no hardcoded secrets.**

---

## Prerequisites

1. **AWS Account** with permissions to:
   - EC2: RunInstances, DescribeInstances, CreateKeyPair, CreateSecurityGroup, etc.
   - IAM: GetCallerIdentity (for credential validation)
   - CloudFormation: Deploy secrets infrastructure stack

2. **GitHub Account** with:
   - Admin access to the Q250-V3-Opti repository
   - Ability to create Personal Access Tokens (for initial onboarding only)

---

## One-Time Setup: Deploy Secrets Infrastructure

### 1. Deploy CloudFormation Stack

```bash
# From repository root
./infrastructure/secrets/scripts/deploy_secrets_infra.sh \
  --environment prod \
  --github-org krill0188 \
  --github-repo Q250-V3-Opti
```

This creates:
- **KMS Key**: alias/q250-v3-opti-prod-secrets-key (encryption)
- **IAM Roles**:
  - q250-v3-opti-prod-g5-instance-role (for EC2 instances)
  - q250-v3-opti-prod-github-actions-role (for GitHub Actions OIDC)
  - q250-v3-opti-prod-rotation-lambda-role (for 90-day rotation)
- **IAM Instance Profile**: q250-v3-opti-prod-g5-instance-profile
- **Secrets**:
  - hermes/g5xlarge/aws-credentials (placeholder, to be onboarded)
  - hermes/g5xlarge/github-pat (placeholder, to be onboarded)
- **CloudTrail**: q250-v3-opti-prod-secrets-audit-trail
- **Rotation Lambda**: q250-v3-opti-prod-secrets-rotation (90-day schedule)

### 2. Onboard Real Credentials to Secrets Manager

```bash
# Interactive mode (recommended - never logs secrets)
python3 infrastructure/secrets/scripts/onboard_secrets.py --interactive

# Or non-interactive (for automation)
python3 infrastructure/secrets/scripts/onboard_secrets.py \
  --aws-access-key-id AKIA... \
  --aws-secret-access-key ... \
  --region us-east-1 \
  --github-pat ghp_...
```

### 3. Verify Secrets

```bash
python3 infrastructure/secrets/scripts/onboard_secrets.py --verify
# Should show both secrets exist with correct structure
```

### 4. Add Single GitHub Repository Secret

Go to: **Settings > Secrets and variables > Actions > New repository secret**
- **Name**: AWS_ACCOUNT_ID
- **Value**: Your 12-digit AWS Account ID (e.g., 123456789012)

**This is the ONLY GitHub secret needed.**

---

## Provisioning g5.xlarge Instance

### Option A: GitHub Actions Workflow (Recommended)

1. Go to: **Actions > AWS g5.xlarge Provisioning > Run workflow**
2. Select:
   - **Action**: provision
   - **Region**: us-east-1 (or your preferred region)
   - **Spot price**: 0.50 (max USD/hour)
   - **Instance name**: q250-g5-functional-dod
   - **Dry run**: false
3. Click **Run workflow**

**What happens automatically:**
- GitHub Actions assumes github-actions-role via OIDC
- Validates both secrets exist and are well-formed (fail-fast)
- Creates key pair, security group, finds AMI
- Launches g5.xlarge spot with IAM Instance Profile attached
- User data retrieves GitHub PAT from Secrets Manager at runtime
- Waits for SSH readiness (~5 min cloud-init)
- Outputs instance ID, public IP, SSH command

### Option B: Validate Secrets Only

- **Action**: validate-secrets
- Runs only the secret validation step (fast, ~30 seconds)

### Option C: Local Script (Still Uses Secrets Manager)

```bash
# Ensure AWS CLI is configured (for the provisioning script only)
aws configure  # Or use AWS SSO, profile, etc.

# Validate secrets first
./scripts/aws/provision_g5_instance.sh --validate-secrets

# Provision
./scripts/aws/provision_g5_instance.sh --region us-east-1 --spot-price 0.50
```

**Environment variables (optional overrides):**

| Variable | Default | Description |
|----------|---------|-------------|
| SECRETS_PREFIX | hermes/g5xlarge | Secrets Manager prefix |
| IAM_INSTANCE_PROFILE | q250-v3-opti-prod-g5-instance-profile | Instance profile name |
| AWS_REGION | us-east-1 | AWS region for Secrets Manager |

---

## Post-Provisioning: On the g5.xlarge Instance

The instance boots with:
- IAM Instance Profile attached (AWS API access via instance metadata)
- User data that installs AWS CLI v2, retrieves GitHub PAT from Secrets Manager
- CUDA 12.2, NVIDIA drivers, Python deps, project clone, kernel build

### Verify Instance Health

```bash
# SSH in (key saved by provisioning workflow)
ssh -i ~/.ssh/q250_g5_key.pem ubuntu@<PUBLIC_IP>

# On instance -- run verification:
nvidia-smi                    # Should show: A10G, 24GB VRAM, CC 8.6
nvcc --version                # Should show: CUDA 12.2
ls -la ~/Q250-V3-Opti/build/libtrajectory_kernels.so
cd ~/Q250-V3-Opti/build
python3 -c "from trajectory_bindings import get_trajectory_backend; print(get_trajectory_backend())"
# Should print: ('cuda', 'cuda')
```

### Register GitHub Self-Hosted Runner

```bash
# On the instance (uses Secrets Manager for PAT -- no env vars needed)
export GITHUB_REPO_OWNER=krill0188
export GITHUB_REPO_NAME=Q250-V3-Opti
chmod +x ~/Q250-V3-Opti/scripts/aws/setup_ci_runner.sh
~/Q250-V3-Opti/scripts/aws/setup_ci_runner.sh
```

**What setup_ci_runner.sh does:**
1. Retrieves GitHub PAT from hermes/g5xlarge/github-pat via instance profile
2. Downloads & configures GitHub Actions runner
3. Registers with labels: self-hosted,cuda,g5
4. Creates systemd service q250-ci-runner.service
5. Clears PAT from memory after registration

### Run Functional DoD Validation

```bash
# On the instance
cd ~/Q250-V3-Opti
./scripts/aws/validate_functional_dod.sh
```

---

## Verify Runner on GitHub

Go to: https://github.com/krill0188/Q250-V3-Opti/settings/actions/runners

You should see q250-g5-runner with labels: self-hosted, cuda, g5

---

## Triggering CI Jobs

The CI workflows in .github/workflows/ci.yml and .github/workflows/aws-quality-gates.yml use:
```yaml
runs-on: [self-hosted, cuda, g5]
```

These will now run on your g5.xlarge self-hosted runner.

To manually trigger the AWS quality gates:
1. Go to Actions tab in GitHub
2. Select "Q250-V3-Opti AWS g5.xlarge Quality Gates"
3. Click "Run workflow"
4. Check "Run AWS g5.xlarge quality gates"
5. Click "Run workflow"

---

## Cleanup

### Via GitHub Actions Workflow

- **Action**: deprovision -- finds and terminates instances tagged q250-g5-functional-dod

### Via CLI

```bash
# Remove runner from GitHub (if registered)
gh api -X DELETE repos/krill0188/Q250-V3-Opti/actions/runners/<RUNNER_ID>

# Terminate EC2 instance
aws ec2 terminate-instances --instance-ids <INSTANCE_ID> --region us-east-1

# Clean up key pair (optional)
aws ec2 delete-key-pair --key-name q250-g5-key --region us-east-1
rm -f ~/.ssh/q250_g5_key.pem

# Clean up security group (optional, after instance terminated)
aws ec2 delete-security-group --group-name q250-g5-sg --region us-east-1
```

---

## Security Notes

- **No credentials in user data** -- instance uses IAM Instance Profile
- **GitHub PAT retrieved at runtime** -- only in steps that need it (git clone, runner registration)
- **Fail-fast validation** -- provisioning aborts if secrets missing or malformed
- **No credentials in logs/state** -- Secrets Manager values never printed
- **Automatic rotation** -- 90-day Lambda rotation for AWS keys; GitHub PAT rotation notification
- **Audit trail** -- CloudTrail logs all Secrets Manager access
- **Least privilege** -- IAM roles scoped to specific secrets and actions

---

## Troubleshooting

### AWS Credentials Not Working

```bash
# Verify with AWS CLI
aws sts get-caller-identity
# Should return your Account ID and ARN
```

### GitHub PAT Invalid / Instance Can't Read Secrets

```bash
# Test Secrets Manager access from instance
aws secretsmanager get-secret-value --secret-id hermes/g5xlarge/github-pat --region us-east-1
# Should return the secret (if instance profile is attached)
```

### Runner Not Appearing on GitHub

```bash
# Check runner logs on instance
journalctl -u q250-ci-runner.service -f
# Verify runner registration
cd /home/ubuntu/actions-runner && ./config.sh --help
```

### CUDA/TensorRT Not Available

The user_data_g5.sh script installs CUDA and TensorRT on first boot. Wait 5-10 minutes after instance starts, then verify:
```bash
nvidia-smi
nvcc --version
python3 -c "import tensorrt; print(tensorrt.__version__)"
```

### OIDC Role Assumption Fails

- Verify AWS_ACCOUNT_ID secret matches your 12-digit AWS Account ID
- Check trust policy on q250-v3-opti-prod-github-actions-role includes repo:krill0188/Q250-V3-Opti:*
- Ensure GitHub Actions has id-token: write permission

### Instance Cannot Read Secrets

- Verify instance profile q250-v3-opti-prod-g5-instance-profile is attached
- Check IAM role q250-v3-opti-prod-g5-instance-role has secretsmanager:GetSecretValue on hermes/g5xlarge/*
- Check KMS key policy allows the role to decrypt

---

## Files Reference

| Script | Purpose |
|--------|---------|
| provision_g5_instance.sh | EC2 spot provisioning + cloud-init (validates secrets first) |
| user_data_g5.sh | cloud-init: installs AWS CLI, retrieves PAT from Secrets Manager, CUDA, drivers, project clone, kernel build |
| setup_ci_runner.sh | GitHub runner setup on instance (retrieves PAT from Secrets Manager) |
| validate_functional_dod.sh | 8-check Functional DoD validation |
| verify_aws_github_config.sh | Pre-flight config verification (Secrets Manager based) |
| .github/workflows/aws-g5-provision.yml | GitHub Actions workflow (OIDC + Secrets Manager) |

---

## Migration from Old Setup

| Old Approach | New Approach |
|--------------|--------------|
| aws configure + ~/.aws/credentials | AWS Secrets Manager + OIDC |
| .env.aws-runner with GITHUB_PAT | hermes/g5xlarge/github-pat in Secrets Manager |
| GitHub secrets: AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION | Removed -- only AWS_ACCOUNT_ID needed |
| Manual PAT export on instance | Auto-retrieved from Secrets Manager via instance profile |
| Credentials in user data | Never -- IAM Instance Profile only |

**After migration:** Remove old GitHub secrets and .env.aws-runner files.

---

Prepared by: devops agent (Hermes)
Task: t_15db38d1 -- Update provisioning pipelines to reference secrets for g5.xlarge launch
Date: 2026-12-07
