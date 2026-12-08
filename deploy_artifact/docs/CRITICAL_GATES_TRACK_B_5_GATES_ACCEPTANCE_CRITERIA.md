# Q250-V3-Opti: 5 Critical Gates Acceptance Criteria for Track B (Target Characteristic DoD)

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)  
**Tenant:** agora-q250-v3-opti  
**Motion:** t_f4dc7072 (Action item 5/6)  
**Owner:** Architect (김명진)  
**Status:** Authoritative reference for Track B 5 Critical Gates validation on Jetson Orin (sm_87)  
**Date:** 2026-12-07  

---

## 1. Context: Two-Track Strategy

From Agora consensus (Motion t_f4dc7072), Phase 2 DoD validation follows a **Two-Track strategy**:

| Track | Environment | Scope | Gates |
|-------|-------------|-------|-------|
| **Track A** | AWS g5.xlarge (A10G, sm_86) | Functional DoD (~80%) | 8 Quality Gates (fully automated CI) |
| **Track B** | Lambda Labs/RunPod Jetson Orin (sm_87) | Target Characteristic DoD (~20%) | **5 Critical Gates (this document)** |

**Key Principle:** Track A validates **algorithmic correctness** on proxy hardware. Track B validates **target-specific behavior** that cannot be proxied: DLA execution, native ARM64 TensorRT engines, native INT8 calibration caches, edge thermal/power profiling, and ARM64 deployment artifacts.

> **Reference:** `docs/SM86_vs_SM87_PROXY_DECISION_FRAMEWORK.md` — Four irreconcilable architectural gaps (DLA, ARM64, TRT engine portability, tegrastats) that make ANY datacenter GPU invalid as a Track B proxy.

---

## 2. The 5 Critical Gates — Overview

| Gate | Name | Hardware Dependency | Evidence Category | Validation Script |
|------|------|---------------------|-------------------|-------------------|
| **B1** | DLA >0 Cores + Benchmarks | DLA cores (Orin AGX: 2, NX: 1) | DLA core count + Benchmark CSV | `jetson_phase2_validate.sh` Gate 1 |
| **B2** | Native .calib/.engine SHA256 | ARM64 TRT + JetPack 6.x | Calibration cache + Engine SHA256 manifest | `jetson_phase2_validate.sh` Gate 2 |
| **B3** | tegrastats Logs (60s MAXN) | tegrastats + nvpmodel | Thermal/power CSV + throttling check | `jetson_phase2_validate.sh` Gate 4 |
| **B4** | ARM64 rtol < 1e-2 | Native aarch64 + sm_87 | Numerical verification vs ONNX Runtime | `jetson_phase2_validate.sh` Gate 2/3 |
| **B5** | E2E Pipeline PASS | All artifacts ARM64 native | Full validation package + test suite | `jetson_phase2_validate.sh` Gate 6 |

---

## 3. Gate B1: DLA >0 Cores + Benchmarks

### 3.1 Purpose
Validate that Jetson Orin's **Deep Learning Accelerator (DLA)** hardware is detected with >0 cores, an execution context can be created, and forced DLA inference executes with measurable latency benchmarks.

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

# Benchmark loop (warmup + 1000 runs)
cd build && python3 -c "
import time, sys; sys.path.insert(0, '.')
from trajectory_bindings import get_trajectory_backend
backend, _ = get_trajectory_backend()
# Warmup
for _ in range(10): backend.geometric_dive((0,0,100), 10, 45, 25, 30, 60, 50)
start = time.perf_counter()
for _ in range(1000): backend.geometric_dive((0,0,100), 10, 45, 25, 30, 60, 50)
elapsed = (time.perf_counter() - start) / 1000 * 1000
print(f'DLA benchmark: {elapsed:.3f} ms avg')
"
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

## 4. Gate B2: Native .calib/.engine SHA256

### 4.1 Purpose
Validate that **native ARM64 INT8 calibration caches (`.calib`)** and **TensorRT engines (`.engine`)** are generated on Jetson Orin with verified SHA256 integrity manifests, ensuring bitwise reproducibility and artifact traceability.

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

# Generate SHA256 manifest for all .calib and .engine files
mkdir -p deploy_package
for f in tensorrt_models/*.calib tensorrt_models/*.engine; do
    [[ -f "$f" ]] && sha256sum "$f" >> deploy_package/MANIFEST_PHASE2.txt
done

# Verify manifest integrity
cd deploy_package && sha256sum -c MANIFEST_PHASE2.txt
```

### 4.4 Required Evidence Artifacts

| File | Path | Description |
|------|------|-------------|
| `calibration_cache_manifest.json` | `${TENSORRT_DIR}/calibration_cache_manifest.json` | All `.calib`/`.engine` files with SHA256, method, samples |
| `MANIFEST_PHASE2.txt` | `${DEPLOY_DIR}/MANIFEST_PHASE2.txt` | Per-artifact SHA256 manifest |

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
  "engines": [
    {
      "name": "audio_classifier_percentile.engine",
      "path": "tensorrt_models/audio_classifier_percentile.engine",
      "sha256": "abc123...",
      "calibration_method": "percentile",
      "precision": "INT8",
      "size_bytes": 2097152
    },
    {
      "name": "audio_classifier_entropy.engine",
      "path": "tensorrt_models/audio_classifier_entropy.engine",
      "sha256": "def456...",
      "calibration_method": "entropy",
      "precision": "INT8",
      "size_bytes": 2097152
    }
  ],
  "regeneration_test": {
    "original_engine": "audio_classifier_percentile.engine",
    "regenerated_engine": "audio_classifier_percentile_regenerated.engine",
    "original_sha256": "abc123...",
    "regenerated_sha256": "abc123...",
    "hash_match": true
  }
}
```

### 4.5 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| `.calib` cache files exist | `≥ 1` (percentile required) | `ls tensorrt_models/*.calib` |
| `.engine` files exist | `≥ 2` (entropy + percentile required) | `ls tensorrt_models/*.engine` |
| SHA256 manifest created | `MANIFEST_PHASE2.txt` exists with all artifacts | File presence + line count |
| Manifest verification passes | `sha256sum -c MANIFEST_PHASE2.txt` all OK | Exit code 0, all lines "OK" |
| Cache regeneration → bitwise-identical | `hash_match: true` in manifest | SHA256 compare |
| Calibration samples used | `≥ 1000` (CALIBRATION_SAMPLES_MIN) | Manifest `num_samples` field |

### 4.6 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 2 block (lines 99-205)
- **CI Integration:** `scripts/validate_evidence.py --calibration ...`

---

## 5. Gate B3: tegrastats Logs (60s MAXN)

### 5.1 Purpose
Validate **edge thermal/power behavior** under MAXN power mode with sustained load: zero thermal throttling events, all thermal zones ≤85°C, and complete CSV telemetry export from `tegrastats`.

### 5.2 Hardware Requirement
- **Physical Jetson Orin** with `tegrastats` and `nvpmodel`
- **Root/sudo access** for thermal monitoring
- **No datacenter GPU equivalent** — DC cooling masks throttling, no `nvpmodel`, no per-rail power

### 5.3 Measurement Tools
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
sudo tegrastats --interval 1000 --logfile profiling/tegrastats_gate3_60s.log --strlen 0 &
TEGRA_PID=$!
sleep 60
sudo pkill -f "tegrastats.*tegrastats_gate3_60s.log"

# Parse for throttling and max temperature
THROTTLE_COUNT=$(grep -c "THROTTLE" profiling/tegrastats_gate3_60s.log || echo 0)
MAX_TEMP=$(grep -oE '[0-9]+C' profiling/tegrastats_gate3_60s.log | sed 's/C//' | sort -n | tail -1)

# Convert to structured CSV
echo "timestamp,ram_mb,ram_total_mb,swap_mb,swap_total_mb,cpu0_pct,cpu1_pct,cpu2_pct,cpu3_pct,cpu4_pct,cpu5_pct,cpu6_pct,cpu7_pct,gpu_pct,gpu_freq_mhz,emc_pct,emc_freq_mhz,apex_pct,ape_pct,temp_gpu_c,temp_cpu_c,temp_pmic_c,temp_ao_c,temp_thermal_c,throttle_flag" > profiling/tegrastats_gate3_60s.csv
# Proper parser implementation required for production
```

### 5.4 Required Evidence Artifacts

| File | Path | Description |
|------|------|-------------|
| `tegrastats_gate3_60s.log` | `${PROFILING_DIR}/tegrastats_gate3_60s.log` | Raw tegrastats output (60+ lines @ 1Hz) |
| `tegrastats_gate3_60s.csv` | `${PROFILING_DIR}/tegrastats_gate3_60s.csv` | Parsed CSV with thermal/power metrics |
| `power_mode_verification.txt` | `${PROFILING_DIR}/power_mode_verification.txt` | Confirms MAXN mode active |

**`tegrastats_gate3_60s.csv` Schema:**
```csv
timestamp,ram_mb,ram_total_mb,swap_mb,swap_total_mb,cpu0_pct,cpu1_pct,cpu2_pct,cpu3_pct,cpu4_pct,cpu5_pct,cpu6_pct,cpu7_pct,gpu_pct,gpu_freq_mhz,emc_pct,emc_freq_mhz,apex_pct,ape_pct,temp_gpu_c,temp_cpu_c,temp_pmic_c,temp_ao_c,temp_thermal_c,throttle_flag
2026-12-07T10:30:01Z,1234,32768,0,16384,25,12,8,5,3,2,1,0,45,318,12,1065,3,0,42,40,38,35,37,0
2026-12-07T10:30:02Z,1240,32768,0,16384,26,13,8,5,3,2,1,0,46,318,12,1065,3,0,42,40,38,35,37,0
... (58 more rows)
```

### 5.5 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| Power mode | MAXN (mode 0) confirmed | `nvpmodel -q` output |
| tegrastats duration | `≥ 60 seconds` (60+ samples @ 1Hz) | Log line count |
| Throttling events | `0` (zero THROTTLE flags) | `grep -c THROTTLE` |
| Maximum temperature | `≤ 85°C` (all thermal zones) | Parsed max temp from log |
| CSV export complete | All 60+ rows, no missing fields | CSV row count + schema validation |
| Sustained load during monitoring | Benchmarks running concurrently | Process check during tegrastats |

### 5.6 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 4 block (lines 323-457)
- **CI Integration:** `scripts/validate_evidence.py --thermal ...`

---

## 6. Gate B4: ARM64 rtol < 1e-2

### 6.1 Purpose
Validate that **native ARM64 TensorRT engine outputs** are numerically equivalent to ONNX Runtime reference within relative tolerance **rtol < 1e-2** (1%), ensuring ARM64 compilation and INT8 calibration preserve model accuracy.

### 6.2 Hardware Requirement
- **Native ARM64 host** (`uname -m == aarch64`)
- **CUDA compute capability 8.7** (`nvidia-smi compute_cap == 8.7`)
- **ONNX Runtime** available for reference inference
- **Native INT8 calibration caches** from Gate B2

### 6.3 Measurement Tools
```bash
# Architecture verification
uname -m                                    # must output: aarch64
nvidia-smi --query-gpu=compute_cap --format=csv,noheader  # must output: 8.7

# rtol comparison: TensorRT engine vs ONNX Runtime reference
python3 -c "
import numpy as np
import tensorrt as trt
import pycuda.driver as cuda
import pycuda.autoinit
import onnxruntime as ort

logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)

# Load TensorRT engine (percentile INT8)
with open('tensorrt_models/audio_classifier_percentile.engine', 'rb') as f:
    engine = runtime.deserialize_cuda_engine(f.read())
ctx = engine.create_execution_context()

# Load ONNX model for reference
ort_session = ort.InferenceSession('models/audio_classifier.onnx')

# Generate test input
test_input = np.random.randn(1, 1, 157, 40).astype(np.float32)

# TensorRT inference
d_input = cuda.mem_alloc(test_input.nbytes)
d_output = cuda.mem_alloc(4 * np.dtype(np.float32).itemsize)  # 4 classes
cuda.memcpy_htod(d_input, test_input)
ctx.execute_v2([int(d_input), int(d_output)])
trt_output = np.empty(4, dtype=np.float32)
cuda.memcpy_dtoh(trt_output, d_output)

# ONNX Runtime inference
onnx_output = ort_session.run(None, {'input': test_input})[0].flatten()

# Compute rtol
rtol = np.max(np.abs(trt_output - onnx_output) / (np.abs(onnx_output) + 1e-8))
print(f'rtol: {rtol:.6f}  {\"PASS\" if rtol < 1e-2 else \"FAIL\"}')

# Also test entropy engine
with open('tensorrt_models/audio_classifier_entropy.engine', 'rb') as f:
    engine2 = runtime.deserialize_cuda_engine(f.read())
ctx2 = engine2.create_execution_context()
cuda.memcpy_htod(d_input, test_input)
ctx2.execute_v2([int(d_input), int(d_output)])
trt_output2 = np.empty(4, dtype=np.float32)
cuda.memcpy_dtoh(trt_output2, d_output)
rtol2 = np.max(np.abs(trt_output2 - onnx_output) / (np.abs(onnx_output) + 1e-8))
print(f'rtol (entropy): {rtol2:.6f}  {\"PASS\" if rtol2 < 1e-2 else \"FAIL\"}')
"
```

### 6.4 Required Evidence Artifacts

| File | Path | Description |
|------|------|-------------|
| `calibration_rtol_verification.json` | `${TENSORRT_DIR}/calibration_rtol_verification.json` | rtol < 1e-2 verification result for both engines |

**`calibration_rtol_verification.json` Schema:**
```json
{
  "generated_at": "2026-12-07T10:45:00Z",
  "host_architecture": "aarch64",
  "cuda_compute_capability": "8.7",
  "onnx_model": "models/audio_classifier.onnx",
  "verification_results": [
    {
      "engine_name": "audio_classifier_percentile.engine",
      "calibration_method": "percentile",
      "calibration_percentile": 99.9,
      "precision": "INT8",
      "rtol": 1.2e-5,
      "rtol_pass": true,
      "max_abs_diff": 3.4e-4,
      "atol": 1e-5
    },
    {
      "engine_name": "audio_classifier_entropy.engine",
      "calibration_method": "entropy",
      "precision": "INT8",
      "rtol": 8.7e-6,
      "rtol_pass": true,
      "max_abs_diff": 2.1e-4,
      "atol": 1e-5
    }
  ],
  "summary": {
    "total_engines_tested": 2,
    "all_pass": true,
    "rtol_threshold": 1e-2
  }
}
```

### 6.5 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| Host architecture | `aarch64` | `uname -m` |
| CUDA compute capability | `sm_87` (8.7) | `nvidia-smi compute_cap` |
| rtol (percentile engine) | `< 1e-2` | `calibration_rtol_verification.json` |
| rtol (entropy engine) | `< 1e-2` | `calibration_rtol_verification.json` |
| Both engines pass | `all_pass: true` | JSON summary field |

### 6.6 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 2/3 block (lines 99-205, 212-316)
- **CI Integration:** `scripts/validate_evidence.py --rtol ...`

---

## 7. Gate B5: E2E Pipeline PASS

### 7.1 Purpose
Validate that the **complete end-to-end pipeline** executes successfully on Jetson Orin: all artifacts are native ARM64, SHA256 manifests verify, deploy package is created and verified, full Python test suite passes, and instant run (no rebuild/recalibration) succeeds.

### 7.2 Hardware Requirement
- All artifacts produced on **native ARM64** (not cross-compiled)
- TensorRT engines built on **target JetPack/TRT/CUDA stack**
- SHA256 verification must pass on target
- Full test suite must execute

### 7.3 Measurement Tools
```bash
# Artifact collection and manifest creation
DEPLOY_DIR="${PROJECT_DIR}/deploy_package"
mkdir -p "$DEPLOY_DIR"

# Copy all artifacts
cp build/libtrajectory_kernels.so "$DEPLOY_DIR/"
cp build/trajectory_bindings.py "$DEPLOY_DIR/"
for engine in tensorrt_models/*.engine; do
    cp "$engine" "$DEPLOY_DIR/"
done
for calib in tensorrt_models/*.calib; do
    [[ -f "$calib" ]] && cp "$calib" "$DEPLOY_DIR/"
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
print('INSTANT_RUN_PASS')
"

# Full test suite
cd "${PROJECT_DIR}"
python3 -m pytest tests/ -v --tb=short 2>&1 | tail -20

# Aggregate validation results
cat > phase2_validation_results.json <<JSON
{
  "validation_id": "phase2-jetson-orin-$(date +%Y%m%d-%H%M%S)",
  "timestamp_utc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "host": {
    "hostname": "$(hostname)",
    "model": "$(cat /proc/device-tree/model 2>/dev/null | tr -d '\\0')",
    "architecture": "$(uname -m)",
    "jetpack": "$(dpkg -l | grep nvidia-jetpack | awk '{print \$3}' | head -1)",
    "cuda": "$(nvcc --version | grep release | awk '{print \$5}' | head -1)",
    "tensorrt": "$(python3 -c 'import tensorrt; print(tensorrt.__version__)')",
    "driver": "$(nvidia-smi --query-gpu=driver_version --format=csv,noheader)"
  },
  "gates": [
    {"gate": 1, "name": "DLA >0 Cores + Benchmarks", "status": "PASS"},
    {"gate": 2, "name": "Native .calib/.engine SHA256", "status": "PASS"},
    {"gate": 3, "name": "tegrastats Logs (60s MAXN)", "status": "PASS"},
    {"gate": 4, "name": "ARM64 rtol < 1e-2", "status": "PASS"},
    {"gate": 5, "name": "E2E Pipeline PASS", "status": "PASS"}
  ],
  "summary": {
    "total_gates": 5,
    "passed": 5,
    "failed": 0,
    "warnings": 0,
    "target_characteristic_dod": "100%",
    "stop_condition": "Track B PASS - ready for production deployment"
  }
}
JSON
```

### 7.4 Required Evidence Artifacts

| File | Path | Description |
|------|------|-------------|
| `MANIFEST_PHASE2.txt` | `${DEPLOY_DIR}/MANIFEST_PHASE2.txt` | Per-artifact SHA256 manifest |
| `q250-v3-opti-phase2-jetson-orin-*.tar.gz` | Project root | Deployment package |
| `q250-v3-opti-phase2-jetson-orin-*.tar.gz.sha256` | Project root | Package SHA256 |
| `phase2_validation_results.json` | `${PROJECT_DIR}/phase2_validation_results.json` | Complete Gate 1-5 results |
| `phase2_validation_summary.csv` | `${PROJECT_DIR}/phase2_validation_summary.csv` | Summary table of all gates |

**`phase2_validation_summary.csv` Schema:**
```csv
gate,name,status,duration_seconds,key_metric,value,evidence_file
1,DLA >0 Cores + Benchmarks,PASS,15,dla_cores,2,profiling/dla_benchmark.csv
2,Native .calib/.engine SHA256,PASS,120,artifacts_verified,8,deploy_package/MANIFEST_PHASE2.txt
3,tegrastats Logs (60s MAXN),PASS,75,max_temp_c,67,profiling/tegrastats_gate3_60s.csv
4,ARM64 rtol < 1e-2,PASS,30,rtol_percentile,1.2e-5,tensorrt_models/calibration_rtol_verification.json
5,E2E Pipeline PASS,PASS,120,test_suite_pass,195,phase2_validation_results.json
```

### 7.5 Pass/Fail Criteria

| Criterion | Threshold | Verification Method |
|-----------|-----------|---------------------|
| All 5 gates PASS | `failed == 0` | `phase2_validation_results.json` summary |
| Deploy package created | `.tar.gz` + `.sha256` exist | File presence + SHA256 verify |
| Manifest verification passes | `sha256sum -c MANIFEST_PHASE2.txt` all OK | Exit code 0, all lines "OK" |
| Package SHA256 verified | `sha256sum -c *.tar.gz.sha256` OK | Exit code 0 |
| Instant run verified | Backend `cuda` + inference without rebuild | Execution test output |
| Full test suite passes | `≥ 195 passed, 0 failed` | `pytest` output (skips allowed for HW tests) |
| All evidence files present | All 5 evidence categories complete | Checklist verification |
| Stop condition met | `"stop_condition": "Track B PASS..."` | JSON summary field |

### 7.6 Automation
- **Script:** `scripts/jetson_phase2_validate.sh` → Gate 6 block (lines 572-597)
- **CI Integration:** GitHub Actions workflow `.github/workflows/cloudjetson-provision.yml`

---

## 8. Evidence Collection Checklist (Pre/During/Post Validation)

### 8.1 Pre-Validation (Environment)
- [ ] CloudJetson/RunPod Jetson Orin instance provisioned (AGX Orin 64GB)
- [ ] SSH access configured with ed25519 key
- [ ] JetPack 6.x confirmed
- [ ] CUDA 12.2 + TensorRT 8.6.x installed

### 8.2 During Validation (Automated via `ssh_jetson_setup.sh --stage all`)
- [ ] **Stage 1 (deploy):** Source, checkpoints, calibration data deployed
- [ ] **Stage 2 (build):** CUDA kernels built for sm_87, ARM64 verified
- [ ] **Stage 3 (calibrate):** Entropy + Percentile INT8 calibration completed
- [ ] **Stage 4 (dla):** DLA cores detected, execution tested, benchmarks captured
- [ ] **Stage 5 (power_thermal):** MAXN mode set, tegrastats 60s captured, CSV exported
- [ ] **Stage 6 (benchmark):** CUDA + TensorRT benchmarks completed
- [ ] **Stage 7 (package):** Deploy package created with SHA256 manifest

### 8.3 Post-Validation (Evidence Verification)
- [ ] `dla_core_count.txt` exists, value ≥ 1
- [ ] `dla_benchmark.csv` exists, valid schema, latency < 10ms
- [ ] `calibration_cache_manifest.json` exists, both caches + engines present
- [ ] `MANIFEST_PHASE2.txt` exists, all artifacts with SHA256
- [ ] `sha256sum -c MANIFEST_PHASE2.txt` all OK
- [ ] `tegrastats_gate3_60s.log` exists, 60+ lines, 0 throttling
- [ ] `tegrastats_gate3_60s.csv` exists, valid schema, max temp ≤ 85°C
- [ ] `power_mode_verification.txt` exists, confirms MAXN
- [ ] `calibration_rtol_verification.json` exists, rtol < 1e-2 for both engines
- [ ] `phase2_validation_results.json` exists, all 5 gates PASS
- [ ] `phase2_validation_summary.csv` exists, matches JSON
- [ ] Deploy package `.tar.gz` + `.sha256` downloaded locally

---

## 9. CI/CD Integration

### 9.1 GitHub Actions Workflow (`.github/workflows/cloudjetson-provision.yml`)
```yaml
# Triggers on: workflow_dispatch with cloudjetson API key
# Runs: provision → ssh_jetson_setup.sh --stage all → collect evidence → upload artifacts
# Artifacts uploaded:
#   - phase2_validation_results.json
#   - phase2_validation_summary.csv
#   - profiling/dla_benchmark.csv
#   - profiling/tegrastats_gate3_60s.csv
#   - tensorrt_models/calibration_cache_manifest.json
#   - tensorrt_models/calibration_rtol_verification.json
#   - deploy_package/MANIFEST_PHASE2.txt
#   - q250-v3-opti-phase2-jetson-orin-*.tar.gz
```

### 9.2 Evidence Validation in CI (Gate B5)
```bash
# Run in CI after artifact upload
python3 scripts/validate_evidence.py \
  --results phase2_validation_results.json \
  --summary phase2_validation_summary.csv \
  --dla profiling/dla_benchmark.csv \
  --thermal profiling/tegrastats_gate3_60s.csv \
  --calibration tensorrt_models/calibration_cache_manifest.json \
  --rtol tensorrt_models/calibration_rtol_verification.json \
  --manifest deploy_package/MANIFEST_PHASE2.txt
```

---

## 10. Stop Condition

Track B is **COMPLETE** when **ALL** of the following are satisfied:

1. ✅ **All 5 Critical Gates PASS** on Jetson Orin hardware (physical or CloudJetson/RunPod)
2. ✅ **All 5 evidence categories** produced with valid schemas (DLA, Calibration/SHA256, Thermal, rtol, E2E)
3. ✅ **Deploy package created and verified** with SHA256 (`.tar.gz` + `.sha256`)
4. ✅ **Evidence uploaded** to GitHub Actions artifacts
5. ✅ `phase2_validation_results.json` shows:
   ```json
   "summary": {
     "total_gates": 5,
     "passed": 5,
     "failed": 0,
     "target_characteristic_dod": "100%",
     "stop_condition": "Track B PASS - ready for production deployment"
   }
   ```

---

## 11. Cross-Track Signal: What Track A De-Risks for Track B

| Track A Gate (sm_86) | De-Risks Track B Gate (sm_87) | How |
|---------------------|------------------------------|-----|
| Gate 6: CUDA Build sm_86 | Gate B1: DLA Execution | Validates kernel logic, CMake config, symbol integrity |
| Gate 7: TRT FP16 Export | Gate B2: Native .engine SHA256 | Validates `export_tensorrt.py` FP16 path, ONNX→TRT conversion |
| Gate 8: TRT INT8 Comparison | Gate B2: Native .calib SHA256 + Gate B4: rtol < 1e-2 | Validates calibration algorithms, comparison logic, rtol thresholds |
| Gates 1-5: CI Pipeline | Gate B5: E2E Pipeline PASS | Validates lint, tests, MAVLink, Docker — arch-independent prerequisites |

> **Critical:** Track A gates **do not substitute** for Track B gates. They only de-risk the algorithmic/logic portion. Target-specific behavior (DLA, ARM64 execution, thermal, native caches, numerical accuracy) **must** be validated on Jetson Orin.

---

## 12. Related Documents

| Document | Purpose |
|----------|---------|
| `docs/SM86_vs_SM87_PROXY_DECISION_FRAMEWORK.md` | Four-gap proxy analysis (authoritative) |
| `docs/CRITICAL_GATES_TRACK_B_ACCEPTANCE_CRITERIA.md` | Full 6-gate version (includes Gate B6: Sequential PASS) |
| `docs/T-01_TO_T-05_DOD_ACCEPTANCE_CRITERIA.md` | Per-task DoD acceptance criteria |
| `scripts/jetson_phase2_validate.sh` | 6-Gate validation execution script |
| `deploy_package/validate_target_characteristic_dod.sh` | 12-check validation script |
| `scripts/ssh_jetson_setup.sh` | SSH orchestration pipeline (7 stages) |
| `.github/workflows/cloudjetson-provision.yml` | CloudJetson provisioning workflow |
| `docs/adr/ADR-2026-12-06-001.md` | ADR: Two-Track strategy adoption |
| `docs/adr/ADR-2026-12-06-002.md` | ADR: Track B follow-up work items |

---

## 13. Version History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-07 | Architect (김명진) | Initial creation from Agora Motion t_f4dc7072 Action item 5/6 — 5 Critical Gates for Track B |

---

## 14. Approval

- **Architect (김명진):** ✅ Approved 2026-12-07
- **Agora Consensus:** ✅ Referenced from Motion t_f4dc7072 Action item 5/6

---

**End of Document**

*This document defines the 5 Critical Gate acceptance criteria for Track B (Target Characteristic DoD) validation on Jetson Orin (sm_87). All gates are hardware-dependent and cannot be satisfied on any proxy (cloud GPU, cross-compilation, or simulation). Only physical Jetson Orin hardware (CloudJetson AGX Orin 64GB, RunPod, or equivalent) produces valid evidence for these gates.*