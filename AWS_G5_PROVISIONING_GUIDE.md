# AWS g5.xlarge Provisioning Guide — Q250-V3-Opti Track A

**Status:** Ready to execute — uses GitHub Actions OIDC + AWS Secrets Manager (no local credentials needed)

---

## Overview

This guide describes the **secrets-first** provisioning approach using:
- **GitHub Actions OIDC** → assumes `q250-v3-opti-prod-github-actions-role` for AWS access
- **AWS Secrets Manager** → stores `hermes/g5xlarge/aws-credentials` and `hermes/g5xlarge/github-pat`
- **IAM Instance Profile** → `q250-v3-opti-prod-g5-instance-profile` attached to g5.xlarge (no credentials in user data)

No `aws configure`, no `.env` files, no hardcoded credentials anywhere.

---

## Prerequisites (One-Time Setup)

### 1. Deploy Secrets Infrastructure
```bash
# From repository root
./infrastructure/secrets/scripts/deploy_secrets_infra.sh \
  --environment prod \
  --github-org krill0188 \
  --github-repo Q250-V3-Opti
```
This creates:
- KMS key for encryption
- IAM roles: `g5-instance-role`, `github-actions-role`, `rotation-lambda-role`
- Secrets: `hermes/g5xlarge/aws-credentials`, `hermes/g5xlarge/github-pat`
- CloudTrail audit logging, 90-day rotation Lambda

### 2. Onboard Credentials to Secrets Manager
```bash
# Interactive (prompts for all values, never logs them)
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

### 4. Add GitHub Repository Secret
Go to: **Settings > Secrets and variables > Actions > New repository secret**
- Name: `AWS_ACCOUNT_ID`
- Value: Your 12-digit AWS Account ID (e.g., `123456789012`)

This is the **only** GitHub secret needed — everything else comes from AWS Secrets Manager.

---

## Provisioning via GitHub Actions (Recommended)

### Option A: Full Provisioning Workflow
1. Go to **Actions > AWS g5.xlarge Provisioning > Run workflow**
2. Select:
   - **Action**: `provision`
   - **Region**: `us-east-1` (or your preferred region)
   - **Spot price**: `0.50` (max USD/hour)
   - **Instance name**: `q250-g5-functional-dod`
   - **Dry run**: `false`
3. Click **Run workflow**

**What happens:**
- GitHub Actions assumes `github-actions-role` via OIDC
- Validates both secrets exist and are well-formed (fail-fast)
- Creates key pair, security group, finds AMI
- Launches g5.xlarge spot with IAM Instance Profile attached
- User data retrieves GitHub PAT from Secrets Manager at runtime
- Waits for SSH readiness (~5 min cloud-init)
- Outputs instance ID, public IP, SSH command

### Option B: Validate Secrets Only
- **Action**: `validate-secrets`
- Runs only the secret validation step (fast, ~30 seconds)

### Option C: Deprovision
- **Action**: `deprovision`
- Finds and terminates instances tagged `q250-g5-functional-dod`

---

## Manual Provisioning (Local Scripts)

If you prefer running locally (still uses Secrets Manager, no hardcoded creds):

```bash
# Ensure AWS CLI is configured (for the provisioning script only — instance uses IAM profile)
aws configure  # Or use AWS SSO, profile, etc.

# Validate secrets first
./scripts/aws/provision_g5_instance.sh --validate-secrets

# Provision
./scripts/aws/provision_g5_instance.sh --region us-east-1 --spot-price 0.50
```

**Environment variables (optional overrides):**
| Variable | Default | Description |
|----------|---------|-------------|
| `SECRETS_PREFIX` | `hermes/g5xlarge` | Secrets Manager prefix |
| `IAM_INSTANCE_PROFILE` | `q250-v3-opti-prod-g5-instance-profile` | Instance profile name |
| `AWS_REGION` | `us-east-1` | AWS region for Secrets Manager |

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

# On instance — run verification:
nvidia-smi                    # Should show: A10G, 24GB VRAM, CC 8.6
nvcc --version                # Should show: CUDA 12.2
ls -la ~/Q250-V3-Opti/build/libtrajectory_kernels.so
cd ~/Q250-V3-Opti/build
python3 -c "from trajectory_bindings import get_trajectory_backend; print(get_trajectory_backend())"
# Should print: ('cuda', 'cuda')
```

### Register GitHub Self-Hosted Runner
```bash
# On the instance (uses Secrets Manager for PAT — no env vars needed)
export GITHUB_REPO_OWNER=krill0188
export GITHUB_REPO_NAME=Q250-V3-Opti
chmod +x ~/Q250-V3-Opti/scripts/aws/setup_ci_runner.sh
~/Q250-V3-Opti/scripts/aws/setup_ci_runner.sh
```

**What `setup_ci_runner.sh` does:**
1. Retrieves GitHub PAT from `hermes/g5xlarge/github-pat` via instance profile
2. Downloads & configures GitHub Actions runner
3. Registers with labels: `self-hosted,cuda,g5`
4. Creates systemd service `q250-ci-runner.service`
5. Clears PAT from memory after registration

### Run Functional DoD Validation
```bash
# On the instance
cd ~/Q250-V3-Opti
./scripts/aws/validate_functional_dod.sh
```

---

## Connection Details Template (Fill After Provisioning)

| Field | Value |
|-------|-------|
| Instance ID | `<from workflow output or /tmp/q250_g5_instance_info.sh>` |
| Public IP | `<from workflow output or /tmp/q250_g5_instance_info.sh>` |
| SSH Key | `~/.ssh/q250_g5_key.pem` |
| SSH Command | `ssh -i ~/.ssh/q250_g5_key.pem ubuntu@<PUBLIC_IP>` |
| Region | `us-east-1` |
| Instance Type | `g5.xlarge (A10G, sm_86)` |
| Spot Max Price | `$0.50/hr` |
| IAM Instance Profile | `q250-v3-opti-prod-g5-instance-profile` |
| Secrets Prefix | `hermes/g5xlarge` |

---

## Rollback / Cleanup

```bash
# Remove runner from GitHub (if registered)
gh api -X DELETE repos/krill0188/Q250-V3-Opti/actions/runners/<RUNNER_ID>

# Terminate EC2 instance (via workflow or CLI)
aws ec2 terminate-instances --instance-ids <INSTANCE_ID> --region us-east-1

# Clean up key pair (optional)
aws ec2 delete-key-pair --key-name q250-g5-key --region us-east-1
rm -f ~/.ssh/q250_g5_key.pem

# Clean up security group (optional, after instance terminated)
aws ec2 delete-security-group --group-name q250-g5-sg --region us-east-1
```

Or use the workflow: **Action: `deprovision`**

---

## Troubleshooting

| Issue | Resolution |
|-------|------------|
| `nvidia-smi` not found after boot | Wait 1-2 min or reboot: `sudo reboot` |
| Spot instance interrupted | Re-run provisioning; spot price may need increase |
| CUDA build fails | Check `build_cuda.sh` logs; ensure `sm_86` target |
| SSH timeout | Check security group allows port 22 from your IP |
| Secrets validation fails | Run `python3 infrastructure/secrets/scripts/onboard_secrets.py --verify` |
| OIDC role assumption fails | Verify `AWS_ACCOUNT_ID` secret matches your account; check trust policy |
| Instance can't read secrets | Verify instance profile `q250-v3-opti-prod-g5-instance-profile` is attached |

---

## Files Reference

| Script | Purpose |
|--------|---------|
| `provision_g5_instance.sh` | EC2 spot provisioning + cloud-init (validates secrets first) |
| `user_data_g5.sh` | cloud-init: installs AWS CLI, retrieves PAT from Secrets Manager, CUDA, drivers, project clone, kernel build |
| `setup_ci_runner.sh` | GitHub runner setup on instance (retrieves PAT from Secrets Manager) |
| `validate_functional_dod.sh` | 8-check Functional DoD validation |
| `verify_aws_github_config.sh` | Pre-flight config verification (Secrets Manager based) |
| `.github/workflows/aws-g5-provision.yml` | GitHub Actions workflow (OIDC + Secrets Manager) |

---

## Security Notes

- **No credentials in user data** — instance uses IAM Instance Profile
- **GitHub PAT retrieved at runtime** — only in steps that need it (git clone, runner registration)
- **Fail-fast validation** — provisioning aborts if secrets missing or malformed
- **No credentials in logs/state** — Secrets Manager values never printed
- **Automatic rotation** — 90-day Lambda rotation for AWS keys; GitHub PAT rotation notification
- **Audit trail** — CloudTrail logs all Secrets Manager access

---

**Prepared by:** devops agent (Hermes)  
**Task:** t_15db38d1 — Update provisioning pipelines to reference secrets for g5.xlarge launch  
**Date:** 2026-12-07