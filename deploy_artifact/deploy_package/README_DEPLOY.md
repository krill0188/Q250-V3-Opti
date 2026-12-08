# Q250-V3-Opti ARM64 sm_87 Native Deployment Package (Track B)

> **Target:** Jetson AGX Orin / Orin NX (sm_87, ARM64 aarch64, JetPack 6.x)
> **Track:** B — Jetson Orin Target Characteristic DoD (DLA, power/thermal, ARM64 native)

## Package contents

| Artifact | Purpose |
|---|---|
| `build_cuda.sh` | Builds `libtrajectory_kernels.so` natively for sm_87 on Jetson Orin |
| `CMakeLists.txt` | CMake config (CUDA arch 87, Release) |
| `src/cuda/trajectory_kernels.cu` | CUDA trajectory kernels (5 kernels) |
| `src/cuda/trajectory_kernels.cuh` | Kernel header declarations |
| `src/cuda/test_trajectory_kernels.cu` | CUDA kernel unit tests |
| `src/cuda/trajectory_bindings.py` | Python ctypes bindings + CPU fallback |
| `src/deployment/export_tensorrt.py` | ONNX -> TensorRT INT8 engine export (percentile/entropy/minmax calib) |
| `checkpoints/binary/best_model.pth` | Binary audio classifier checkpoint |
| `checkpoints/multiclass/best_model.pth` | Multiclass attack classifier checkpoint |
| `validate_target_characteristic_dod.sh` | Track B DoD validation (Checks 1-12) |
| `user_data_jetson_orin.sh` | Cloud-init user data for Jetson Orin provisioning |
| `MANIFEST.txt` | Per-artifact SHA256 checksums (this file's siblings) |

## Prerequisites (run ON the Jetson Orin target)

```bash
# 1. Confirm ARM64 + sm_87
uname -m            # expect: aarch64
cat /proc/device-tree/model  # expect: *Orin*
nvidia-smi --query-gpu=compute_cap --format=csv  # expect: 8.7

# 2. CUDA toolkit (JetPack 6.x includes it)
nvcc --version      # expect: release 12.x

# 3. Python deps
pip install numpy pycuda tensorrt onnx onnxruntime torch
```

## Build on Jetson Orin (native sm_87)

```bash
cd /path/to/Q250-V3-Opti
chmod +x build_cuda.sh
./build_cuda.sh Release
```

This produces `build/libtrajectory_kernels.so` (ARM64, sm_87) and copies
`src/cuda/trajectory_bindings.py` into `build/`.

Verify CUDA backend is active:
```bash
cd build
python3 -c "from trajectory_bindings import get_trajectory_backend; print(get_trajectory_backend()[1])"
# expect: cuda
```

## TensorRT INT8 engine export (optional, for DLA/INT8 path)

```bash
python3 src/deployment/export_tensorrt.py \
    --int8 --calib_method percentile --calib_percentile 99.9 \
    --calib_batches 32 --calib_batch_size 32 --benchmark \
    --model_name audio_classifier_percentile
```

Outputs `tensorrt_models/*.engine` (deserializable on DLA when `builder.num_DLA_cores > 0`).

## Run Track B validation

```bash
chmod +x scripts/cloud/jetson-orin/validate_target_characteristic_dod.sh
./scripts/cloud/jetson-orin/validate_target_characteristic_dod.sh
```

Covers: hardware detection (ARM64/sm_87), CUDA toolkit, kernel build, CUDA backend,
kernel tests, TensorRT INT8 (entropy + percentile), DLA cores/execution, power/thermal,
ARM64 benchmarks, full test suite, and deploy-package creation.

## ⚠️ Build-host limitations (this package)

This package was assembled on a **macOS host without a CUDA toolkit and without
access to a cloud Jetson Orin (SSH unavailable)**. Therefore:

- `libtrajectory_kernels.so` is **NOT** pre-built — it must be compiled natively on
  the Jetson Orin via `build_cuda.sh` (CUDA arch sm_87). Cross-compiling sm_87 from
  macOS is not supported.
- TensorRT `.engine` / `.calib` artifacts are **NOT** included — they require
  TensorRT + a calibrated dataset on the Orin target. See `export_tensorrt.py`.
- All checksums in `MANIFEST.txt` cover the source/script artifacts above only.

## Integrity verification

```bash
cd deploy_package
sha256sum -c MANIFEST.txt   # verify every artifact
tar -tzf ../q250-v3-opti-deploy-jetson-orin-arm64-sm87.tar.gz  # list package contents
sha256sum -c q250-v3-opti-deploy-jetson-orin-arm64-sm87.tar.gz.sha256  # verify package
```

## Version

Package: q250-v3-opti-deploy-jetson-orin-arm64-sm87
Target arch: aarch64 / sm_87
Track: B
