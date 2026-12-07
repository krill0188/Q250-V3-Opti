# Q250-V3-Opti Deployment Guide — ARM64 sm_87 (Jetson Orin) / Cross-Compile Toolchain

**Target:** Jetson AGX Orin / Orin NX (ARM64 aarch64, CUDA sm_8.7, JetPack 6.x)
**Component:** `libtrajectory_kernels.so` — 5 CUDA trajectory kernels + ctypes Python bindings
**Track:** B — Jetson Orin Target Characteristic DoD (ARM64 native / sm_87)

---

## 1. Overview

This guide covers deploying the Q250-V3-Opti trajectory CUDA kernels to a Jetson Orin
target, either by **native build on the Orin** (recommended) or by **cross-compilation
from a Linux x86_64 host** using the CMake toolchain file at
`cmake/toolchain_jetson_orin.cmake`.

The build produces:
- `build/libtrajectory_kernels.so` — ARM64 shared library compiled for sm_87
- `build/trajectory_bindings.py` — Python ctypes bindings (with CPU fallback)
- `build/trajectory_kernels.cuh` — kernel header (reference)

The host application loads `libtrajectory_kernels.so` via `trajectory_bindings.py`.
If the CUDA backend is unavailable, it transparently falls back to a pure-Python
implementation (`TrajectoryPythonFallback`).

---

## 2. Cross-compile toolchain (Linux x86_64 host → ARM64 sm_87)

### 2.1 Toolchain file
`cmake/toolchain_jetson_orin.cmake` configures CMake to target `aarch64-linux-gnu`
with CUDA architecture `87` (sm_87). It sets:
- `CMAKE_SYSTEM_NAME=Linux`, `CMAKE_SYSTEM_PROCESSOR=aarch64`
- Cross compilers: `aarch64-linux-gnu-gcc / g++`
- `CMAKE_CUDA_ARCHITECTURES=87;8.7`
- CUDA flags: `-O3 -use_fast_math -Xptxas -O3 -maxrregcount=64`

### 2.2 Host prerequisites (Linux x86_64)

```bash
# aarch64 cross toolchain
sudo apt-get install -y gcc-aarch64-linux-gnu g++-aarch64-linux-gnu

# CUDA toolkit (for nvcc host-side compilation during cross-build)
# Install the CUDA toolkit matching your JetPack version, then:
export CUDAToolkit_ROOT=/usr/local/cuda
export PATH=$CUDAToolkit_ROOT/bin:$PATH

cmake --version   # >= 3.18
```

### 2.3 Cross-compile command

```bash
cd Q250-V3-Opti
chmod +x build_cuda.sh

# Cross-compile for Jetson Orin (ARM64 sm_87)
./build_cuda.sh Release --cross

# Alternative via environment variable:
Q250_CROSS_COMPILE=1 ./build_cuda.sh Release
```

Outputs `build/libtrajectory_kernels.so` (ARM64, sm_87) and copies the Python
bindings + header into `build/`.

> **Note:** This host has neither an `aarch64` cross-compiler nor a CUDA toolkit,
> so a full cross-build cannot be executed here. Validate the cross-compile on a
> Linux x86_64 CI host (e.g. AWS) or natively on the Jetson Orin.

---

## 3. Native build on Jetson Orin (recommended)

JetPack 6.x ships the CUDA toolkit and nvcc, so the simplest path is a native
build directly on the Orin:

```bash
# On Jetson Orin
uname -m                  # expect: aarch64
cat /proc/device-tree/model   # expect: *Orin*
nvidia-smi --query-gpu=compute_cap --format=csv  # expect: 8.7
nvcc --version            # expect: release 12.x

cd Q250-V3-Opti
chmod +x build_cuda.sh
./build_cuda.sh Release
```

This produces `build/libtrajectory_kernels.so` compiled natively for sm_87.

---

## 4. Deploy artifacts to Jetson Orin

Copy the build outputs to the Orin target:

```bash
# On the Orin target
mkdir -p ~/Q250-V3-Opti/build
scp build/libtrajectory_kernels.so jetson@orin:~/Q250-V3-Opti/build/
scp build/trajectory_bindings.py jetson@orin:~/Q250-V3-Opti/build/
scp src/cuda/trajectory_kernels.cuh jetson@orin:~/Q250-V3-Opti/build/
```

Or use the pre-assembled deploy package:

```bash
tar -xzf q250-v3-opti-deploy-jetson-orin-arm64-sm87.tar.gz
cd deploy_package
sha256sum -c MANIFEST.txt   # verify every artifact
```

### Python dependencies (on the Orin)

```bash
pip install numpy pycuda
# optional, for TensorRT INT8 path:
pip install tensorrt onnx onnxruntime torch
```

---

## 5. Verify deployment

Run on the Jetson Orin target:

```bash
cd ~/Q250-V3-Opti/build

# 1. Confirm the library is ARM64 sm_87
file libtrajectory_kernels.so   # expect: aarch64 / ARM aarch64

# 2. Confirm CUDA backend is active
python3 -c "from trajectory_bindings import get_trajectory_backend; print(get_trajectory_backend()[1])"
# expect: cuda   (falls back to python_fallback if CUDA unavailable)

# 3. Run the 12-kernel unit test suite
cd build
ctest --output-on-failure
# or directly:
./test_trajectory_kernels        # runs all 12 tests (summary)
./test_trajectory_kernels geometric_dive_basic   # single test
```

Expected: all 12 tests pass (`trajectory_kernels.geometric_dive_basic` … `trajectory_kernels.large_num_points_stress`).

---

## 6. TensorRT INT8 engine deployment (optional, DLA/INT8 path)

For the INT8/DLA gate, export a TensorRT engine on the Orin:

```bash
python3 src/deployment/export_tensorrt.py \
    --int8 --calib_method percentile --calib_percentile 99.9 \
    --calib_batches 32 --calib_batch_size 32 --benchmark \
    --model_name audio_classifier_percentile
```

Outputs `tensorrt_models/*.engine` (deserializable on DLA when
`builder.num_DLA_cores > 0`). Engines and calibration caches must be generated
on the Orin target — they are not portable across CUDA versions.

---

## 7. Integrity verification

```bash
cd deploy_package
sha256sum -c MANIFEST.txt
tar -tzf ../q250-v3-opti-deploy-jetson-orin-arm64-sm87.tar.gz
sha256sum -c q250-v3-opti-deploy-jetson-orin-arm64-sm87.tar.gz.sha256
```

The deploy package (`q250-v3-opti-deploy-jetson-orin-arm64-sm87.tar.gz`,
13 MB) is assembled on the CI host and contains the ARM64 sm_87 sources,
build scripts, checkpoints, and the Track B validation script
`validate_target_characteristic_dod.sh` (Checks 1-12).

---

## 8. Known limitations

| Limitation | Mitigation |
|---|---|
| No `aarch64` cross-compiler / CUDA toolkit on macOS host | Cross-build on Linux x86_64 CI or natively on Jetson Orin |
| `libtrajectory_kernels.so` not pre-built (no GPU on build host) | Build natively on Orin via `./build_cuda.sh Release` |
| TensorRT `.engine` / `.calib` not portable across CUDA versions | Regenerate on target with `export_tensorrt.py` |
| CUDA backend unavailable → pure-Python fallback | Backend auto-selects; tests parametrized for both backends |

---

## 9. Related documents

- `deploy_package/README_DEPLOY.md` — Track B native deployment package (Jetson Orin)
- `cmake/toolchain_jetson_orin.cmake` — cross-compile toolchain file
- `build_cuda.sh` — build script (`--cross` for ARM64 cross-compile)
- `STATIC_ANALYSIS_REPORT.md` — clang-tidy / ruff static analysis results
- `docs/T-01_TO-T05_DOD_ACCEPTANCE_CRITERIA.md` — Track B acceptance criteria
- `TARGET_PC_실행가이드.md` — Korean target PC deployment & verification guide
