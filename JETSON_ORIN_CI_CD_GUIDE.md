# Q250-V3-Opti: Jetson Orin CI/CD Pipeline (Track B)

Complete CI/CD pipeline for Jetson Orin validation using CloudJetson device farm.
Includes provisioning, health check, DLA hello-world sample, and automated deprovisioning.

## Overview

This pipeline implements the **Track B Jetson Orin CI/CD** for Target Characteristic DoD validation:

- **Provision**: CloudJetson AGX Orin 64GB instance (JetPack 6.x, ARM64, sm_87)
- **Health Check**: Validates CPU, GPU, DLA, TensorRT, CUDA, JetPack
- **DLA Hello World**: Runs minimal TensorRT engine on DLA hardware
- **Deprovision**: Cleans up resources automatically

## Quick Start

### Prerequisites

1. **CloudJetson account** at https://cloudjetson.com
2. **API Key** from https://cloudjetson.com/settings/api-keys
3. **GitHub Secrets** configured (see below)

### GitHub Secrets Setup

Go to Repository → Settings → Secrets and variables → Actions → New repository secret:

| Secret | Value | Description |
|--------|-------|-------------|
| `CLOUDJETSON_API_KEY` | `your-api-key` | CloudJetson API key |

### Run Pipeline

**Via GitHub UI:**
1. Go to Actions → "Q250-V3-Opti Jetson Orin CI/CD Pipeline (Track B)"
2. Click "Run workflow"
3. Select action: `full-pipeline`
4. Click "Run workflow"

**Via GitHub CLI:**
```bash
# Full pipeline (provision → health check → DLA hello world → deprovision)
gh workflow run jetson-orin-ci.yml -f action=full-pipeline

# Provision only (for manual testing)
gh workflow run jetson-orin-ci.yml -f action=provision-only -f keep_instance=true

# Health check on existing instance
gh workflow run jetson-orin-ci.yml -f action=health-check-only

# DLA hello world on existing instance
gh workflow run jetson-orin-ci.yml -f action=dla-hello-world -f dla_core=0 -f precision=fp16

# Deprovision
gh workflow run jetson-orin-ci.yml -f action=deprovision-only
```

## Pipeline Actions

| Action | Description | Duration | Cost |
|--------|-------------|----------|------|
| `full-pipeline` | Complete: provision → health → DLA → deprovision | 10-15 min | ~$2-4 |
| `provision-only` | Provision instance only | 3-5 min | ~$1.70/hr |
| `health-check-only` | Run health check on existing instance | 1-2 min | - |
| `dla-hello-world` | Run DLA sample on existing instance | 2-3 min | - |
| `deprovision-only` | Terminate instance | 1-2 min | - |

## Input Parameters

| Parameter | Default | Options | Description |
|-----------|---------|---------|-------------|
| `action` | `full-pipeline` | See above | Pipeline action |
| `instance_type` | `jetson-agx-orin-64gb` | AGX Orin 64GB, Orin NX 16GB, Orin NX 8GB | CloudJetson instance type |
| `region` | `us-west-2` | us-west-2, eu-west-1, ap-southeast-1 | CloudJetson region |
| `instance_name` | `q250-jetson-orin-ci` | string | Instance name tag |
| `disk_size_gb` | `100` | 50-500 | Disk size in GB |
| `dla_core` | `0` | 0, 1 | DLA core to target |
| `precision` | `fp16` | fp16, int8, fp32 | Precision for DLA sample |
| `no_fallback` | `false` | true, false | Fail if DLA not available |
| `keep_instance` | `false` | true, false | Keep instance for debugging |
| `dry_run` | `false` | true, false | Validate config only |

## Pipeline Stages

### 1. Provision CloudJetson Instance

- Creates SSH key pair (ed25519)
- Uploads public key to CloudJetson
- Provisions instance with cloud-init user data
- Waits for SSH readiness
- Verifies hardware: ARM64, sm_87, DLA cores, JetPack 6.x

**Outputs:** `instance_id`, `public_ip`, `key_file`, `arm64_confirmed`, `sm87_confirmed`

### 2. Health Check

Runs `scripts/jetson_health_check.sh` on Jetson:

| Check | Description |
|-------|-------------|
| CPU | ARM64 architecture, Cortex-A78AE, core count |
| GPU | Orin GPU detected, compute capability 8.7 (sm_87) |
| CUDA | nvcc available, CUDA toolkit installed |
| TensorRT | Importable, version reported |
| DLA | Cores detected, FP16/INT8 fast path |
| JetPack | Version 6.x, L4T release |
| Python Deps | pycuda, numpy, onnx, torch |

**Exit Codes:**
- `0` = All checks passed
- `2` = Passed with warnings
- `1` = Critical failures

### 3. DLA Hello World

Runs `scripts/dla_hello_world.py` on Jetson:

- Builds minimal TensorRT engine (ReLU activation network)
- Targets specified DLA core with GPU fallback
- Runs 20 inference iterations
- Reports latency (mean/min/max), FPS
- Validates ReLU output correctness

**Exit Codes:**
- `0` = Success (ran on DLA or GPU fallback)
- `2` = DLA not available (ran on GPU fallback)
- `1` = Failure

### 4. Deprovision

- Terminates CloudJetson instance via API
- Optionally keeps instance running (`keep_instance=true`)
- Preserves SSH key for future use

## Artifacts

### Instance Info Artifact
Uploaded as `cloudjetson-instance-info`:
```bash
INSTANCE_ID="cj-xxxxx"
PUBLIC_IP="1.2.3.4"
KEY_FILE="/home/runner/.ssh/q250_jetson_orin_cloudjetson_key"
REGION="us-west-2"
INSTANCE_TYPE="jetson-agx-orin-64gb"
PROVISIONED_AT="2026-12-08 10:30:00 UTC"
ARM64_CONFIRMED="true"
SM87_CONFIRMED="true"
```

### Workflow Summaries
Each job generates a detailed summary in GitHub Actions UI with:
- Instance details
- Health check results
- DLA benchmark numbers
- Pass/fail status

## SSH/Serial Access Documentation

### SSH Access (Primary)

```bash
# From workflow artifacts or local provisioning
ssh -i ~/.ssh/q250_jetson_orin_cloudjetson_key ubuntu@<PUBLIC_IP>

# Or from local .cloudjetson_instance_info
source .cloudjetson_instance_info
ssh -i "$KEY_FILE" ubuntu@"$PUBLIC_IP"
```

### Serial Console (CloudJetson)

CloudJetson provides VNC/serial console access via their web dashboard:
1. Log into https://cloudjetson.com
2. Go to Instances → Your Instance
3. Click "Console" or "VNC" for graphical access

### File Transfer

```bash
# Upload to Jetson
scp -i ~/.ssh/q250_jetson_orin_cloudjetson_key local_file.py ubuntu@<IP>:~/

# Download from Jetson
scp -i ~/.ssh/q250_jetson_orin_cloudjetson_key ubuntu@<IP>:~/remote_file.py ./
```

### Port Forwarding

```bash
# Forward Jetson's Jupyter (8888) to local
ssh -i ~/.ssh/q250_jetson_orin_cloudjetson_key -L 8888:localhost:8888 ubuntu@<IP>

# Forward TensorBoard (6006)
ssh -i ~/.ssh/q250_jetson_orin_cloudjetson_key -L 6006:localhost:6006 ubuntu@<IP>
```

## Health Check Script Details

### `scripts/jetson_health_check.sh`

Standalone script for quick hardware validation. Run directly on Jetson:

```bash
# On Jetson
./scripts/jetson_health_check.sh

# Via SSH from host
ssh -i key ubuntu@IP "bash -s" < scripts/jetson_health_check.sh
```

**Checks performed:**

1. **CPU Architecture**: `uname -m` → aarch64, `/proc/cpuinfo` → Cortex-A78AE
2. **GPU Visibility**: `nvidia-smi` → name, compute capability, memory, driver
3. **CUDA Toolkit**: `nvcc --version`, `/usr/local/cuda` existence
4. **TensorRT & DLA**: Python import, `builder.num_DLA_cores`, FP16/INT8 fast path
5. **JetPack**: `dpkg -l nvidia-jetpack`, `/etc/nv_tegra_release`
6. **Python Dependencies**: pycuda, numpy, onnx, torch

**Output format:**
```
============================================================
  Q250-V3-Opti Jetson Orin Health Check
  2026-12-08 10:30:00 UTC
============================================================

[INFO]  Check 1/6: CPU Architecture & Core Count
[OK]    ARM64 architecture confirmed
[INFO]  CPU cores: 12
[OK]    Cortex-A78AE (Orin) CPU detected

[INFO]  Check 2/6: GPU Visibility & Compute Capability
[OK]    Jetson Orin GPU detected
[OK]    sm_87 (Orin) confirmed
[INFO]  GPU Memory: 32768 MiB
[INFO]  Driver Version: 550.54.15

...

============================================================
  Jetson Orin Health Check Summary
============================================================
[OK]  ALL CHECKS PASSED - Jetson Orin ready for DLA workloads
```

## DLA Hello World Details

### `scripts/dla_hello_world.py`

Minimal TensorRT sample that exercises DLA:

```bash
# On Jetson
python3 scripts/dla_hello_world.py [--device DLA_CORE] [--precision fp16|int8|fp32] [--no-fallback]

# Via SSH
ssh -i key ubuntu@IP "python3 ~/dla_hello_world.py --device 0 --precision fp16"
```

**Network Architecture:**
```
Input (1, 3, 224, 224) → ReLU Activation → Output
```

**Features:**
- Explicit batch network (ONNX-style)
- FP16/INT8/FP32 precision support
- DLA core targeting with GPU fallback
- 20-iteration benchmark with statistics
- ReLU output validation (all values ≥ 0)

**Example Output:**
```
============================================================
  Q250-V3-Opti Hello World TensorRT DLA Sample
============================================================

[INFO]  DLA cores available: 2
[INFO]  FP16 fast path: True
[INFO]  INT8 fast path: True
[INFO]  Targeting DLA core 0 with GPU fallback enabled
[INFO]  Building TensorRT engine...
[OK]    Engine built successfully (3 layers)
[INFO]  Execution context created
[INFO]  Input shape: (1, 3, 224, 224)
[INFO]  Output shape: (1, 3, 224, 224)
[INFO]  Running inference...
[OK]    Inference completed successfully!
[INFO]    Mean latency: 1.23 ms
[INFO]    Min latency:  1.15 ms
[INFO]    Max latency:  1.45 ms
[INFO]    FPS: 813.0
[OK]    Output validation: ReLU activation correct (all values >= 0)

[OK]  HELLO WORLD DLA SAMPLE: SUCCESS
============================================================
```

## Cost Estimation

| Component | Rate | Typical Duration | Cost |
|-----------|------|------------------|------|
| CloudJetson AGX Orin 64GB | $1.70/hr | 10-15 min | $0.30-0.45 |
| CloudJetson Orin NX 16GB | ~$0.90/hr | 10-15 min | $0.15-0.25 |
| **Full pipeline** | | | **~$0.50-1.00** |

## Troubleshooting

### Provisioning Fails

```bash
# Check API key
echo $CLOUDJETSON_API_KEY

# Test API connectivity
curl -H "Authorization: Bearer $CLOUDJETSON_API_KEY" \
  https://api.cloudjetson.com/v1/instance-types

# Check instance type availability
# Some regions may not have AGX Orin 64GB
```

### SSH Connection Fails

```bash
# Verify key permissions
chmod 600 ~/.ssh/q250_jetson_orin_cloudjetson_key

# Test SSH manually
ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 \
  -i ~/.ssh/q250_jetson_orin_cloudjetson_key ubuntu@<IP> "echo OK"

# Check instance status in CloudJetson dashboard
```

### Health Check Fails

| Failure | Resolution |
|---------|------------|
| ARM64 not confirmed | Wrong instance type (x86_64), reprovision |
| sm_87 not confirmed | Not Orin GPU, check instance type |
| TensorRT not available | JetPack incomplete, wait for cloud-init or reprovision |
| DLA cores = 0 | Orin NX 8GB has 0 DLA cores - expected |

### DLA Hello World Fails

| Error | Resolution |
|-------|------------|
| TensorRT import error | Wait for cloud-init to complete (3-5 min after SSH ready) |
| DLA not available | Use `--no-fallback false` (default) for GPU fallback |
| CUDA OOM | Reduce batch size or use smaller network |
| pycuda not installed | Cloud-init installs it; wait or install manually |

### Instance Not Deprovisioned

```bash
# Manual deprovision via API
curl -X DELETE "https://api.cloudjetson.com/v1/instances/$INSTANCE_ID" \
  -H "Authorization: Bearer $CLOUDJETSON_API_KEY"

# Or via CloudJetson dashboard
```

## Integration with Local Scripts

The pipeline uses these existing scripts:
- `scripts/jetson_health_check.sh` - New health check
- `scripts/dla_hello_world.py` - New DLA sample
- `scripts/cloud/jetson-orin/provision_cloudjetson.sh` - Local provisioning
- `scripts/cloud/jetson-orin/user_data_jetson_orin.sh` - Cloud-init setup
- `scripts/ssh_jetson_setup.sh` - Full validation pipeline
- `scripts/jetson_phase2_validate.sh` - 6-gate validation

## Files Created

```
.github/workflows/
└── jetson-orin-ci.yml          # Main CI/CD pipeline

scripts/
├── jetson_health_check.sh      # Health check (CPU, GPU, DLA, TensorRT, CUDA, JetPack)
└── dla_hello_world.py          # DLA TensorRT hello world sample
```

## References

- CloudJetson: https://cloudjetson.com
- Track B Guide: `TRACK_B_CLOUDJETSON_GUIDE.md`
- SSH Automation: `README_JETSON_SSH.md`
- Phase 2 Validation: `docs/PHASE2_JETSON_ORIN_VALIDATION_PLAN.md`
- Critical Gates: `docs/CRITICAL_GATES_TRACK_B_5_GATES_ACCEPTANCE_CRITERIA.md`