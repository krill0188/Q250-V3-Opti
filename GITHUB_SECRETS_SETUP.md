# GitHub Actions Secrets Configuration for Q250-V3-Opti

This document lists all required GitHub repository secrets for the CI/CD pipeline.

## Required Secrets

### AWS Credentials (for g5.xlarge runner provisioning)
| Secret Name | Description | Required For |
|-------------|-------------|--------------|
| `AWS_ACCESS_KEY_ID` | AWS access key with EC2 permissions | AWS g5.xlarge runner provisioning |
| `AWS_SECRET_ACCESS_KEY` | AWS secret access key | AWS g5.xlarge runner provisioning |
| `AWS_REGION` | AWS region (e.g., `us-east-1`) | AWS g5.xlarge runner provisioning |

### GitHub Token (auto-provided)
| Secret Name | Description | Required For |
|-------------|-------------|--------------|
| `GITHUB_TOKEN` | Auto-provided by GitHub Actions | Docker image publishing, Release creation |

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

## Self-Hosted GPU Runner Labels

The CI pipeline uses the following labels for self-hosted runners:

### AWS g5.xlarge Runner (A10G GPU, sm_86)
Labels: `self-hosted`, `cuda`, `g5`, `linux`, `x64`

**Required Software:**
- Ubuntu 22.04 LTS
- NVIDIA Driver 535+
- CUDA Toolkit 12.2
- TensorRT 8.6.x
- Docker 24+
- GitHub Actions Runner 2.311+

**Setup Script:** `scripts/aws/setup_g5_runner.sh`

### Jetson Orin Runner (ARM64, sm_87) - Track B
Labels: `self-hosted`, `jetson`, `orin`, `arm64`, `linux`

**Required Software:**
- JetPack 6.0+ (L4T 36.2+)
- CUDA 12.2 (via JetPack)
- TensorRT 8.6+ (via JetPack)
- Docker 24+
- GitHub Actions Runner (ARM64)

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

### `jetson-validation.yml` (Track B Validation)
| Input | Type | Default | Description |
|-------|------|---------|-------------|
| `stage` | choice | `all` | Pipeline stage: `all`, `deploy`, `build`, `calibrate`, `dla`, `power_thermal`, `benchmark`, `package` |
| `jetson_host` | string | `` | Jetson hostname/IP (overrides secret) |
| `skip_deploy` | boolean | `false` | Skip deployment step |
| `dry_run` | boolean | `false` | Show commands only |

## Setup Instructions

### 1. Configure Repository Secrets
```bash
# Go to: Settings > Secrets and variables > Actions > New repository secret
# Add each secret from the tables above
```

### 2. Provision AWS g5.xlarge Self-Hosted Runner
```bash
# Run the setup script on a fresh Ubuntu 22.04 instance
./scripts/aws/setup_g5_runner.sh

# Or use the provisioning workflow:
# GitHub Actions > AWS g5.xlarge Provisioning > Run workflow
```

### 3. Register Runner with Labels
```bash
# The setup script automatically registers with labels: self-hosted,cuda,g5
# Verify in: Settings > Actions > Runners > Self-hosted runners
```

### 4. Configure Branch Protection
```bash
# Go to: Settings > Branches > Add rule
# Branch name pattern: main
# Check: "Require status checks to pass before merging"
# Search and add each required check from the list above
```

## Troubleshooting

### Runner Not Picking Up Jobs
- Verify runner labels match exactly: `self-hosted`, `cuda`, `g5`
- Check runner status in GitHub Settings > Actions > Runners
- Ensure runner process is running: `sudo systemctl status actions.runner.*`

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

## Related Documentation
- [AWS CI Runner Setup](AWS_CI_RUNNER_SETUP.md)
- [Deployment Guide](DEPLOYMENT_GUIDE.md)
- [Jetson Validation Pipeline](README_JETSON_SSH.md)
- [Execution Guide](EXECUTION_GUIDE.md)
