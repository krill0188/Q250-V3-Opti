# Q250-V3-Opti: 6 Critical Gate Acceptance Criteria for Jetson Orin Validation (Track B)

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)  
**Tenant:** agora-q250-v3-opti  
**Motion:** t_8572739d (Action item 2/3)  
**Owner:** Architect (김명진)  
**Status:** **AUTHORITATIVE REFERENCE** — For Track B Target Characteristic DoD validation on physical Jetson Orin (sm_87)  
**Date:** 2026-12-07  

---

## 1. Context: Two-Track Strategy

From Agora consensus (Motion t_8572739d), the Phase 2 DoD validation follows a **Two-Track strategy**:

| Track | Environment | Scope | Gates |
|-------|-------------|-------|-------|
| **Track A** | AWS g5.xlarge (A10G, sm_86) | Functional DoD (~80%) | 8 Quality Gates (fully automated CI) |
| **Track B** | CloudJetson/RunPod Jetson Orin (sm_87) | Target Characteristic DoD (~20%) | **6 Critical Gates (this document)** |

**Key Principle:** Track A validates **algorithmic correctness** on proxy hardware. Track B validates **target-specific behavior** that cannot be proxied: DLA execution, native ARM64 TensorRT engines, native INT8 calibration caches, edge thermal/power profiling, and ARM64 deployment artifacts.

> **Reference:** `docs/SM86_vs_SM87_PROXY_DECISION_FRAMEWORK.md` — Four irreconcilable architectural gaps (DLA, ARM64, TRT engine portability, tegrastats) that make ANY datacenter GPU invalid as a Track B proxy.

---

## 2. The 6 Critical Gates — Overview

| Gate | Name | Hardware Dependency | Evidence Category | Validation Script |
|------|------|---------------------|-------------------|-------------------|
| **B1** | DLA Execution + Fallback Logs | DLA cores (Orin AGX: 2, NX: 1) | DLA core count + Benchmark CSV | `jetson_phase2_validate.sh` Gate 1 |
| **B2** | Native INT8 Cache Regeneration | ARM64 TRT + JetPack 6.x | `.calib` cache + rtol verification | `jetson_phase2_validate.sh` Gate 2 |
| **B3** | ARM64 sm_87 Engine + Benchmarks | Native aarch64 + sm_87 | ARM64 engine manifest + benchmarks | `jetson_phase2_validate.sh` Gate 3 |
| **B4** | MAXN Thermal 60s + 0 Throttle | tegrastats + nvpmodel | tegrastats logs (60s) + CSV | `jetson_phase2_validate.sh` Gate 4 |
| **B5** | ARM64 Artifacts + SHA256 + Execution | All artifacts ARM64 native | Deploy package + MANIFEST + SHA256 | `jetson_phase2_validate.sh` Gate 5 |
| **B6** | Sequential 5-Gate PASS + Full Suite | All above | Phase 2 validation package | `jetson_phase2_validate.sh` Gate 6 |

---

## 3. Gate B1: DLA Execution + Fallback Logs

### 3.1 Purpose
Validate that Jetson Orin's **Deep Learning Accelerator (DLA)** hardware is detected, an execution context can be created, and forced DLA inference executes with measurable latency benchmarks.

### 3.2 Hardware Requirement
- **Jetson AGX Orin:** 2 DLA cores (`builder.num_DLA_cores == 2`)
- **Jetson Orin NX:** 1 DLA core (`builder.num_DLA_cores == 1`)
- **No cloud GPU has DLA** — this gate is a **hard blocker** for any proxy

### 3.3 Measurement Tools
```bash
# Primary: TensorRT Python API
python3 -c "
import tensorrt as trt
logger = trt.Logger(trt.Logger.WARNING)
builder = trt.Builder(logger)
print(f'DLA cores: {builder.num_DLA_cores}')
print(f'FP16 support: {builder.platform_has_fast_fp16}')
print(f'INT8 support: {builder.platform_has_fast_int8}')
"

# Execution test: deserialize engine + create DLA context
python3 -c "
import tensorrt as trt
import pycuda.driver as cuda
logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)
with open('tensorrt_models/audio_classifier_percentile.engine', 'rb') as f:
    engine = runtime.deserialize_cuda_engine(f.read())
context = engine.create_execution_context()
print('DLA execution context created:', context is not None)
"

# Kernel messages (fallback detection)
dmesg -T | grep -i dla | head -10
```

### 3.4 Required Evidence Artifacts

| File | Path | Schema |
|------|------|--------|
| `dla_core_count.txt` | `${PROFILING_DIR}/dla_core_count.txt` | Single integer (≥1) |
| `dla_benchmark.csv` | `${PROFILING_DIR}/dla_benchmark.csv` | CSV with latency/FPS metrics |

**`dla_benchmark.csv` Schema:**
```csv
engine_name,layer_count,dla_cores_available,execution_context_created,inference_ms_avg,inference_ms_std,inference_ms_min,inference_ms_max,fps
audio_classifier_percentile.engine,42,2,true,4.23,0.15,3.98,4.87,236.4
```

### 3.5 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| DLA cores detected | `≥ 1` (AGX: 2, NX: 1) | `builder.num_DLA_cores` output |
| DLA execution context created | `true` | `engine.create_execution_context()` succeeds |
| Inference latency (INT8) | `< 10 ms avg` (reference model) | Benchmark loop (warmup + 1000 runs) |
| Zero DLA kernel errors | No errors in `dmesg` | `dmesg -T | grep -i dla` |

### 3.6 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 1 block (lines 34-94)
- **CI Integration:** Evidence uploaded as GitHub Actions artifacts

---

## 4. Gate B2: Native INT8 Cache Regeneration + rtol < 1e-2 + Hash Match

### 4.1 Purpose
Validate that **native ARM64 INT8 calibration caches (`.calib`)** are generated on Jetson Orin, can be regenerated bitwise-identically, and produce TensorRT engines numerically equivalent to ONNX Runtime reference (rtol < 1e-2).

### 4.2 Hardware Requirement
- **Native ARM64 TensorRT** (JetPack 6.x, TRT 8.6.x)
- **Calibration dataset** present on target
- **Cache/engine are architecture-bound** — x86_64 caches cannot be used on ARM64

### 4.3 Measurement Tools
```bash
# Entropy calibration (IInt8EntropyCalibrator2)
python3 src/deployment/export_tensorrt.py \
    --int8 --calib_method entropy \
    --calib_batches 32 --calib_batch_size 32 --benchmark \
    --model_name audio_classifier_entropy

# Percentile calibration (IInt8MinMaxCalibrator @ 99.9th)
python3 src/deployment/export_tensorrt.py \
    --int8 --calib_method percentile --calib_percentile 99.9 \
    --calib_batches 32 --calib_batch_size 32 --benchmark \
    --model_name audio_classifier_percentile

# Cache regeneration test (second run = cache hit)
python3 src/deployment/export_tensorrt.py \
    --int8 --calib_method percentile --calib_percentile 99.9 \
    --model_name audio_classifier_percentile_regenerated

# rtol comparison: regenerated vs original engine outputs
python3 -c "
import numpy as np, tensorrt as trt, pycuda.driver as cuda, pycuda.autoinit
logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)
with open('tensorrt_models/audio_classifier_percentile.engine', 'rb') as f:
    e1 = runtime.deserialize_cuda_engine(f.read())
with open('tensorrt_models/audio_classifier_percentile_regenerated.engine', 'rb') as f:
    e2 = runtime.deserialize_cuda_engine(f.read())
ctx1, ctx2 = e1.create_execution_context(), e2.create_execution_context()
# ... run inference on both, compute rtol
rtol = np.max(np.abs(out1 - out2) / (np.abs(out1) + 1e-8))
print(f'rtol: {rtol:.6f}  {\"PASS\" if rtol < 1e-2 else \"FAIL\"}')"
```

### 4.4 Required Evidence Artifacts

| File | Path | Description |
|------|------|-------------|
| `calibration_cache_manifest.json` | `${TENSORRT_DIR}/calibration_cache_manifest.json` | All `.calib` files with SHA256, method, samples |
| `calibration_entropy_vs_percentile.json` | `${TENSORRT_DIR}/calibration_entropy_vs_percentile.json` | Entropy vs percentile comparison |
| `calibration_rtol_verification.json` | `${TENSORRT_DIR}/calibration_rtol_verification.json` | rtol < 1e-2 verification result |

**`calibration_cache_manifest.json` Schema:**
```json
{
  "generated_at": "2026-12-07T10:30:00Z",
  "jetson_model": "Jetson AGX Orin 64GB",
  "jetpack_version": "6.0",
  "tensorrt_version": "8.6.x",
  "calibration_method": "percentile",
  "calibration_percentile": 99.9,
  "calib_batches": 32,
  "calib_batch_size": 32,
  "cache_files": [
    {
      "path": "tensorrt_models/calibration.cache",
      "size_bytes": 1048576,
      "sha256": "a1b2c3d4e5f6...",
      "method": "percentile",
      "percentile": 99.9,
      "num_samples": 1024
    },
    {
      "path": "tensorrt_models/calibration_entropy.cache",
      "size_bytes": 1048576,
      "sha256": "f6e5d4c3b2a1...",
      "method": "entropy",
      "num_samples": 1024
    }
  ],
  "regeneration_test": {
    "original_engine": "audio_classifier_percentile.engine",
    "regenerated_engine": "audio_classifier_percentile_regenerated.engine",
    "original_sha256": "abc123...",
    "regenerated_sha256": "abc123...",
    "hash_match": true,
    "rtol": 1.2e-5,
    "rtol_pass": true
  }
}
```

### 4.5 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| `.calib` cache files exist | `≥ 1` (percentile required) | `ls tensorrt_models/*.calib` |
| Cache regeneration → bitwise-identical engine | `hash_match: true` OR `rtol < 1e-2` | SHA256 compare + inference rtol |
| Calibration samples used | `≥ 1000` (CALIBRATION_SAMPLES_MIN) | Manifest `num_samples` field |
| Both entropy + percentile caches | Both present in manifest | `calibration_cache_manifest.json` |

### 4.6 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 2 block (lines 99-205)
- **CI Integration:** `scripts/validate_evidence.py --calibration ...`

---

## 5. Gate B3: ARM64 sm_87 Engine + FP16/INT8 Benchmarks

### 5.1 Purpose
Validate **native ARM64 (aarch64) execution** with CUDA kernels compiled for **sm_87**, TensorRT engines built for **sm_87**, and measurable performance benchmarks for all trajectory kernels and TensorRT precisions.

### 5.2 Hardware Requirement
- **Native ARM64 host** (`uname -m == aarch64`)
- **CUDA compute capability 8.7** (`nvidia-smi compute_cap == 8.7`)
- **Cross-compilation NOT supported** for CUDA kernels — must build natively

### 5.3 Measurement Tools
```bash
# Architecture verification
uname -m                                    # must output: aarch64
nvidia-smi --query-gpu=compute_cap --format=csv,noheader  # must output: 8.7
file build/libtrajectory_kernels.so        # must contain: ARM aarch64

# CUDA kernel build for sm_87
CMAKE_CUDA_ARCHITECTURES=87 ./build_cuda.sh Release

# CUDA backend verification
python3 -c "
from trajectory_bindings import get_trajectory_backend
backend, name = get_trajectory_backend()
print(f'Backend: {name}')
assert name == 'cuda', f'Expected cuda, got {name}'
"

# CUDA kernel benchmarks (4 kernels, 1000 iterations each)
cd build && python3 -c "
import time, sys; sys.path.insert(0, '.')
from trajectory_bindings import get_trajectory_backend
backend, _ = get_trajectory_backend()
benchmarks = [
    ('Geometric Dive', lambda: backend.geometric_dive((0,0,100), 50, 45, 25, 30, 60, 50)),
    ('Spiral Dive', lambda: backend.spiral_dive((0,0,100), 50, 25, 10, 50)),
    ('Sine Dive', lambda: backend.sine_dive((0,0,100), 50, 25, 5, 50)),
    ('Jink', lambda: backend.jink((0,0,100), 20, 25, 30, 45, 50)),
]
for bname, func in benchmarks:
    for _ in range(10): func()  # warmup
    start = time.perf_counter()
    for _ in range(1000): func()
    elapsed = (time.perf_counter() - start) / 1000 * 1000
    print(f'{bname}: {elapsed:.3f} ms avg')"

# TensorRT FP16/INT8 benchmarks
python3 src/deployment/export_tensorrt.py --fp16 --benchmark --model_name audio_classifier_fp16_bench
python3 src/deployment/export_tensorrt.py --int8 --calib_method percentile --calib_percentile 99.9 --benchmark --model_name audio_classifier_int8_bench
```

### 5.4 Required Evidence Artifacts

| File | Path | Description |
|------|------|-------------|
| `engine_manifest.json` | `${DEPLOY_DIR}/engine_manifest.json` | All TRT engines + CUDA library metadata |
| `build_verification.log` | `${BUILD_DIR}/build_verification.log` | CUDA kernel build logs for sm_87 |
| `architecture_verification.txt` | `${BUILD_DIR}/architecture_verification.txt` | Confirms aarch64 + sm_87 |

**`engine_manifest.json` Schema:**
```json
{
  "generated_at": "2026-12-07T10:45:00Z",
  "host_architecture": "aarch64",
  "cuda_compute_capability": "8.7",
  "jetpack_version": "6.0",
  "tensorrt_version": "8.6.x",
  "cuda_version": "12.2",
  "engines": [
    {
      "name": "audio_classifier.engine",
      "path": "tensorrt_models/audio_classifier.engine",
      "calibration_method": "entropy",
      "precision": "INT8",
      "size_bytes": 2097152,
      "sha256": "a1b2c3d4e5f6...",
      "layers": 42,
      "input_shape": [1, 1, 157, 40],
      "output_shape": [1, 4],
      "dla_compatible": true,
      "benchmark_fps": 245.3,
      "benchmark_ms_avg": 4.08,
      "benchmark_ms_std": 0.12
    },
    {
      "name": "audio_classifier_percentile.engine",
      "calibration_method": "percentile",
      "calibration_percentile": 99.9,
      "precision": "INT8",
      "benchmark_fps": 236.4,
      "benchmark_ms_avg": 4.23,
      "benchmark_ms_std": 0.15
    },
    {
      "name": "audio_classifier_fp16.engine",
      "calibration_method": "none",
      "precision": "FP16",
      "benchmark_fps": 412.7,
      "benchmark_ms_avg": 2.42,
      "benchmark_ms_std": 0.08
    }
  ],
  "cuda_library": {
    "name": "libtrajectory_kernels.so",
    "path": "build/libtrajectory_kernels.so",
    "size_bytes": 524288,
    "sha256": "deadbeef...",
    "architecture": "aarch64",
    "cuda_arch": "sm_87",
    "symbols_exported": [
      "launch_geometric_dive", "launch_spiral_dive",
      "launch_sine_dive", "launch_jink",
      "launch_lut_interpolate", "get_trajectory_backend"
    ]
  }
}
```

### 5.5 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| Host architecture | `aarch64` | `uname -m` |
| CUDA compute capability | `sm_87` (8.7) | `nvidia-smi compute_cap` |
| CUDA library architecture | `aarch64` (not x86_64) | `file libtrajectory_kernels.so` |
| TensorRT engines built | `≥ 2` (INT8 entropy + percentile required) | Engine manifest count |
| Engine precision matches intent | INT8 uses INT8 calib; FP16 uses FP16 | Manifest `precision` field |
| CUDA backend active | `get_trajectory_backend() == "cuda"` | Python backend check |
| Benchmark execution | All 4 trajectory kernels benchmark | CUDA kernel benchmark output |

### 5.6 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 3 block (lines 212-316)
- **CI Integration:** `scripts/validate_evidence.py --engine ...`

---

## 6. Gate B4: MAXN tegrastats 60s + 0 Throttling + ≤85°C + CSV

### 6.1 Purpose
Validate **edge thermal/power behavior** under MAXN power mode with sustained load: zero thermal throttling events, all thermal zones ≤85°C, and complete CSV telemetry export.

### 6.2 Hardware Requirement
- **Physical Jetson Orin** with `tegrastats` and `nvpmodel`
- **Root/sudo access** for thermal monitoring
- **No datacenter GPU equivalent** — DC cooling masks throttling, no `nvpmodel`, no per-rail power

### 6.3 Measurement Tools
```bash
# Set MAXN power mode (mode 0)
sudo nvpmodel -m 0
nvpmodel -q  # verify: "MAXN (mode 0)"

# Thermal zone enumeration
for zone in /sys/class/thermal/thermal_zone*; do
    name=$(cat "$zone/type")
    temp=$(cat "$zone/temp")
    echo "$name: $((temp/1000))°C"
done

# tegrastats 60-second monitoring at 1Hz
mkdir -p profiling
sudo tegrastats --interval 1000 --logfile profiling/tegrastats_gate4_60s.log --strlen 0 &
TEGRA_PID=$!
sleep 60
sudo pkill -f "tegrastats.*tegrastats_gate4_60s.log"

# Parse for throttling and max temperature
THROTTLE_COUNT=$(grep -c "THROTTLE" profiling/tegrastats_gate4_60s.log || echo 0)
MAX_TEMP=$(grep -oE '[0-9]+C' profiling/tegrastats_gate4_60s.log | sed 's/C//' | sort -n | tail -1)

# Convert to structured CSV
echo "timestamp,ram_mb,ram_total_mb,swap_mb,swap_total_mb,cpu0_pct,cpu1_pct,cpu2_pct,cpu3_pct,cpu4_pct,cpu5_pct,cpu6_pct,cpu7_pct,gpu_pct,gpu_freq_mhz,emc_pct,emc_freq_mhz,apex_pct,ape_pct,temp_gpu_c,temp_cpu_c,temp_pmic_c,temp_ao_c,temp_thermal_c,throttle_flag" > profiling/tegrastats_gate4_60s.csv
# Proper parser implementation required for production
```

### 6.4 Required Evidence Artifacts

| File | Path | Description |
|------|------|-------------|
| `tegrastats_gate4_60s.log` | `${PROFILING_DIR}/tegrastats_gate4_60s.log` | Raw tegrastats output (60+ lines @ 1Hz) |
| `tegrastats_gate4_60s.csv` | `${PROFILING_DIR}/tegrastats_gate4_60s.csv` | Parsed CSV with thermal/power metrics |
| `power_mode_verification.txt` | `${PROFILING_DIR}/power_mode_verification.txt` | Confirms MAXN mode active |

**`tegrastats_gate4_60s.csv` Schema:**
```csv
timestamp,ram_mb,ram_total_mb,swap_mb,swap_total_mb,cpu0_pct,cpu1_pct,cpu2_pct,cpu3_pct,cpu4_pct,cpu5_pct,cpu6_pct,cpu7_pct,gpu_pct,gpu_freq_mhz,emc_pct,emc_freq_mhz,apex_pct,ape_pct,temp_gpu_c,temp_cpu_c,temp_pmic_c,temp_ao_c,temp_thermal_c,throttle_flag
2026-12-07T10:30:01Z,1234,32768,0,16384,25,12,8,5,3,2,1,0,45,318,12,1065,3,0,42,40,38,35,37,0
2026-12-07T10:30:02Z,1240,32768,0,16384,26,13,8,5,3,2,1,0,46,318,12,1065,3,0,42,40,38,35,37,0
... (58 more rows)
```

### 6.5 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| Power mode | MAXN (mode 0) confirmed | `nvpmodel -q` output |
| tegrastats duration | `≥ 60 seconds` (60+ samples @ 1Hz) | Log line count |
| Throttling events | `0` (zero THROTTLE flags) | `grep -c THROTTLE` |
| Maximum temperature | `≤ 85°C` (all thermal zones) | Parsed max temp from log |
| CSV export complete | All 60+ rows, no missing fields | CSV row count + schema validation |
| Sustained load during monitoring | Benchmarks running concurrently | Process check during tegrastats |

### 6.6 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 4 block (lines 323-457)
- **CI Integration:** `scripts/validate_evidence.py --thermal ...`

---

## 7. Gate B5: ARM64 .so/.engine + SHA256/MANIFEST + Execution

### 7.1 Purpose
Validate that **all deployment artifacts are native ARM64**, have verified SHA256 integrity manifests, and execute correctly on the target without rebuild or recalibration (instant run).

### 7.2 Hardware Requirement
- All artifacts produced on **native ARM64** (not cross-compiled)
- TensorRT engines built on **target JetPack/TRT/CUDA stack**
- SHA256 verification must pass on target

### 7.3 Measurement Tools
```bash
# Artifact collection
DEPLOY_DIR="${PROJECT_DIR}/deploy_package"
mkdir -p "$DEPLOY_DIR"

# Copy CUDA library
cp build/libtrajectory_kernels.so "$DEPLOY_DIR/"
LIB_SHA256=$(sha256sum "$DEPLOY_DIR/libtrajectory_kernels.so" | awk '{print $1}')
LIB_ARCH=$(file "$DEPLOY_DIR/libtrajectory_kernels.so" | grep -o "aarch64\|ARM")

# Copy Python bindings
cp build/trajectory_bindings.py "$DEPLOY_DIR/"

# Copy all TensorRT engines
for engine in tensorrt_models/*.engine; do
    cp "$engine" "$DEPLOY_DIR/"
done

# Create MANIFEST with SHA256
cat > "$DEPLOY_DIR/MANIFEST_PHASE2.txt" <<MANIFEST
Q250-V3-Opti Phase 2 Validation Artifacts (Jetson Orin ARM64 sm_87)
Generated: $(date -u '+%Y-%m-%d %H:%M:%S UTC')
Host: $(hostname)
Jetson: $(cat /proc/device-tree/model 2>/dev/null | tr -d '\0')
Arch: $(uname -m)
JetPack: $(dpkg -l | grep nvidia-jetpack | awk '{print $3}' | head -1)
CUDA: $(nvcc --version | grep release | awk '{print $5}' | head -1)

=== Artifacts ===
MANIFEST

for f in "$DEPLOY_DIR"/*; do
    [[ -f "$f" ]] && echo "$(basename "$f"): $(du -h "$f" | cut -f1), SHA256: $(sha256sum "$f" | cut -d' ' -f1)" >> "$DEPLOY_DIR/MANIFEST_PHASE2.txt"
done

# Verify manifest integrity
cd "$DEPLOY_DIR" && sha256sum -c MANIFEST_PHASE2.txt

# Create deployment package
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
PACKAGE_NAME="q250-v3-opti-phase2-jetson-orin-${TIMESTAMP}.tar.gz"
cd "$DEPLOY_DIR" && tar -czf "../${PACKAGE_NAME}" .
cd .. && sha256sum "${PACKAGE_NAME}" > "${PACKAGE_NAME}.sha256"

# Instant run verification (no rebuild, no recalibration)
cd "$DEPLOY_DIR"
python3 -c "
import sys; sys.path.insert(0, '.')
from trajectory_bindings import get_trajectory_backend
backend, name = get_trajectory_backend()
print(f'Backend: {name}')
assert name == 'cuda', f'Expected cuda, got {name}'
pts = backend.geometric_dive((0,0,100), 10, 45, 25, 30, 60, 50)
print(f'Test trajectory points: {len(pts)}')
print('INSTANT_RUN_PASS')"
```

### 7.4 Required Evidence Artifacts

| File | Path | Description |
|------|------|-------------|
| `MANIFEST_PHASE2.txt` | `${DEPLOY_DIR}/MANIFEST_PHASE2.txt` | Per-artifact SHA256 manifest |
| `q250-v3-opti-phase2-jetson-orin-*.tar.gz` | Project root | Deployment package |
| `q250-v3-opti-phase2-jetson-orin-*.tar.gz.sha256` | Project root | Package SHA256 |

**`MANIFEST_PHASE2.txt` Format:**
```
Q250-V3-Opti Phase 2 Validation Artifacts (Jetson Orin ARM64 sm_87)
Generated: 2026-12-07 10:30:00 UTC
Host: jetson-orin-01
Jetson: Jetson AGX Orin 64GB
Arch: aarch64
JetPack: 6.0
CUDA: 12.2

=== Artifacts ===
libtrajectory_kernels.so: 512K, SHA256: deadbeef...
trajectory_bindings.py: 45K, SHA256: cafe123...
audio_classifier.engine: 2.0M, SHA256: a1b2c3d4...
audio_classifier_percentile.engine: 2.0M, SHA256: f6e5d4c3...
audio_classifier_fp16.engine: 4.0M, SHA256: 1a2b3c4d...
MANIFEST_PHASE2.txt: 2.1K, SHA256: 99887766...
calibration.cache: 1.0M, SHA256: 11223344...
calibration_entropy.cache: 1.0M, SHA256: 55667788...
```

### 7.5 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| Artifacts copied | `≥ 5` (lib + bindings + 3 engines) | Deploy directory listing |
| Manifest created | `MANIFEST_PHASE2.txt` exists | File presence |
| SHA256 manifest verification | `sha256sum -c MANIFEST_PHASE2.txt` all OK | Exit code 0, all lines "OK" |
| Package created | `.tar.gz` + `.sha256` exist | File presence |
| Package SHA256 verified | `sha256sum -c *.tar.gz.sha256` OK | Exit code 0 |
| ARM64 execution verified | `backend == "cuda"` + inference runs | Instant run test output |
| No rebuild/recalibration needed | Instant run completes without build | Execution test passes |

### 7.6 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 5 block (lines 464-565)
- **CI Integration:** `scripts/validate_evidence.py --manifest ...`

---

## 8. Gate B6: Sequential 5-Gate PASS + Full Validation

### 8.1 Purpose
Validate that **all 5 preceding gates pass sequentially**, the full Python test suite executes on Jetson Orin, and a complete Phase 2 validation package is produced with all evidence.

### 8.2 Measurement Tools
```bash
# Full test suite on Jetson Orin
cd "${PROJECT_DIR}"
python3 -m pytest tests/ -v --tb=short 2>&1 | tail -20

# Final validation package creation (includes all evidence)
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
PACKAGE_NAME="q250-v3-opti-phase2-jetson-orin-${TIMESTAMP}.tar.gz"
cd "${DEPLOY_DIR}"
tar -czf "../${PACKAGE_NAME}" .
cd ..
sha256sum "${PACKAGE_NAME}" > "${PACKAGE_NAME}.sha256"

# Aggregate validation results
cat > phase2_validation_results.json <<JSON
{
  "validation_id": "phase2-jetson-orin-$(date +%Y%m%d-%H%M%S)",
  "timestamp_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "host": {
    "hostname": "$(hostname)",
    "model": "$(cat /proc/device-tree/model 2>/dev/null | tr -d '\0')",
    "architecture": "$(uname -m)",
    "jetpack": "$(dpkg -l | grep nvidia-jetpack | awk '{print $3}' | head -1)",
    "cuda": "$(nvcc --version | grep release | awk '{print $5}' | head -1)",
    "tensorrt": "$(python3 -c 'import tensorrt; print(tensorrt.__version__)')",
    "driver": "$(nvidia-smi --query-gpu=driver_version --format=csv,noheader)"
  },
  "gates": [
    {"gate": 1, "name": "DLA Execution + Fallback Logs", "status": "PASS", ...},
    {"gate": 2, "name": "Native INT8 Cache Regeneration", "status": "PASS", ...},
    {"gate": 3, "name": "ARM64 sm_87 Engine + Benchmarks", "status": "PASS", ...},
    {"gate": 4, "name": "MAXN tegrastats 60s Thermal", "status": "PASS", ...},
    {"gate": 5, "name": "ARM64 Artifacts + SHA256 + Execution", "status": "PASS", ...},
    {"gate": 6, "name": "Sequential 5-Gate PASS + Full Validation", "status": "PASS", ...}
  ],
  "summary": {
    "total_gates": 6,
    "passed": 6,
    "failed": 0,
    "warnings": 0,
    "total_duration_seconds": 540,
    "target_characteristic_dod": "100%",
    "stop_condition": "Track B PASS - ready for production deployment"
  }
}
JSON
```

### 8.3 Required Evidence Artifacts

| File | Path | Description |
|------|------|-------------|
| `phase2_validation_results.json` | `${PROJECT_DIR}/phase2_validation_results.json` | Complete Gate 1-6 results |
| `phase2_validation_summary.csv` | `${PROJECT_DIR}/phase2_validation_summary.csv` | Summary table of all gates |
| `q250-v3-opti-phase2-jetson-orin-*.tar.gz` | Project root | Full validation package |
| `q250-v3-opti-phase2-jetson-orin-*.tar.gz.sha256` | Project root | Package SHA256 |

**`phase2_validation_summary.csv` Schema:**
```csv
gate,name,status,duration_seconds,key_metric,value,evidence_file
1,DLA Execution + Fallback Logs,PASS,15,dla_cores,2,profiling/dla_benchmark.csv
2,Native INT8 Cache Regeneration,PASS,120,rtol,1.2e-5,tensorrt_models/calibration_cache_manifest.json
3,ARM64 sm_87 Engine + Benchmarks,PASS,180,int8_percentile_fps,236.4,deploy_package/engine_manifest.json
4,MAXN tegrastats 60s Thermal,PASS,75,max_temp_c,67,profiling/tegrastats_gate4_60s.csv
5,ARM64 Artifacts + SHA256 + Execution,PASS,30,artifacts_copied,5,deploy_package/MANIFEST_PHASE2.txt
6,Sequential 5-Gate PASS + Full Validation,PASS,120,test_suite_pass,195,phase2_validation_results.json
```

### 8.4 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| All 6 gates PASS | `failed == 0` | `phase2_validation_results.json` summary |
| Validation package created | `.tar.gz` + `.sha256` exist | File presence + SHA256 verify |
| Full test suite passes | `≥ 195 passed, 0 failed` | `pytest` output (skips allowed for HW tests) |
| All evidence files present | All 5 evidence categories complete | Checklist verification |
| SHA256 manifests complete | Every artifact has SHA256 | Manifest verification |
| Stop condition met | `"stop_condition": "Track B PASS..."` | JSON summary field |

### 8.5 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 6 block (lines 572-597)
- **CI Integration:** GitHub Actions workflow `.github/workflows/cloudjetson-provision.yml`

---

## 9. Evidence Collection Checklist (Pre/During/Post Validation)

### 9.1 Pre-Validation (Environment)
- [ ] CloudJetson instance provisioned (AGX Orin 64GB)
- [ ] SSH access configured with ed25519 key
- [ ] JetPack 6.x confirmed
- [ ] CUDA 12.2 + TensorRT 8.6.x installed

### 9.2 During Validation (Automated via `ssh_jetson_setup.sh --stage all`)
- [ ] **Stage 1 (deploy):** Source, checkpoints, calibration data deployed
- [ ] **Stage 2 (build):** CUDA kernels built for sm_87, ARM64 verified
- [ ] **Stage 3 (calibrate):** Entropy + Percentile INT8 calibration completed
- [ ] **Stage 4 (dla):** DLA cores detected, execution tested, benchmarks captured
- [ ] **Stage 5 (power_thermal):** MAXN mode set, tegrastats 60s captured, CSV exported
- [ ] **Stage 6 (benchmark):** CUDA + TensorRT benchmarks completed
- [ ] **Stage 7 (package):** Deploy package created with SHA256 manifest

### 9.3 Post-Validation (Evidence Verification)
- [ ] `dla_core_count.txt` exists, value ≥ 1
- [ ] `dla_benchmark.csv` exists, valid schema, latency < 10ms
- [ ] `calibration_cache_manifest.json` exists, both caches present
- [ ] `calibration_entropy_vs_percentile.json` exists, rtol < 1e-2
- [ ] `tegrastats_gate4_60s.log` exists, 60+ lines, 0 throttling
- [ ] `tegrastats_gate4_60s.csv` exists, valid schema, max temp ≤ 85°C
- [ ] `power_mode_verification.txt` exists, confirms MAXN
- [ ] `engine_manifest.json` exists, ≥ 2 INT8 engines, ARM64 library
- [ ] `architecture_verification.txt` exists, confirms aarch64 + sm_87
- [ ] `phase2_validation_results.json` exists, all 6 gates PASS
- [ ] `phase2_validation_summary.csv` exists, matches JSON
- [ ] Deploy package `.tar.gz` + `.sha256` downloaded locally

---

## 10. CI/CD Integration

### 10.1 GitHub Actions Workflow (`.github/workflows/cloudjetson-provision.yml`)
```yaml
# Triggers on: workflow_dispatch with cloudjetson API key
# Runs: provision → ssh_jetson_setup.sh --stage all → collect evidence → upload artifacts
# Artifacts uploaded:
#   - phase2_validation_results.json
#   - phase2_validation_summary.csv
#   - profiling/dla_benchmark.csv
#   - profiling/tegrastats_gate4_60s.csv
#   - tensorrt_models/calibration_cache_manifest.json
#   - deploy_package/engine_manifest.json
#   - deploy_package/MANIFEST_PHASE2.txt
#   - q250-v3-opti-phase2-jetson-orin-*.tar.gz
```

### 10.2 Evidence Validation in CI (Gate 6)
```bash
# Run in CI after artifact upload
python3 scripts/validate_evidence.py \
  --results phase2_validation_results.json \
  --summary phase2_validation_summary.csv \
  --dla profiling/dla_benchmark.csv \
  --thermal profiling/tegrastats_gate4_60s.csv \
  --calibration tensorrt_models/calibration_cache_manifest.json \
  --engine deploy_package/engine_manifest.json \
  --manifest deploy_package/MANIFEST_PHASE2.txt
```

---

## 11. Stop Condition

Track B is **COMPLETE** when **ALL** of the following are satisfied:

1. ✅ **All 6 Critical Gates PASS** on Jetson Orin hardware (physical or CloudJetson)
2. ✅ **All 5 evidence categories** produced with valid schemas (DLA, Calibration, Engine, Thermal, Artifacts)
3. ✅ **Deploy package created and verified** with SHA256 (`.tar.gz` + `.sha256`)
4. ✅ **Evidence uploaded** to GitHub Actions artifacts
5. ✅ `phase2_validation_results.json` shows:
   ```json
   "summary": {
     "total_gates": 6,
     "passed": 6,
     "failed": 0,
     "target_characteristic_dod": "100%",
     "stop_condition": "Track B PASS - ready for production deployment"
   }
   ```

---

## 12. Cross-Track Signal: What Track A De-Risks for Track B

| Track A Gate (sm_86) | De-Risks Track B Gate (sm_87) | How |
|---------------------|------------------------------|-----|
| Gate 6: CUDA Build sm_86 | Gate B3: ARM64 Engine Build | Validates kernel logic, CMake config, symbol integrity |
| Gate 7: TRT FP16 Export | Gate B3: ARM64 FP16 Benchmarks | Validates `export_tensorrt.py` FP16 path, ONNX→TRT conversion |
| Gate 8: TRT INT8 Comparison | Gate B2: Native INT8 Cache | Validates calibration algorithms, comparison logic, rtol thresholds |
| Gates 1-5: CI Pipeline | Gate B6: Full Integration | Validates lint, tests, MAVLink, Docker — arch-independent prerequisites |

> **Critical:** Track A gates **do not substitute** for Track B gates. They only de-risk the algorithmic/logic portion. Target-specific behavior (DLA, ARM64 execution, thermal, native caches) **must** be validated on Jetson Orin.

---

## 13. Related Documents

| Document | Purpose |
|----------|---------|
| `docs/SM86_vs_SM87_PROXY_DECISION_FRAMEWORK.md` | Four-gap proxy analysis (authoritative) |
| `docs/TRACK_B_MINIMUM_ACCEPTANCE_EVIDENCE.md` | Evidence schemas + validation scripts |
| `docs/T-01_TO_T-05_DOD_ACCEPTANCE_CRITERIA.md` | Per-task DoD acceptance criteria |
| `scripts/jetson_phase2_validate.sh` | 6-Gate validation execution script |
| `deploy_package/validate_target_characteristic_dod.sh` | 12-check validation script |
| `scripts/ssh_jetson_setup.sh` | SSH orchestration pipeline (7 stages) |
| `.github/workflows/cloudjetson-provision.yml` | CloudJetson provisioning workflow |
| `docs/adr/ADR-2026-12-06-001.md` | ADR: Two-Track strategy adoption |
| `docs/adr/ADR-2026-12-06-002.md` | ADR: Track B follow-up work items |

---

## 14. Version History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-07 | Architect (김명진) | Initial creation from Agora Motion t_8572739d Action item 2/3 |

---

## 15. Approval

- **Architect (김명진):** ✅ Approved 2026-12-07
- **Agora Consensus:** ✅ Referenced from Motion t_8572739d Action item 2/3

---

**End of Document**

*This document defines the 6 Critical Gate acceptance criteria for Track B (Target Characteristic DoD) validation on Jetson Orin (sm_87). All gates are hardware-dependent and cannot be satisfied on any proxy (cloud GPU, cross-compilation, or simulation). Only physical Jetson Orin hardware (CloudJetson AGX Orin 64GB or equivalent) produces valid evidence for these gates.*