# Jetson Orin Provisioning & Validation Environment Guide

## Overview

This document describes the complete process for provisioning a Jetson Orin (AGX Orin 64GB) and configuring the validation environment for Q250-V3-Opti Track B Target Characteristic DoD validation.

**Target**: Jetson AGX Orin 64GB (sm_87 compute capability, 2 DLA cores)
**JetPack**: 6.x
**CUDA**: 12.x
**TensorRT**: 10.x (via JetPack 6.x)

## Provisioning Options

### Option 1: CloudJetson (Recommended for Track B)

CloudJetson is the primary verified provider for Jetson AGX Orin (ARM64) rental.

**Cost**: ~$1.70/hour for AGX Orin 64GB

**Prerequisites**:
1. CloudJetson account at https://cloudjetson.com
2. API key from https://cloudjetson.com/settings/api-keys
3. SSH key pair for access

**Provisioning Command**:
```bash
export CLOUDJETSON_API_KEY=<your_api_key>
cd /Users/amaster/Q250-V3-Opti
./scripts/cloud/jetson-orin/provision_cloudjetson.sh
```

**What the script does**:
1. Creates/imports SSH key pair (`~/.ssh/q250_jetson_orin_cloudjetson_key`)
2. Uploads public key to CloudJetson
3. Provisions `jetson-agx-orin-64gb` instance in `us-west-2`
4. Injects cloud-init user data that:
   - Updates system packages
   - Installs CUDA 12.2 toolkit
   - Installs TensorRT via pip
   - Creates Python venv with dependencies (numpy, torch, onnx, pycuda)
   - Clones Q250-V3-Opti repository
   - Builds CUDA kernels for sm_87
   - Sets MAXN power mode
5. Waits for SSH readiness
6. Verifies Jetson Orin hardware (ARM64, sm_87, DLA cores)
7. Saves instance info to `/tmp/q250_jetson_orin_cloudjetson_info.sh`

**Output**: Instance ID, Public IP, SSH command, estimated cost

### Option 2: Physical Jetson Orin

If you have physical hardware:

1. Flash JetPack 6.x using SDK Manager
2. Configure network access (static IP recommended)
3. Create SSH key and deploy to device:
   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_q250 -C "q250-jetson-ci" -N ""
   ssh-copy-id -i ~/.ssh/id_ed25519_q250.pub jetson@<JETSON_IP>
   ```
4. Set GitHub secrets for CI/CD (see `GITHUB_SECRETS_SETUP.md`)

### Option 3: Lambda Labs / RunPod (NOT SUPPORTED)

**Important**: Lambda Labs and RunPod do NOT offer Jetson AGX Orin (ARM64) instances — they only provide x86_64 datacenter GPUs (A10G, H100, etc.). These are suitable for Track A (functional validation) but NOT for Track B (target characteristic DoD requiring sm_87, DLA, ARM64 native validation).

## Validation Environment Setup

Once the Jetson Orin is provisioned and accessible via SSH, run the validation workspace setup:

### Automated Setup (Recommended)

```bash
# On the Jetson Orin (via SSH)
cd /home/ubuntu/Q250-V3-Opti
./scripts/validation/setup_jetson_validation_workspace.sh --stage all
```

### Manual Stage-by-Stage

```bash
# Stage 1: Verify hardware & software stack
./scripts/validation/setup_jetson_validation_workspace.sh --stage verify

# Stage 2: Install/verify monitoring tools
./scripts/validation/setup_jetson_validation_workspace.sh --stage tools

# Stage 3: Build TensorRT reference engines
./scripts/validation/setup_jetson_validation_workspace.sh --stage models

# Stage 4: Run acceptance criteria validation
./scripts/validation/setup_jetson_validation_workspace.sh --stage validation
```

## Acceptance Criteria

All three criteria must pass for the validation environment to be considered ready:

### 1. `tegrastats` shows all cores, DLA, GPU freq

**Verification**:
```bash
tegrastats --interval 1000 --logfile /dev/stdout --strlen 0
```

**Expected output includes**:
- CPU cores with frequencies (e.g., `CPU [10%@1200,20%@1500,15%@1200,10%@1200]`)
- GPU frequency (e.g., `GPU 45%@800`)
- DLA/GR3D frequency (e.g., `GR3D 45%@800`)
- Power rails (e.g., `VDD_GPU 1234mW VDD_CPU 567mW VDD_SOC 890mW`)

### 2. `nvidia-smi` equivalent works

**Verification**:
```bash
nvidia-smi
```

**Expected output includes**:
- GPU name: "Orin" or "T234"
- Compute Capability: 8.7
- Driver version
- Memory usage
- GPU utilization

### 3. Sample TensorRT INT8 inference runs without error

**Verification**:
```bash
python3 -c "
import tensorrt as trt
import pycuda.driver as cuda
import pycuda.autoinit
import numpy as np
import time

logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)
with open('tensorrt_models/audio_classifier_int8_percentile.engine', 'rb') as f:
    engine = runtime.deserialize_cuda_engine(f.read())

context = engine.create_execution_context()
input_shape = (1, 1, 157, 40)
test_input = np.random.randn(*input_shape).astype(np.float32)

input_binding = engine.get_binding_index('input')
output_binding = engine.get_binding_index('output')
d_input = cuda.mem_alloc(test_input.nbytes)
output_shape = list(engine.get_binding_shape(output_binding))
output_shape[0] = input_shape[0]
d_output = cuda.mem_alloc(np.prod(output_shape) * 4)

# Warmup + benchmark
for _ in range(10):
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
cuda.Context.synchronize()

times = []
for _ in range(50):
    start = time.perf_counter()
    cuda.memcpy_htod(d_input, test_input)
    context.execute_v2([int(d_input), int(d_output)])
    cuda.Context.synchronize()
    times.append(time.perf_counter() - start)

import numpy as np
times = np.array(times)
print(f'Mean latency: {np.mean(times)*1000:.2f} ms')
print(f'FPS: {1.0/np.mean(times):.1f}')
print('SUCCESS: TensorRT INT8 inference completed without error')
"
```

**Expected**: No errors, latency printed, "SUCCESS" message.

## Validation Workspace Contents

After running the setup script, the validation workspace contains:

```
validation_workspace/
├── tensorrt_models/
│   ├── audio_classifier_fp16.engine          # FP16 baseline
│   ├── audio_classifier_int8_entropy.engine  # INT8 Entropy calibration
│   ├── audio_classifier_int8_percentile.engine  # INT8 Percentile calibration
│   ├── *.calib                               # Calibration cache files
├── checkpoints/
│   ├── binary/best_model.pth
│   └── multiclass/best_model.pth
├── calibration_data/
│   ├── calibration_data.npy
│   └── calibration_metadata.json
├── monitor_power.sh                          # Power/thermal monitoring wrapper
├── parse_tegrastats.py                       # Tegrastats log parser
├── *.log                                     # Build logs
└── validation_results/                       # Validation outputs
```

## Power/Thermal Monitoring

### Quick Monitoring (tegrastats)
```bash
# Real-time monitoring
tegrastats --interval 1000

# Log to file for 60 seconds
tegrastats --interval 1000 --logfile tegrastats.log --strlen 0 &
sleep 60
pkill tegrastats
```

### Detailed Monitoring (INA3221 + Thermal Zones)
```bash
# Run the monitoring wrapper
./validation_workspace/monitor_power.sh 1800 1000 power_thermal_log.csv

# Parse tegrastats log
python3 validation_workspace/parse_tegrastats.py tegrastats.log tegrastats.csv
```

### Power Mode Testing
```bash
# Check current mode
nvpmodel -q

# Set MAXN mode (maximum performance)
sudo nvpmodel -m 0
sudo jetson_clocks

# Set 30W mode
sudo nvpmodel -m 1

# Set 15W mode
sudo nvpmodel -m 2
```

## DLA Validation

```bash
# Check DLA availability
python3 -c "
import tensorrt as trt
logger = trt.Logger(trt.Logger.WARNING)
builder = trt.Builder(logger)
print(f'DLA cores: {builder.num_DLA_cores}')
print(f'FP16 fast: {builder.platform_has_fast_fp16}')
print(f'INT8 fast: {builder.platform_has_fast_int8}')
"

# Test DLA execution context
python3 scripts/validate_dla_execution.py \
    --engine tensorrt_models/audio_classifier_int8_percentile.engine \
    --output-dir profiling
```

## CI/CD Integration

For GitHub Actions CI integration, configure these secrets:

| Secret | Description |
|--------|-------------|
| `JETSON_HOST` | Jetson hostname/IP (e.g., `jetson.local` or public IP) |
| `JETSON_USER` | SSH username (default: `jetson` or `ubuntu`) |
| `JETSON_KEY_BASE64` | Base64-encoded ed25519 private key |

Generate the base64 key:
```bash
PRIVATE_KEY_B64=$(base64 -b 0 -i ~/.ssh/id_ed25519_q250 | tr -d '\n')
gh secret set JETSON_KEY_BASE64 --repo <owner>/<repo> --body "$PRIVATE_KEY_B64"
gh secret set JETSON_HOST --repo <owner>/<repo> --body "jetson.local"
gh secret set JETSON_USER --repo <owner>/<repo> --body "jetson"
```

## Troubleshooting

### SSH Connection Issues
- Verify hostname/IP resolves: `ping jetson.local`
- Check SSH key permissions: `chmod 600 ~/.ssh/id_ed25519_q250`
- Verify authorized_keys on Jetson: `ssh jetson@jetson.local "cat ~/.ssh/authorized_keys"`

### CUDA/TensorRT Issues
- Reboot after cloud-init: `sudo reboot`
- Check nvidia-smi: `nvidia-smi`
- Reinstall TensorRT: `pip install --force-reinstall tensorrt`

### DLA Not Available
- Orin NX 8GB has 0 DLA cores
- AGX Orin 64GB has 2 DLA cores
- Verify with: `python3 -c "import tensorrt as trt; print(trt.Builder(trt.Logger()).num_DLA_cores)"`

### tegrastats Not Showing DLA/GPU Freq
- Requires JetPack 6.x
- Run with sudo for full access: `sudo tegrastats`
- Check kernel debugfs: `ls /sys/kernel/debug/bpmp/debug/clk/`

## Rollback Plan

If provisioning fails:
1. CloudJetson: Instance auto-terminates on script failure
2. Manual cleanup: Delete instance via CloudJetson dashboard or API
3. SSH keys: Remove from CloudJetson and local `~/.ssh/`
4. GitHub secrets: `gh secret delete JETSON_KEY_BASE64 JETSON_HOST JETSON_USER`

## References

- [CloudJetson API Docs](https://cloudjetson.com/docs/api)
- [JetPack 6.x Release Notes](https://developer.nvidia.com/embedded/jetpack-sdk-60)
- [TensorRT on Jetson](https://docs.nvidia.com/deeplearning/tensorrt/latest/)
- [tegrastats Documentation](https://docs.nvidia.com/jetson/archives/l4t-archived/l4t-3261/index.html#page/Tegra%20Linux%20Driver%20Package%20Development%20Guide%2Ftegrastats.html)
- [nvpmodel Modes](https://docs.nvidia.com/jetson/archives/l4t-archived/l4t-3261/index.html#page/Tegra%20Linux%20Driver%20Package%20Development%20Guide%2Fpower_management_nvpmodel.html)