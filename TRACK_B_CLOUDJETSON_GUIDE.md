# Track B: Cloud Jetson AGX Orin 64GB Provisioning & Validation Guide

## ⚠️ Critical Finding: Provider Correction

**Lambda Labs and RunPod do NOT offer Jetson AGX Orin (ARM64) instances.**
- They only offer x86_64 datacenter GPUs (A100, H100, RTX, etc.)
- They cannot run ARM64 sm_87 Jetson Orin workloads
- All Lambda Labs/RunPod workflows/scripts have been updated with warnings

**✅ Verified Provider: CloudJetson (cloudjetson.com)**
- Real Jetson AGX Orin 64GB instances
- ~$1.70/hour for AGX Orin 64GB (2 DLA cores)
- Full SSH/VNC access, JetPack 6.x pre-installed
- ARM64 architecture, sm_87 compute capability

---

## Track B: 6 Critical Gates (Stop Condition Gates)

These are **non-negotiable** gates for Target Characteristic DoD 20%:

| Gate | Description | Evidence Required |
|------|-------------|-------------------|
| **1. DLA Execution** | Deep Learning Accelerator cores verification + layer assignment benchmarks | DLA benchmark CSV |
| **2. Native INT8 .calib Cache** | INT8 calibration cache generation (entropy + percentile 99.9th) + engine creation | `.calib` and `.engine` SHA256 checksums |
| **3. ARM64 sm_87 Engine** | TensorRT engine creation on ARM64 sm_87 + FP16/INT8 benchmarks | ARM64 engine verification output |
| **4. Power/Thermal Profiling** | MAXN mode tegrastats 60s monitoring + 0 throttling + ≤85°C + CSV export | `tegrastats` CSV log |
| **5. ARM64 Binary Deployment** | ARM64 `.so`/`.engine` + SHA256/MANIFEST + execution verification | Deploy package SHA256 |
| **6. End-to-End Integration** | Full validation: `jetson_verify.sh --full` PASS | System-wide verification PASS |

---

## Quick Start: Manual Provisioning (Recommended)

### Step 1: Get CloudJetson API Key
1. Go to: https://cloudjetson.com/settings/api-keys
2. Create API key
3. Copy the key

### Step 2: Configure API Key
```bash
# Edit the config file
nano /Users/amaster/Q250-V3-Opti/.env.cloudjetson

# Set your API key:
export CLOUDJETSON_API_KEY="your-actual-api-key-here"

# Source it
source /Users/amaster/Q250-V3-Opti/.env.cloudjetson
```

### Step 3: Provision CloudJetson Instance
```bash
# Dry-run first to validate config
./scripts/cloud/jetson-orin/provision_cloudjetson.sh --dry-run

# Actual provisioning (takes 3-5 minutes)
./scripts/cloud/jetson-orin/provision_cloudjetson.sh

# Or with custom settings:
./scripts/cloud/jetson-orin/provision_cloudjetson.sh \
  --instance-type jetson-agx-orin-64gb \
  --region us-west-2 \
  --disk-size 200
```

### Step 4: Update SSH Config
After provisioning, you'll get a public IP. Update the SSH config:
```bash
nano ~/.config/q250/jetson.env

# Update JETSON_HOST with the actual IP:
export JETSON_HOST="<cloudjetson-instance-ip>"
export JETSON_USER="ubuntu"
export JETSON_KEY="~/.ssh/q250_jetson_orin_cloudjetson_key"
```

### Step 5: Run Track B Validation
```bash
# Full validation (deploys code, builds, calibrates, runs all 6 gates)
./scripts/jetson_phase2_validate.sh --gate all

# Or without re-deploying if already deployed:
./scripts/jetson_phase2_validate.sh --skip-deploy --gate all

# Run specific gate:
./scripts/jetson_phase2_validate.sh --gate 1  # DLA only
./scripts/jetson_phase2_validate.sh --gate 2  # INT8 cache only
./scripts/jetson_phase2_validate.sh --gate 4  # Power/thermal only
```

---

## Alternative: GitHub Actions (CI/CD)

### Option A: Using GitHub Workflow (requires CLOUDJETSON_API_KEY secret)
1. Go to GitHub repo → Settings → Secrets and variables → Actions
2. Add secret: `CLOUDJETSON_API_KEY` = your CloudJetson API key
3. Go to Actions → "Q250-V3-Opti CloudJetson Jetson Orin Provisioning (Track B)"
4. Click "Run workflow" → Select action: `provision-and-validate`
5. Workflow provisions instance, runs all 6 gates, uploads artifacts

### Option B: Separate Steps
```bash
# 1. Provision only
gh workflow run cloudjetson-provision.yml -f action=provision

# 2. Validate (after provision completes)
gh workflow run cloudjetson-provision.yml -f action=validate

# 3. Or combined:
gh workflow run cloudjetson-provision.yml -f action=provision-and-validate

# 4. Deprovision when done:
gh workflow run cloudjetson-provision.yml -f action=deprovision
```

---

## Validation Scripts Reference

### Main Validation Scripts
| Script | Purpose |
|--------|---------|
| `scripts/jetson_phase2_validate.sh` | **Primary** - 6 Gates validation (run on Jetson) |
| `scripts/ssh_jetson_setup.sh` | SSH automation pipeline (run from host) |
| `scripts/jetson_pipeline.sh` | Individual pipeline stages |
| `scripts/jetson_verify.sh` | System-wide verification |

### Running via SSH from Host
```bash
# Deploy code to Jetson
./scripts/ssh_jetson_setup.sh --host <IP> --user ubuntu --key <key> --stage deploy

# Build CUDA kernels (sm_87)
./scripts/ssh_jetson_setup.sh --host <IP> --user ubuntu --key <key> --stage build

# Run INT8 calibration
./scripts/ssh_jetson_setup.sh --host <IP> --user ubuntu --key <key> --stage calibrate

# Test DLA
./scripts/ssh_jetson_setup.sh --host <IP> --user ubuntu --key <key> --stage dla

# Power/thermal profiling
./scripts/ssh_jetson_setup.sh --host <IP> --user ubuntu --key <key> --stage power_thermal

# Benchmarks
./scripts/ssh_jetson_setup.sh --host <IP> --user ubuntu --key <key> --stage benchmark

# Create deploy package
./scripts/ssh_jetson_setup.sh --host <IP> --user ubuntu --key <key> --stage package

# Full pipeline (all stages)
./scripts/ssh_jetson_setup.sh --host <IP> --user ubuntu --key <key> --stage all
```

---

## Expected Artifacts (for Reviewer)

After successful Track B validation, these artifacts are produced:

| Gate | Artifact | Location |
|------|----------|----------|
| 1 | DLA benchmark CSV | `profiling/dla_benchmarks.csv` |
| 2 | `.calib` + `.engine` SHA256 | `tensorrt_models/*.calib`, `*.engine` |
| 3 | ARM64 engine verification | Terminal output + `deploy_package/` |
| 4 | `tegrastats` CSV log | `profiling/tegrastats_gate4_60s.csv` |
| 5 | Deploy package + SHA256 | `q250-v3-opti-phase2-jetson-orin-*.tar.gz` + `.sha256` |
| 6 | `jetson_verify.sh --full` PASS | Terminal output |

---

## Cost Estimate

| Item | Cost |
|------|------|
| CloudJetson AGX Orin 64GB | ~$1.70/hour |
| Estimated validation time | ~30-60 minutes |
| **Total estimated cost** | **~$1.00 - $2.00** |

---

## Troubleshooting

### SSH Connection Issues
```bash
# Test SSH
ssh -i ~/.ssh/q250_jetson_orin_cloudjetson_key ubuntu@<IP> 'echo OK'

# If key permissions issue:
chmod 600 ~/.ssh/q250_jetson_orin_cloudjetson_key
```

### TensorRT Not Available
```bash
# On Jetson, verify TensorRT:
python3 -c "import tensorrt; print(tensorrt.__version__)"
# If missing: JetPack 6.x includes TensorRT 8.6.x
```

### DLA Not Available
```bash
# Check DLA cores (some Orin variants have 0):
python3 -c "import tensorrt as trt; l=trt.Logger(trt.Logger.WARNING); b=trt.Builder(l); print(b.num_DLA_cores)"
```

### Power Mode Issues
```bash
# Check current mode:
nvpmodel -q

# Set to MAXN (mode 0):
sudo nvpmodel -m 0
```

---

## Files Updated for Track B

| File | Change |
|------|--------|
| `.github/workflows/lambda-labs-provision.yml` | Updated warning: references CloudJetson |
| `.github/workflows/runpod-provision.yml` | Added warning: no Jetson Orin, references CloudJetson |
| `.github/workflows/cloudjetson-provision.yml` | **Primary** Track B workflow (unchanged, ready) |
| `scripts/cloud/jetson-orin/provision_cloudjetson.sh` | **Primary** Track B provisioning script |
| `scripts/cloud/jetson-orin/provision_lambda_labs.sh` | Updated: references CloudJetson |
| `scripts/cloud/jetson-orin/provision_runpod.sh` | Updated: no Jetson Orin warning |
| `scripts/jetson_phase2_validate.sh` | 6 Gates validation (ready) |
| `scripts/ssh_jetson_setup.sh` | SSH pipeline (ready) |
| `~/.config/q250/jetson.env` | SSH config template (update JETSON_HOST) |
| `.env.cloudjetson` | API key config template (add CLOUDJETSON_API_KEY) |

---

## Next Steps

1. **User Action Required**: Get CloudJetson API key and add to `.env.cloudjetson`
2. **Provision**: Run `./scripts/cloud/jetson-orin/provision_cloudjetson.sh`
3. **Update Config**: Set `JETSON_HOST` in `~/.config/q250/jetson.env` with provisioned IP
4. **Validate**: Run `./scripts/jetson_phase2_validate.sh --gate all`
5. **Review**: Share artifacts with reviewer for Gate 1-6 verification
6. **Deprovision**: Terminate instance when validation complete

---

*Generated: $(date -u '+%Y-%m-%d %H:%M:%S UTC')*
*Task: t_d7b16cf2 - Provision Cloud Jetson AGX Orin 64GB and run Track B 6 Critical Gates*