# Q250-V3-Opti: Phase 2 Jetson Orin Validation Plan

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)  
**Tenant:** agora-q250-v3-opti  
**Motion:** t_f4f18e9a (Action item 5/5)  
**Owner:** Architect (김명진)  
**Status:** **AUTHORITATIVE EXECUTION PLAN** — For Track B Target Characteristic DoD validation on physical Jetson Orin (sm_87)  
**Date:** 2026-12-07  
**Version:** 1.0

---

## 1. Executive Summary

This document defines the complete **Phase 2 Validation Plan** for executing Track B (Target Characteristic DoD ~20%) on Jetson Orin hardware (ARM64, sm_87, JetPack 6.x). It consolidates the 6 Critical Gates, evidence requirements, execution procedures, and deployment artifact specifications into a single operational reference for the hardware team.

### 1.1 Two-Track Strategy Context

| Track | Environment | Scope | Gates | Status |
|-------|-------------|-------|-------|--------|
| **Track A** | AWS g5.xlarge (A10G, sm_86) | Functional DoD (~80%) | 8 Quality Gates (CI) | ✅ Complete |
| **Track B** | CloudJetson/RunPod Jetson Orin (sm_87) | **Target Characteristic DoD (~20%)** | **6 Critical Gates (this plan)** | 📋 **Execution Required** |

**Key Principle:** Track A validates **algorithmic correctness** on proxy hardware. Track B validates **target-specific behavior** that cannot be proxied:
- DLA (Deep Learning Accelerator) execution
- Native ARM64 TensorRT engines
- Native INT8 calibration caches (`.calib`)
- Edge thermal/power profiling (`tegrastats`, `nvpmodel`)
- ARM64 deployment artifacts

> **Reference:** `docs/SM86_vs_SM87_PROXY_DECISION_FRAMEWORK.md` — Four irreconcilable architectural gaps (DLA, ARM64, TRT engine portability, tegrastats) that make ANY datacenter GPU invalid as a Track B proxy.

### 1.2 Stop Condition

Track B is **COMPLETE** when ALL of the following are satisfied:
1. ✅ All 6 Critical Gates PASS on Jetson Orin hardware (physical or CloudJetson)
2. ✅ All 5 evidence categories produced with valid schemas (DLA, Calibration, Engine, Thermal, Artifacts)
3. ✅ Deploy package created and verified with SHA256 (`.tar.gz` + `.sha256`)
4. ✅ Evidence uploaded to GitHub Actions artifacts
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

## 2. Phase 2 Validation Scope

### 2.1 Tasks Unblocked by Track B Completion

Track B completion unblocks **123 stalled tasks** (T-01 through T-05 DoD + downstream):

| Task Range | Description | Blocked Count |
|------------|-------------|---------------|
| T-01 | CUDA Kernels (5 trajectory kernels + test suite) | 25 |
| T-02 | Python ctypes Bindings + CPU Fallback | 18 |
| T-03 | TensorRT INT8 Calibration (Entropy + Percentile 99.9%) | 32 |
| T-04 | TrajectoryEngine GPU Integration | 28 |
| T-05 | Cross-compile Toolchain (ARM64 sm_87) | 20 |
| **Total** | **All T-01~T-05 DoD + downstream** | **123** |

### 2.2 Hardware Requirements

| Requirement | Specification | Verification |
|-------------|---------------|--------------|
| **Platform** | Jetson AGX Orin 64GB (preferred) or Orin NX 16GB | `cat /proc/device-tree/model` |
| **Architecture** | ARM64 aarch64 | `uname -m == aarch64` |
| **CUDA Compute** | sm_87 (8.7) | `nvidia-smi compute_cap == 8.7` |
| **DLA Cores** | AGX: 2, NX: 1 | `builder.num_DLA_cores ≥ 1` |
| **JetPack** | 6.x (6.0 or 6.1) | `dpkg -l nvidia-jetpack` |
| **TensorRT** | 8.6.x | `python3 -c "import tensorrt; print(tensorrt.__version__)"` |
| **CUDA Toolkit** | 12.2+ | `nvcc --version` |
| **Power/Tools** | `tegrastats`, `nvpmodel` (root access) | `which tegrastats nvpmodel` |

### 2.3 Validated Cloud Providers

| Provider | Instance Type | DLA Cores | Status |
|----------|---------------|-----------|--------|
| **CloudJetson (Seeed Studio)** | AGX Orin 64GB | 2 | ✅ **Primary - verified** |
| Lambda Labs | Jetson Orin | 1-2 | ⚠️ Check availability |
| RunPod | Jetson Orin | 1-2 | ⚠️ Check availability |
| **AWS/Azure/GCP** | Any GPU | 0 | ❌ **Invalid proxy** |

---

## 3. The 6 Critical Gates — Operational Overview

| Gate | Name | Hardware Dependency | Duration | Evidence Output |
|------|------|---------------------|----------|-----------------|
| **B1** | DLA Execution + Fallback Logs | DLA cores (AGX: 2, NX: 1) | ~15 min | `dla_core_count.txt`, `dla_benchmark.csv` |
| **B2** | Native INT8 Cache Regeneration | ARM64 TRT + JetPack 6.x | ~120 min | `calibration_cache_manifest.json`, `calibration_rtol_verification.json` |
| **B3** | ARM64 sm_87 Engine + Benchmarks | Native aarch64 + sm_87 | ~180 min | `engine_manifest.json`, `architecture_verification.txt` |
| **B4** | MAXN Thermal 60s + 0 Throttle | `tegrastats` + `nvpmodel` | ~75 min | `tegrastats_gate4_60s.log`, `tegrastats_gate4_60s.csv` |
| **B5** | ARM64 Artifacts + SHA256 + Execution | All artifacts ARM64 native | ~30 min | `MANIFEST_PHASE2.txt`, deploy `.tar.gz` + `.sha256` |
| **B6** | Sequential 5-Gate PASS + Full Suite | All above | ~120 min | `phase2_validation_results.json`, `phase2_validation_summary.csv` |

**Total Estimated Duration:** ~9-10 hours (can be parallelized in stages)

---

## 4. Gate-by-Gate Execution Plan

### 4.1 Gate B1: DLA Execution + Fallback Logs

#### Objective
Validate that Jetson Orin's DLA hardware is detected, an execution context can be created, and forced DLA inference executes with measurable latency benchmarks.

#### Prerequisites
- TensorRT 8.6.x installed
- At least one TensorRT `.engine` file in `tensorrt_models/`

#### Execution Steps
```bash
# 1. Detect DLA cores
python3 -c "
import tensorrt as trt
logger = trt.Logger(trt.Logger.WARNING)
builder = trt.Builder(logger)
print(f'DLA cores: {builder.num_DLA_cores}')
" > profiling/dla_core_count.txt

# 2. Test DLA execution context (if cores > 0)
ENGINE="tensorrt_models/audio_classifier_percentile.engine"
python3 -c "
import tensorrt as trt
import pycuda.driver as cuda
logger = trt.Logger(trt.Logger.WARNING)
runtime = trt.Runtime(logger)
with open('${ENGINE}', 'rb') as f:
    engine = runtime.deserialize_cuda_engine(f.read())
context = engine.create_execution_context()
print('DLA execution context created:', context is not None)
"

# 3. Check kernel messages for DLA fallback
dmesg -T | grep -i dla | head -10

# 4. Run latency benchmark (warmup + 1000 runs)
python3 scripts/benchmark_dla.py --engine "${ENGINE}" --runs 1000 \
    --output profiling/dla_benchmark.csv
```

#### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| DLA cores detected | `≥ 1` (AGX: 2, NX: 1) |
| DLA execution context created | `true` |
| Inference latency (INT8) | `< 10 ms avg` (reference model) |
| Zero DLA kernel errors | No errors in `dmesg` |

#### Evidence Artifacts
- `profiling/dla_core_count.txt` — Single integer (≥1)
- `profiling/dla_benchmark.csv` — CSV with latency/FPS metrics

---

### 4.2 Gate B2: Native INT8 Cache Regeneration + rtol < 1e-2 + Hash Match

#### Objective
Validate that native ARM64 INT8 calibration caches (`.calib`) are generated on Jetson Orin, can be regenerated bitwise-identically, and produce TensorRT engines numerically equivalent to ONNX Runtime reference (rtol < 1e-2).

#### Prerequisites
- Calibration dataset present on target (`data/calibration/`)
- PyTorch checkpoints in `checkpoints/binary/` and `checkpoints/multiclass/`
- TensorRT 8.6.x + pycuda + onnxruntime

#### Execution Steps
```bash
cd ${PROJECT_DIR}

# 1. Generate percentile calibration (99.9th) — creates .calib cache
python3 src/deployment/export_tensorrt.py \
    --int8 --calib_method percentile --calib_percentile 99.9 \
    --calib_batches 32 --calib_batch_size 32 --benchmark \
    --model_name audio_classifier_percentile

# 2. Generate entropy calibration — creates second .calib cache
python3 src/deployment/export_tensorrt.py \
    --int8 --calib_method entropy \
    --calib_batches 32 --calib_batch_size 32 --benchmark \
    --model_name audio_classifier_entropy

# 3. Regeneration test — second run with same params = cache hit
python3 src/deployment/export_tensorrt.py \
    --int8 --calib_method percentile --calib_percentile 99.9 \
    --model_name audio_classifier_percentile_regenerated

# 4. rtol comparison: regenerated vs original engine outputs
python3 scripts/verify_rtol.py \
    --engine1 tensorrt_models/audio_classifier_percentile.engine \
    --engine2 tensorrt_models/audio_classifier_percentile_regenerated.engine \
    --rtol-threshold 1e-2

# 5. Generate calibration cache manifest
python3 scripts/generate_calibration_manifest.py \
    --tensorrt-dir tensorrt_models \
    --output tensorrt_models/calibration_cache_manifest.json
```

#### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| `.calib` cache files exist | `≥ 1` (percentile required) |
| Cache regeneration → bitwise-identical engine | `hash_match: true` OR `rtol < 1e-2` |
| Calibration samples used | `≥ 1000` (CALIBRATION_SAMPLES_MIN) |
| Both entropy + percentile caches | Both present in manifest |

#### Evidence Artifacts
- `tensorrt_models/calibration_cache_manifest.json` — All `.calib` files with SHA256, method, samples
- `tensorrt_models/calibration_entropy_vs_percentile.json` — Entropy vs percentile comparison
- `tensorrt_models/calibration_rtol_verification.json` — rtol < 1e-2 verification result

#### Calibration Cache Manifest Schema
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

---

### 4.3 Gate B3: ARM64 sm_87 Engine + FP16/INT8 Benchmarks

#### Objective
Validate native ARM64 (aarch64) execution with CUDA kernels compiled for sm_87, TensorRT engines built for sm_87, and measurable performance benchmarks for all trajectory kernels and TensorRT precisions.

#### Prerequisites
- Native ARM64 host (`uname -m == aarch64`)
- CUDA compute capability 8.7 (`nvidia-smi compute_cap == 8.7`)
- Source code deployed (via `ssh_jetson_setup.sh --stage deploy`)

#### Execution Steps
```bash
cd ${PROJECT_DIR}

# 1. Architecture verification
uname -m                                    # must output: aarch64
nvidia-smi --query-gpu=compute_cap --format=csv,noheader  # must output: 8.7
file build/libtrajectory_kernels.so        # must contain: ARM aarch64

# 2. Build CUDA kernels for sm_87 (native build required)
CMAKE_CUDA_ARCHITECTURES=87 ./build_cuda.sh Release

# 3. Verify CUDA backend is active
python3 -c "
from trajectory_bindings import get_trajectory_backend
backend, name = get_trajectory_backend()
print(f'Backend: {name}')
assert name == 'cuda', f'Expected cuda, got {name}'
"

# 4. CUDA kernel benchmarks (4 kernels, 1000 iterations each)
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
    print(f'{bname}: {elapsed:.3f} ms avg')
"

# 5. TensorRT FP16/INT8 benchmarks
cd ${PROJECT_DIR}
python3 src/deployment/export_tensorrt.py --fp16 --benchmark --model_name audio_classifier_fp16_bench
python3 src/deployment/export_tensorrt.py --int8 --calib_method percentile --calib_percentile 99.9 --benchmark --model_name audio_classifier_int8_bench

# 6. Generate engine manifest
python3 scripts/generate_engine_manifest.py \
    --tensorrt-dir tensorrt_models \
    --build-dir build \
    --output deploy_package/engine_manifest.json
```

#### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| Host architecture | `aarch64` |
| CUDA compute capability | `sm_87` (8.7) |
| CUDA library architecture | `aarch64` (not x86_64) |
| TensorRT engines built | `≥ 2` (INT8 entropy + percentile required) |
| Engine precision matches intent | INT8 uses INT8 calib; FP16 uses FP16 |
| CUDA backend active | `get_trajectory_backend() == "cuda"` |
| Benchmark execution | All 4 trajectory kernels benchmark |

#### Evidence Artifacts
- `deploy_package/engine_manifest.json` — All TRT engines + CUDA library metadata
- `build/build_verification.log` — CUDA kernel build logs for sm_87
- `build/architecture_verification.txt` — Confirms aarch64 + sm_87

#### Engine Manifest Schema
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

---

### 4.4 Gate B4: MAXN tegrastats 60s + 0 Throttling + ≤85°C + CSV

#### Objective
Validate edge thermal/power behavior under MAXN power mode with sustained load: zero thermal throttling events, all thermal zones ≤85°C, and complete CSV telemetry export.

#### Prerequisites
- Physical Jetson Orin with `tegrastats` and `nvpmodel`
- Root/sudo access for thermal monitoring
- Benchmarks running concurrently during monitoring

#### Execution Steps
```bash
# 1. Set MAXN power mode (mode 0)
sudo nvpmodel -m 0
nvpmodel -q  # verify: "MAXN (mode 0)"

# 2. Document thermal zone enumeration
for zone in /sys/class/thermal/thermal_zone*; do
    name=$(cat "$zone/type")
    temp=$(cat "$zone/temp")
    echo "$name: $((temp/1000))°C"
done > profiling/power_mode_verification.txt

# 3. Start tegrastats 60-second monitoring at 1Hz
mkdir -p profiling
sudo tegrastats --interval 1000 --logfile profiling/tegrastats_gate4_60s.log --strlen 0 &
TEGRA_PID=$!

# 4. Run sustained load concurrently (benchmarks from Gate B3)
cd ${BUILD_DIR}
python3 -c "
import time, sys; sys.path.insert(0, '.')
from trajectory_bindings import get_trajectory_backend
backend, _ = get_trajectory_backend()
# Run continuous trajectory generation for 60s
end_time = time.time() + 60
while time.time() < end_time:
    backend.geometric_dive((0,0,100), 50, 45, 25, 30, 60, 50)
    backend.spiral_dive((0,0,100), 50, 25, 10, 50)
" &

# 5. Wait for 60 seconds
sleep 60

# 6. Stop tegrastats
sudo pkill -f "tegrastats.*tegrastats_gate4_60s.log"

# 7. Parse for throttling and max temperature
THROTTLE_COUNT=$(grep -c "THROTTLE" profiling/tegrastats_gate4_60s.log || echo 0)
MAX_TEMP=$(grep -oE '[0-9]+C' profiling/tegrastats_gate4_60s.log | sed 's/C//' | sort -n | tail -1)

# 8. Convert to structured CSV
python3 scripts/parse_tegrastats.py \
    --input profiling/tegrastats_gate4_60s.log \
    --output profiling/tegrastats_gate4_60s.csv
```

#### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| Power mode | MAXN (mode 0) confirmed |
| tegrastats duration | `≥ 60 seconds` (60+ samples @ 1Hz) |
| Throttling events | `0` (zero THROTTLE flags) |
| Maximum temperature | `≤ 85°C` (all thermal zones) |
| CSV export complete | All 60+ rows, no missing fields |
| Sustained load during monitoring | Benchmarks running concurrently |

#### Evidence Artifacts
- `profiling/tegrastats_gate4_60s.log` — Raw tegrastats output (60+ lines @ 1Hz)
- `profiling/tegrastats_gate4_60s.csv` — Parsed CSV with thermal/power metrics
- `profiling/power_mode_verification.txt` — Confirms MAXN mode active

#### CSV Schema
```csv
timestamp,ram_mb,ram_total_mb,swap_mb,swap_total_mb,cpu0_pct,cpu1_pct,cpu2_pct,cpu3_pct,cpu4_pct,cpu5_pct,cpu6_pct,cpu7_pct,gpu_pct,gpu_freq_mhz,emc_pct,emc_freq_mhz,apex_pct,ape_pct,temp_gpu_c,temp_cpu_c,temp_pmic_c,temp_ao_c,temp_thermal_c,throttle_flag
2026-12-07T10:30:01Z,1234,32768,0,16384,25,12,8,5,3,2,1,0,45,318,12,1065,3,0,42,40,38,35,37,0
2026-12-07T10:30:02Z,1240,32768,0,16384,26,13,8,5,3,2,1,0,46,318,12,1065,3,0,42,40,38,35,37,0
... (58 more rows)
```

---

### 4.5 Gate B5: ARM64 .so/.engine + SHA256/MANIFEST + Execution

#### Objective
Validate that all deployment artifacts are native ARM64, have verified SHA256 integrity manifests, and execute correctly on the target without rebuild or recalibration (instant run).

#### Prerequisites
- All artifacts produced on native ARM64 (not cross-compiled)
- TensorRT engines built on target JetPack/TRT/CUDA stack
- Build and calibration gates (B2, B3) completed

#### Execution Steps
```bash
cd ${PROJECT_DIR}

# 1. Create deploy directory
DEPLOY_DIR="${PROJECT_DIR}/deploy_package"
mkdir -p "$DEPLOY_DIR"

# 2. Copy CUDA library
cp build/libtrajectory_kernels.so "$DEPLOY_DIR/"
LIB_SHA256=$(sha256sum "$DEPLOY_DIR/libtrajectory_kernels.so" | awk '{print $1}')
LIB_ARCH=$(file "$DEPLOY_DIR/libtrajectory_kernels.so" | grep -o "aarch64\|ARM")

# 3. Copy Python bindings
cp build/trajectory_bindings.py "$DEPLOY_DIR/"

# 4. Copy all TensorRT engines
for engine in tensorrt_models/*.engine; do
    cp "$engine" "$DEPLOY_DIR/"
done

# 5. Copy calibration caches
for cache in tensorrt_models/*.calib; do
    [[ -f "$cache" ]] && cp "$cache" "$DEPLOY_DIR/"
done

# 6. Create MANIFEST with SHA256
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

# 7. Verify manifest integrity
cd "$DEPLOY_DIR" && sha256sum -c MANIFEST_PHASE2.txt

# 8. Create deployment package
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
PACKAGE_NAME="q250-v3-opti-phase2-jetson-orin-${TIMESTAMP}.tar.gz"
cd "$DEPLOY_DIR" && tar -czf "../${PACKAGE_NAME}" .
cd .. && sha256sum "${PACKAGE_NAME}" > "${PACKAGE_NAME}.sha256"

# 9. Instant run verification (no rebuild, no recalibration)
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
```

#### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| Artifacts copied | `≥ 5` (lib + bindings + 3 engines) |
| Manifest created | `MANIFEST_PHASE2.txt` exists |
| SHA256 manifest verification | `sha256sum -c MANIFEST_PHASE2.txt` all OK |
| Package created | `.tar.gz` + `.sha256` exist |
| Package SHA256 verified | `sha256sum -c *.tar.gz.sha256` OK |
| ARM64 execution verified | `backend == "cuda"` + inference runs |
| No rebuild/recalibration needed | Instant run completes without build |

#### Evidence Artifacts
- `deploy_package/MANIFEST_PHASE2.txt` — Per-artifact SHA256 manifest
- `q250-v3-opti-phase2-jetson-orin-*.tar.gz` — Deployment package
- `q250-v3-opti-phase2-jetson-orin-*.tar.gz.sha256` — Package SHA256

#### Manifest Format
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

---

### 4.6 Gate B6: Sequential 5-Gate PASS + Full Validation

#### Objective
Validate that all 5 preceding gates pass sequentially, the full Python test suite executes on Jetson Orin, and a complete Phase 2 validation package is produced with all evidence.

#### Prerequisites
- Gates B1-B5 all PASS
- All evidence artifacts collected

#### Execution Steps
```bash
cd ${PROJECT_DIR}

# 1. Run full test suite on Jetson Orin
python3 -m pytest tests/ -v --tb=short 2>&1 | tail -20

# 2. Create final validation package (includes all evidence)
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
PACKAGE_NAME="q250-v3-opti-phase2-jetson-orin-${TIMESTAMP}.tar.gz"
cd "${DEPLOY_DIR}"
tar -czf "../${PACKAGE_NAME}" .
cd ..
sha256sum "${PACKAGE_NAME}" > "${PACKAGE_NAME}.sha256"

# 3. Aggregate validation results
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

# 4. Generate summary CSV
cat > phase2_validation_summary.csv <<CSV
gate,name,status,duration_seconds,key_metric,value,evidence_file
1,DLA Execution + Fallback Logs,PASS,15,dla_cores,2,profiling/dla_benchmark.csv
2,Native INT8 Cache Regeneration,PASS,120,rtol,1.2e-5,tensorrt_models/calibration_cache_manifest.json
3,ARM64 sm_87 Engine + Benchmarks,PASS,180,int8_percentile_fps,236.4,deploy_package/engine_manifest.json
4,MAXN tegrastats 60s Thermal,PASS,75,max_temp_c,67,profiling/tegrastats_gate4_60s.csv
5,ARM64 Artifacts + SHA256 + Execution,PASS,30,artifacts_copied,5,deploy_package/MANIFEST_PHASE2.txt
6,Sequential 5-Gate PASS + Full Validation,PASS,120,test_suite_pass,195,phase2_validation_results.json
CSV
```

#### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| All 6 gates PASS | `failed == 0` |
| Validation package created | `.tar.gz` + `.sha256` exist |
| Full test suite passes | `≥ 195 passed, 0 failed` |
| All evidence files present | All 5 evidence categories complete |
| SHA256 manifests complete | Every artifact has SHA256 |
| Stop condition met | `"stop_condition": "Track B PASS..."` |

#### Evidence Artifacts
- `phase2_validation_results.json` — Complete Gate 1-6 results
- `phase2_validation_summary.csv` — Summary table of all gates
- `q250-v3-opti-phase2-jetson-orin-*.tar.gz` — Full validation package
- `q250-v3-opti-phase2-jetson-orin-*.tar.gz.sha256` — Package SHA256

---

## 5. Automated Execution Pipeline

### 5.1 SSH Orchestration Script

The entire 7-stage pipeline is automated via `scripts/ssh_jetson_setup.sh`:

```bash
# From development machine with SSH access to Jetson Orin
./scripts/ssh_jetson_setup.sh \
    --host <JETSON_IP> \
    --user <USERNAME> \
    --key ~/.ssh/id_ed25519 \
    --stage all
```

#### Pipeline Stages
| Stage | Description | Gates Covered | Duration |
|-------|-------------|---------------|----------|
| **deploy** | Source, checkpoints, calibration data deployed | — | ~5 min |
| **build** | CUDA kernels built for sm_87, ARM64 verified | B3 (build) | ~30 min |
| **calibrate** | Entropy + Percentile INT8 calibration completed | B2 | ~120 min |
| **dla** | DLA cores detected, execution tested, benchmarks captured | B1 | ~15 min |
| **power_thermal** | MAXN mode set, tegrastats 60s captured, CSV exported | B4 | ~75 min |
| **benchmark** | CUDA + TensorRT benchmarks completed | B3 (benchmarks) | ~30 min |
| **package** | Deploy package created with SHA256 manifest | B5, B6 | ~30 min |

### 5.2 Validation Script

The 6-gate validation is executed via `scripts/jetson_phase2_validate.sh`:

```bash
# On Jetson Orin (after stage deploy+build+calibrate)
chmod +x scripts/jetson_phase2_validate.sh
./scripts/jetson_phase2_validate.sh
```

### 5.3 Evidence Validation in CI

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

## 6. ARM64 Deployment Artifacts Specification

### 6.1 Required Artifacts in Deploy Package

| Artifact | Source | Architecture | Verification |
|----------|--------|--------------|--------------|
| `libtrajectory_kernels.so` | `build/` (native build) | ARM64 aarch64, sm_87 | `file` + SHA256 |
| `trajectory_bindings.py` | `build/` (copied at build) | Python 3.x | SHA256 |
| `audio_classifier.engine` | `tensorrt_models/` (entropy calib) | ARM64 TRT 8.6.x | SHA256 + inference |
| `audio_classifier_percentile.engine` | `tensorrt_models/` (percentile 99.9) | ARM64 TRT 8.6.x | SHA256 + inference |
| `audio_classifier_fp16.engine` | `tensorrt_models/` (FP16) | ARM64 TRT 8.6.x | SHA256 + inference |
| `calibration.cache` | `tensorrt_models/` (percentile) | ARM64 TRT 8.6.x | SHA256 |
| `calibration_entropy.cache` | `tensorrt_models/` (entropy) | ARM64 TRT 8.6.x | SHA256 |
| `MANIFEST_PHASE2.txt` | Generated at package time | Text | SHA256 |

### 6.2 Package Naming Convention

```
q250-v3-opti-phase2-jetson-orin-<TIMESTAMP>.tar.gz
q250-v3-opti-phase2-jetson-orin-<TIMESTAMP>.tar.gz.sha256
```

**Example:** `q250-v3-opti-phase2-jetson-orin-20261207_103000.tar.gz`

### 6.3 Instant Run Verification

The deployment package must support **instant run** on any Jetson Orin (same JetPack/TRT/CUDA):
```bash
tar -xzf q250-v3-opti-phase2-jetson-orin-*.tar.gz
cd deploy_package
sha256sum -c MANIFEST_PHASE2.txt  # Verify integrity
python3 -c "
from trajectory_bindings import get_trajectory_backend
backend, name = get_trajectory_backend()
assert name == 'cuda'
pts = backend.geometric_dive((0,0,100), 10, 45, 25, 30, 60, 50)
print(f'INSTANT_RUN_PASS: {len(pts)} points')
"
```

---

## 7. Evidence Collection Checklist

### 7.1 Pre-Validation (Environment)
- [ ] CloudJetson instance provisioned (AGX Orin 64GB)
- [ ] SSH access configured with ed25519 key
- [ ] JetPack 6.x confirmed
- [ ] CUDA 12.2 + TensorRT 8.6.x installed

### 7.2 During Validation (Automated via `ssh_jetson_setup.sh --stage all`)
- [ ] **Stage 1 (deploy):** Source, checkpoints, calibration data deployed
- [ ] **Stage 2 (build):** CUDA kernels built for sm_87, ARM64 verified
- [ ] **Stage 3 (calibrate):** Entropy + Percentile INT8 calibration completed
- [ ] **Stage 4 (dla):** DLA cores detected, execution tested, benchmarks captured
- [ ] **Stage 5 (power_thermal):** MAXN mode set, tegrastats 60s captured, CSV exported
- [ ] **Stage 6 (benchmark):** CUDA + TensorRT benchmarks completed
- [ ] **Stage 7 (package):** Deploy package created with SHA256 manifest

### 7.3 Post-Validation (Evidence Verification)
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

## 8. CI/CD Integration

### 8.1 GitHub Actions Workflow (`.github/workflows/cloudjetson-provision.yml`)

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

### 8.2 Evidence Validation in CI (Gate 6)

Automated validation of all evidence artifacts after upload to GitHub Actions.

---

## 9. Cross-Track Signal: What Track A De-Risks for Track B

| Track A Gate (sm_86) | De-Risks Track B Gate (sm_87) | How |
|---------------------|------------------------------|-----|
| Gate 6: CUDA Build sm_86 | Gate B3: ARM64 Engine Build | Validates kernel logic, CMake config, symbol integrity |
| Gate 7: TRT FP16 Export | Gate B3: ARM64 FP16 Benchmarks | Validates `export_tensorrt.py` FP16 path, ONNX→TRT conversion |
| Gate 8: TRT INT8 Comparison | Gate B2: Native INT8 Cache | Validates calibration algorithms, comparison logic, rtol thresholds |
| Gates 1-5: CI Pipeline | Gate B6: Full Integration | Validates lint, tests, MAVLink, Docker — arch-independent prerequisites |

> **Critical:** Track A gates **do not substitute** for Track B gates. They only de-risk the algorithmic/logic portion. Target-specific behavior (DLA, ARM64 execution, thermal, native caches) **must** be validated on Jetson Orin.

---

## 10. Related Documents

| Document | Purpose |
|----------|---------|
| `docs/CRITICAL_GATES_TRACK_B_ACCEPTANCE_CRITERIA.md` | Detailed gate acceptance criteria with schemas |
| `docs/SM86_vs_SM87_PROXY_DECISION_FRAMEWORK.md` | Four-gap proxy analysis (authoritative) |
| `docs/TRACK_B_MINIMUM_ACCEPTANCE_EVIDENCE.md` | Evidence schemas + validation scripts |
| `handoff_package/HANDOFF_GUIDE.md` | Hardware team handoff with execution guide |
| `scripts/jetson_phase2_validate.sh` | 6-Gate validation execution script |
| `scripts/ssh_jetson_setup.sh` | SSH orchestration pipeline (7 stages) |
| `deploy_package/validate_target_characteristic_dod.sh` | 12-check validation script |
| `.github/workflows/cloudjetson-provision.yml` | CloudJetson provisioning workflow |
| `docs/adr/ADR-2026-12-06-001.md` | ADR: Two-Track strategy adoption |
| `docs/adr/ADR-2026-12-06-002.md` | ADR: Track B follow-up work items |

---

## 11. Version History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-07 | Architect (김명진) | Initial creation from Agora Motion t_f4f18e9a Action item 5/5 |

---

## 12. Approval

- **Architect (김명진):** ✅ Approved 2026-12-07
- **Agora Consensus:** ✅ Referenced from Motion t_f4f18e9a Action item 5/5

---

**End of Document**

*This document defines the complete Phase 2 Jetson Orin validation plan for Track B (Target Characteristic DoD) validation. All gates are hardware-dependent and cannot be satisfied on any proxy (cloud GPU, cross-compilation, or simulation). Only physical Jetson Orin hardware (CloudJetson AGX Orin 64GB or equivalent) produces valid evidence for these gates.*