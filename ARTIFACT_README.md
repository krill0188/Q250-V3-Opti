# Q250-V3-Opti Track B ARM64 Deployment Artifact

**Version:** 1.0.0  
**Date:** 2026-12-08  
**Git Commit:** 78e115b72fb1d82ae2ec082380fa4f2241782a1e  
**Target:** Jetson AGX Orin / Orin NX (ARM64 aarch64, CUDA sm_87, JetPack 6.x)

---

## Artifact Files

| File | Size | SHA256 |
|------|------|--------|
| `q250-v3-opti-track-b-arm64-sm87-20261208.tar.gz` | 25 MB | `c02121af9746a1299143c18a8794ac08841f126e7c2d64db8d91eefd2f2047fa` |

---

## Quick Start on Jetson Orin

```bash
# 1. Download and verify
wget <artifact-url>/q250-v3-opti-track-b-arm64-sm87-20261208.tar.gz
wget <artifact-url>/q250-v3-opti-track-b-arm64-sm87-20261208.tar.gz.sha256
sha256sum -c q250-v3-opti-track-b-arm64-sm87-20261208.tar.gz.sha256

# 2. Extract
tar -xzf q250-v3-opti-track-b-arm64-sm87-20261208.tar.gz
cd q250-v3-opti-track-b-arm64-sm87-20261208

# 3. Verify all files
sha256sum -c MANIFEST.txt

# 4. Set up environment
sudo nvpmodel -m 0          # MAXN power mode
sudo jetson_clocks           # Lock clocks at max

# 5. Build CUDA kernels (native ARM64 sm_87)
cd cuda_kernels
chmod +x build_cuda.sh
CMAKE_CUDA_ARCHITECTURES=87 ./build_cuda.sh Release

# 6. Verify CUDA backend
cd ../cuda_kernels/build
python3 -c "from trajectory_bindings import get_trajectory_backend; print(get_trajectory_backend()[1])"
# Should output: cuda

# 7. Run Track B validation
cd ../../scripts
chmod +x validate_target_characteristic_dod.sh
./validate_target_characteristic_dod.sh
```

---

## Contents Overview

### CUDA Kernels (`cuda_kernels/`)
- `trajectory_kernels.cu/.cuh` - 5 trajectory planning kernels (geometric_dive, spiral_dive, sine_dive, jink, loiter)
- `trajectory_bindings.py` - Python ctypes bindings with automatic CPU fallback
- `test_trajectory_kernels.cu` - 12 unit tests
- `CMakeLists.txt` + `toolchain_jetson_orin.cmake` - Build configuration
- `build_cuda.sh` - Build script (supports `--cross` for x86_64→ARM64 cross-compile)

### Models (`models/checkpoints/`)
- `best_model_binary.pth` - Binary classification (9.9 MB)
- `best_model_multiclass.pth` - 3-class classification (9.9 MB)

### Calibration Data (`calibration_data/`)
- `calibration_data.npy` - 1024 samples for INT8 calibration (25.7 MB)
- `calibration_metadata.json` - Generation metadata

### TensorRT Export (`tensorrt/`)
- `export_tensorrt.py` - Full ONNX → TensorRT pipeline with INT8 calibration
  - Entropy calibration (IInt8EntropyCalibrator2)
  - Percentile calibration (IInt8MinMaxCalibrator, 99.9th percentile)
  - Cache versioning for automatic invalidation

### Scripts (`scripts/`)
- `validate_target_characteristic_dod.sh` - 12-check validation (ARM64, CUDA, TensorRT, DLA, power/thermal)
- `user_data_jetson_orin.sh` - Cloud-init script for automated provisioning
- `jetson_verify.sh`, `jetson_pipeline.sh`, `jetson_phase2_validate.sh` - Validation utilities
- `deploy_profiling.sh` - Power/thermal profiling deployment

### Configurations (`config/`)
- `hardware_profiles.yaml` - Hardware abstraction layer
- Jetson: FastDDS, uXRCE-DDS, network, MAVLink Router
- PX4: `q250-v3-opti_v1.15_baseline.params`
- ROS-GZ Bridge, Silvus checklist

### Launch (`launch/`)
- `bringup.launch.py` - Main system bringup
- `q250_v3_opti_sitl.launch.py` - SITL simulation
- `requirements.txt`, `requirements-finetune.txt`, `pyproject.toml`

### Documentation (`docs/`)
- `DEPLOYMENT_ARM64_SM87.md` - This deployment guide
- `DEPLOYMENT_GUIDE.md` - General deployment guide
- `TRACK_B_MINIMUM_ACCEPTANCE_EVIDENCE.md` - Acceptance criteria
- `TRACK_B_CLOUDJETSON_GUIDE.md` - Cloud Jetson provisioning
- `CUDA_BUILD_GUIDE.md` - CUDA kernel build details
- `JETSON_ORIN_VALIDATION_PIPELINE_EXECUTION_REPORT.md` - Validation report

### Container (`Dockerfile.arm64`)
- Base: `nvidia/jetpack:6.0-devel` (ARM64)
- Includes ROS 2 Humble, PyTorch, TensorRT, ONNX Runtime
- Builds CUDA kernels during image build
- Health check for CUDA availability

---

## Hardware Requirements

### Minimum
- Jetson AGX Orin 32GB or Orin NX 16GB
- ARM64 (aarch64), sm_87 (8.7)
- 16 GB RAM, 32 GB storage
- JetPack 6.0+ (L4T 36.3+)

### Recommended
- Jetson AGX Orin 64GB
- 64 GB RAM, 64 GB+ NVMe
- MAXN power mode (`nvpmodel -m 0`)
- Active cooling

---

## Software Requirements

### Runtime (JetPack 6.x includes most)
- Ubuntu 22.04 ARM64
- CUDA 12.2+, TensorRT 10.x, cuDNN 8.9+
- ROS 2 Humble (ros-base, mavros, mavros-extras)
- Python 3.10+: numpy, pandas, scipy, scikit-learn, torch, onnx, onnxruntime-gpu, tensorrt, pycuda, librosa, sounddevice, opencv, pydantic, mavsdk, pymavlink

### Build (for native compilation)
- build-essential, cmake≥3.18, ninja-build, pkg-config
- python3-dev, cuda-toolkit-12.x

---

## Generating TensorRT Engines (On Target)

```bash
cd tensorrt
python3 export_tensorrt.py \
    --model_path ../models/checkpoints/best_model_multiclass.pth \
    --task multiclass \
    --int8 --calib_method percentile --calib_percentile 99.9 \
    --calib_data ../calibration_data/calibration_data.npy \
    --output_dir ../tensorrt_models \
    --model_name audio_classifier_percentile \
    --benchmark
```

Outputs:
- `tensorrt_models/audio_classifier_percentile.engine` - TensorRT INT8 engine
- `tensorrt_models/audio_classifier_percentile.calib` - Calibration cache
- `tensorrt_models/audio_classifier_percentile.calib.version` - Cache version sidecar

---

## Verification Checklist

- [ ] SHA256 checksums match
- [ ] Hardware: ARM64, Jetson Orin, sm_87 confirmed
- [ ] CUDA toolkit available (nvcc)
- [ ] CUDA kernels build successfully (libtrajectory_kernels.so)
- [ ] CUDA backend active (not Python fallback)
- [ ] All 12 CUDA kernel tests pass
- [ ] TensorRT INT8 entropy calibration works
- [ ] TensorRT INT8 percentile (99.9th) calibration works
- [ ] DLA cores detected (AGX Orin: 2, Orin NX: 1)
- [ ] Power/thermal monitoring functional (tegrastats, nvpmodel)
- [ ] ARM64 native benchmarks complete
- [ ] Full Python test suite passes

---

## Rollback Procedure

If deployment fails:
1. Extract previous artifact version
2. Restore configurations from backup
3. Re-run validation script
4. Check logs in `/var/log/q250-v3-opti/`

---

## Support

- **Repository:** https://github.com/your-org/Q250-V3-Opti
- **Track:** B (ARM64 sm_87 Jetson Orin Target Characteristic DoD)
- **Documentation:** See `docs/` directory

---

*Generated by Q250-V3-Opti Track B Deployment Pipeline*