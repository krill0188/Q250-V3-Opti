# GitHub Actions Secrets Configuration for Q250-V3-Opti

This document lists all required GitHub repository secrets for the CI/CD pipeline.
**Most credentials now live in AWS Secrets Manager — only `AWS_ACCOUNT_ID` is needed in GitHub.**

---

## Required GitHub Repository Secrets

### Minimal Required Secrets (Secrets-First Architecture)
| Secret Name | Description | Required For |
|-------------|-------------|--------------|
| `AWS_ACCOUNT_ID` | 12-digit AWS Account ID (e.g., `123456789012`) | OIDC role assumption for all AWS workflows |
| `GITHUB_TOKEN` | Auto-provided by GitHub Actions | Docker image publishing, Release creation |

### AWS Credentials (Stored in AWS Secrets Manager, NOT GitHub)
These are **no longer stored as GitHub secrets**:
| Secret (AWS SM) | Description | Retrieved By |
|-----------------|-------------|--------------|
| `hermes/g5xlarge/aws-credentials` | AWS access key, secret key, region | Provisioning script (local), GitHub Actions (OIDC) |
| `hermes/g5xlarge/github-pat` | GitHub PAT with `repo`, `workflow` scopes | User data (git clone), `setup_ci_runner.sh` (runner registration) |

### Jetson Orin Validation (Optional - for Track B)
| Secret Name | Description | Required For |
|-------------|-------------|--------------|
| `JETSON_HOST` | Jetson Orin hostname or IP address | Jetson validation pipeline |
| `JETSON_USER` | SSH username (default: `jetson`) | Jetson validation pipeline |
| `JETSON_PORT` | SSH port (default: `22`) | Jetson validation pipeline |
| `JETSON_KEY_BASE64` | Base64-encoded SSH private key | Jetson validation pipeline |
| `JETSON_CALIB_DIR` | Calibration data directory on Jetson | TensorRT INT8 calibration |
| `JETSON_CHECKPOINT_DIR` | Model checkpoint directory on Jetson | Model deployment |

### Docker Registry (Optional - for external registry)
| Secret Name | Description | Required For |
|-------------|-------------|--------------|
| `DOCKER_REGISTRY` | External Docker registry URL | Custom registry publishing |
| `DOCKER_USERNAME` | Registry username | Custom registry publishing |
| `DOCKER_PASSWORD` | Registry password/token | Custom registry publishing |

---

## Architecture: Secrets Manager + OIDC

```
┌─────────────────┐     OIDC Token      ┌──────────────────────┐
│ GitHub Actions  │ ──────────────────► │ AWS STS              │
│ Workflow        │                     │ AssumeRoleWithWebID  │
└─────────────────┘                     └──────────┬───────────┘
                                                   │
                                          Temporary Credentials
                                                   │
                                                   ▼
                                          ┌──────────────────────┐
                                          │ AWS Secrets Manager  │
                                          │ hermes/g5xlarge/     │
                                          │   aws-credentials    │
                                          │   github-pat         │
                                          └──────────────────────┘
```

### Flow for g5.xlarge Provisioning Workflow
1. **GitHub Actions** → `aws-actions/configure-aws-credentials@v4` with OIDC
2. **Assumes** `q250-v3-opti-prod-github-actions-role` (trusts `repo:krill0188/Q250-V3-Opti:*`)
3. **Validates** secrets exist & well-formed (fail-fast)
4. **Provisions** g5.xlarge with `q250-v3-opti-prod-g5-instance-profile` attached
5. **Instance boots** → user data retrieves GitHub PAT from Secrets Manager at runtime

### Flow for g5.xlarge Instance (Self-Hosted Runner)
1. **Instance** has `g5-instance-profile` attached (allows `secretsmanager:GetSecretValue`)
2. **User data** installs AWS CLI, calls `secretsmanager:GetSecretValue` for GitHub PAT
3. **Git clone** uses PAT for private repo access (if needed)
4. **Runner setup** retrieves PAT again, registers runner, clears PAT from memory

---

## Self-Hosted GPU Runner Labels

### AWS g5.xlarge Runner (A10G GPU, sm_86)
Labels: `self-hosted`, `cuda`, `g5`, `linux`, `x64`

**Required Software:**
- Ubuntu 22.04 LTS
- NVIDIA Driver 535+
- CUDA Toolkit 12.2
- TensorRT 8.6.x
- Docker 24+
- GitHub Actions Runner 2.320+

**Setup:** Automated via `user_data_g5.sh` + `scripts/aws/setup_ci_runner.sh`

### Jetson Orin Runner (ARM64, sm_87) - Track B
Labels: `self-hosted`, `jetson`, `orin`, `arm64`, `linux`

**Required Software:**
- JetPack 6.0+ (L4T 36.2+)
- CUDA 12.2 (via JetPack)
- TensorRT 8.6+ (via JetPack)
- Docker 24+
- GitHub Actions Runner (ARM64)

---

## Branch Protection Rules

Configure the following branch protection rules on `main` and `develop` branches:

### Required Status Checks (must pass before merge)
1. `Gate 1: Lint & Format Check`
2. `Gate 2: Unit Tests (CPU) - py3.10`
3. `Gate 2: Unit Tests (CPU) - py3.11`
4. `Gate 2: Unit Tests (CPU) - py3.12`
5. `Gate 3: MAVLink Generation Test`
6. `Gate 5: Docker Compose Validate`

### Conditional Status Checks (require AWS g5.xlarge runner)
These gates only run on push to main/develop or when `run_gpu_gates=true`:
7. `Gate 4: Build Docker Image` (runs on main/develop push)
8. `Gate 6: CUDA Build & Kernel Tests (sm_86)`
9. `Gate 7: TensorRT FP16 Export & Validation`
10. `Gate 8: TensorRT INT8 Calibration Comparison`

**Note:** Gates 6-8 require the self-hosted g5 runner. PRs are blocked from merging until functional validation completes on AWS g5.xlarge.

---

## Artifact Retention Policy

| Artifact Type | Retention | Description |
|--------------|-----------|-------------|
| CUDA build artifacts | 7 days | `libtrajectory_kernels.so`, bindings, headers |
| TensorRT FP16 engines | 7 days | FP16 optimized engines |
| TensorRT INT8 engines | 7 days | INT8 calibrated engines |
| MAVLink generated code | 7 days | Python/C++ MAVLink definitions |
| Gate results JSON | 30 days | Quality gate validation results |
| Build/CI logs | 7 days | Debug logs for failed runs |
| Coverage reports | 30 days | Code coverage data |

---

## Workflow Dispatch Inputs

### `ci.yml` (Main CI Pipeline)
| Input | Type | Default | Description |
|-------|------|---------|-------------|
| `build_docker` | boolean | `false` | Force Docker image build |
| `run_gpu_gates` | boolean | `false` | Run GPU gates (requires self-hosted g5 runner) |

### `aws-quality-gates.yml` (AWS GPU Validation)
| Input | Type | Default | Description |
|-------|------|---------|-------------|
| `run_aws_gates` | boolean | `false` | Run AWS g5.xlarge quality gates |

### `aws-g5-provision.yml` (AWS g5.xlarge Provisioning) — **NEW**
| Input | Type | Default | Description |
|-------|------|---------|-------------|
| `action` | choice | `provision` | `provision`, `validate-secrets`, `deprovision` |
| `region` | string | `us-east-1` | AWS region |
| `spot_price` | string | `0.50` | Max spot price USD/hour |
| `instance_name` | string | `q250-g5-functional-dod` | Instance Name tag |
| `dry_run` | boolean | `false` | Validate config only |

### `jetson-validation.yml` (Track B Validation)
| Input | Type | Default | Description |
|-------|------|---------|-------------|
| `stage` | choice | `all` | Pipeline stage: `all`, `deploy`, `build`, `calibrate`, `dla`, `power_thermal`, `benchmark`, `package` |
| `jetson_host` | string | `` | Jetson hostname/IP (overrides secret) |
| `skip_deploy` | boolean | `false` | Skip deployment step |
| `dry_run` | boolean | `false` | Show commands only |

---

## Setup Instructions

### 1. Deploy Secrets Infrastructure (One-Time)
```bash
./infrastructure/secrets/scripts/deploy_secrets_infra.sh \
  --environment prod \
  --github-org krill0188 \
  --github-repo Q250-V3-Opti
```

### 2. Onboard Credentials to AWS Secrets Manager
```bash
# Interactive (recommended — never logs secrets)
python3 infrastructure/secrets/scripts/onboard_secrets.py --interactive
```

### 3. Add GitHub Repository Secret
Go to: **Settings > Secrets and variables > Actions > New repository secret**
- **Name**: `AWS_ACCOUNT_ID`
- **Value**: Your 12-digit AWS Account ID

### 4. Provision g5.xlarge via GitHub Actions
1. Go to: **Actions > AWS g5.xlarge Provisioning > Run workflow**
2. Select **Action: `provision`**, configure region/price
3. Click **Run workflow**

### 5. Register Runner (on the provisioned instance)
```bash
# SSH to instance, then:
export GITHUB_REPO_OWNER=krill0188
export GITHUB_REPO_NAME=Q250-V3-Opti
~/Q250-V3-Opti/scripts/aws/setup_ci_runner.sh
```

### 6. Configure Branch Protection
Go to: **Settings > Branches > Add rule**
- Branch name pattern: `main`
- Check: "Require status checks to pass before merging"
- Search and add each required check from the list above

---

## Migration from Old Secrets Model

| Old (GitHub Secrets) | New (AWS Secrets Manager) | Migration |
|---------------------|---------------------------|-----------|
| `AWS_ACCESS_KEY_ID` | `hermes/g5xlarge/aws-credentials`.access_key_id | Onboard via `onboard_secrets.py` |
| `AWS_SECRET_ACCESS_KEY` | `hermes/g5xlarge/aws-credentials`.secret_access_key | Onboard via `onboard_secrets.py` |
| `AWS_REGION` | `hermes/g5xlarge/aws-credentials`.region | Onboard via `onboard_secrets.py` |
| `.env.aws-runner` GITHUB_PAT | `hermes/g5xlarge/github-pat`.pat | Onboard via `onboard_secrets.py` |

**After migration:** Remove old GitHub secrets (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`) — they are no longer used.

---

## Troubleshooting

### Runner Not Picking Up Jobs
- Verify runner labels match exactly: `self-hosted`, `cuda`, `g5`
- Check runner status in GitHub Settings > Actions > Runners
- Ensure runner process is running: `sudo systemctl status q250-ci-runner.service`

### TensorRT Not Found
- Verify TensorRT 8.6.x is installed: `python3 -c "import tensorrt; print(tensorrt.__version__)"`
- Check LD_LIBRARY_PATH includes TensorRT libs
- Run `scripts/ci/check_tensorrt_version.sh` manually

### CUDA Build Failures
- Verify CUDA 12.2: `nvcc --version`
- Check GPU compute capability: `nvidia-smi --query-gpu=compute_cap --format=csv,noheader`
- Ensure sm_86 is supported on A10G

### PR Blocked on Static Mode
- PRs cannot merge until functional validation runs on g5.xlarge
- Either provision runner and push to main, or run workflow_dispatch with `run_gpu_gates=true`
- Check `gate_results.json` artifact for validation_mode status

### OIDC Role Assumption Fails
- Verify `AWS_ACCOUNT_ID` secret matches your 12-digit AWS Account ID
- Check trust policy on `q250-v3-opti-prod-github-actions-role` includes `repo:krill0188/Q250-V3-Opti:*`
- Ensure GitHub Actions has `id-token: write` permission

### Instance Cannot Read Secrets
- Verify instance profile `q250-v3-opti-prod-g5-instance-profile` is attached
- Check IAM role `q250-v3-opti-prod-g5-instance-role` has `secretsmanager:GetSecretValue` on `hermes/g5xlarge/*`
- Check KMS key policy allows the role to decrypt

---

## Related Documentation
- [AWS g5.xlarge Provisioning Guide](AWS_G5_PROVISIONING_GUIDE.md) — **Updated for secrets-first architecture**
- [Deployment Guide](DEPLOYMENT_GUIDE.md)
- [Jetson Validation Pipeline](README_JETSON_SSH.md)
- [Execution Guide](EXECUTION_GUIDE.md)
- [Secrets Infrastructure README](../infrastructure/secrets/README.md)
- [Credential Rotation Runbook](../infrastructure/secrets/docs/credential-rotation-runbook.md)