# Track B Minimum Acceptance Evidence Specification

**Project**: Q250-V3-Opti  
**Track**: B (Target Characteristic DoD ~20%)  
**Target Hardware**: Jetson AGX Orin 64GB (ARM64, sm_87, JetPack 6.x)  
**Validated Provider**: CloudJetson (Seeed Studio) — Lambda Labs/RunPod do NOT offer ARM64 Jetson Orin  
**Status**: Evidence schemas defined; hardware provisioning blocked on CloudJetson API key  

---

## Overview

This document defines the **minimum acceptance evidence** that must be produced when Track B validation executes on Jetson Orin hardware. Each evidence type has a required schema/format, pass/fail criteria, and validation method.

The 6 Critical Gates for Track B (defined in `scripts/jetson_phase2_validate.sh` and `deploy_package/validate_target_characteristic_dod.sh`) map to these 5 evidence categories:

| Gate | Evidence Category | Validation Script |
|------|-------------------|-------------------|
| Gate 1 | DLA Core Count + Benchmark CSV | `jetson_phase2_validate.sh` Gate 1 |
| Gate 2 | `.calib` Cache Verification | `jetson_phase2_validate.sh` Gate 2 |
| Gate 3 | ARM64 sm_87 Engine + Benchmarks | `jetson_phase2_validate.sh` Gate 3 |
| Gate 4 | tegrastats Logs (60s, MAXN, ≤85°C, 0 throttling, CSV) | `jetson_phase2_validate.sh` Gate 4 |
| Gate 5 | ARM64 .so/.engine + SHA256/MANIFEST + Execution | `jetson_phase2_validate.sh` Gate 5 |
| Gate 6 | Full Pipeline Integration | `jetson_phase2_validate.sh` Gate 6 |

---

## Evidence 1: DLA Core Count + Benchmark CSV

### Required Files
| File | Path | Description |
|------|------|-------------|
| `dla_core_count.txt` | `${PROFILING_DIR}/dla_core_count.txt` | Single integer: number of DLA cores detected |
| `dla_benchmark.csv` | `${PROFILING_DIR}/dla_benchmark.csv` | DLA execution latency benchmarks |

### `dla_core_count.txt` Format
```
<integer>
```
**Example**: `2`

### `dla_benchmark.csv` Schema
```csv
engine_name,layer_count,dla_cores_available,execution_context_created,inference_ms_avg,inference_ms_std,inference_ms_min,inference_ms_max,fps
audio_classifier_percentile.engine,42,2,true,4.23,0.15,3.98,4.87,236.4
```

### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| DLA cores detected | `≥ 1` (Orin AGX has 2 DLA cores) |
| DLA execution context created | `true` |
| Inference latency (INT8) | `< 10 ms avg` (for reference model) |
| Zero DLA-related kernel errors in dmesg | Verified |

### Validation Command
```bash
python3 -c "
import tensorrt as trt
logger = trt.Logger(trt.Logger.WARNING)
builder = trt.Builder(logger)
print(builder.num_DLA_cores)
" > ${PROFILING_DIR}/dla_core_count.txt
```

---

## Evidence 2: `.calib` Cache Verification

### Required Files
| File | Path | Description |
|------|------|-------------|
| `calibration_cache_manifest.json` | `${TENSORRT_DIR}/calibration_cache_manifest.json` | Metadata for all `.calib` files |
| `calibration_entropy_vs_percentile.json` | `${TENSORRT_DIR}/calibration_entropy_vs_percentile.json` | Comparison of entropy vs percentile-99.9 calibration |
| `calibration_rtol_verification.json` | `${TENSORRT_DIR}/calibration_rtol_verification.json` | rtol < 1e-2 verification between regenerated caches |

### `calibration_cache_manifest.json` Schema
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

### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| `.calib` cache files exist | `≥ 1` (percentile cache required) |
| Cache regeneration produces bitwise-identical engine | `hash_match: true` OR `rtol < 1e-2` |
| Calibration samples used | `≥ 1000` (CALIBRATION_SAMPLES_MIN) |
| Both entropy and percentile caches generated | Required for comparison |

### Validation Commands
```bash
# Generate cache manifest
python3 -c "
import json, os, hashlib
manifest = {'cache_files': [], 'generated_at': '...'}
for f in ['tensorrt_models/*.calib']:
    if os.path.exists(f):
        stat = os.stat(f)
        with open(f, 'rb') as fp:
            sha256 = hashlib.sha256(fp.read()).hexdigest()
        manifest['cache_files'].append({
            'path': f, 'size_bytes': stat.st_size, 'sha256': sha256
        })
print(json.dumps(manifest, indent=2))
" > ${TENSORRT_DIR}/calibration_cache_manifest.json
```

---

## Evidence 3: tegrastats Logs (60s, MAXN, ≤85°C, 0 Throttling, CSV)

### Required Files
| File | Path | Description |
|------|------|-------------|
| `tegrastats_gate4_60s.log` | `${PROFILING_DIR}/tegrastats_gate4_60s.log` | Raw tegrastats output (1Hz, 60 samples) |
| `tegrastats_gate4_60s.csv` | `${PROFILING_DIR}/tegrastats_gate4_60s.csv` | Parsed CSV with thermal/power metrics |
| `power_mode_verification.txt` | `${PROFILING_DIR}/power_mode_verification.txt` | Confirms MAXN mode (mode 0) active |

### `tegrastats_gate4_60s.log` Format (Raw)
```
RAM 1234/32768MB (lfb 512x4MB) SWAP 0/16384MB (cached 0MB) CPU [25%@1200,12%@1200,8%@1200,5%@1200,3%@1200,2%@1200,1%@1200,0%@1200] GPU 45%@318 GR3D_FREQ 45%@318 EMC 12%@1065 APE 3%@1000 PLL 2%@1000 MTS 0%@1000 temp: GPU@42C CPU@40C PMIC@38C AO@35C thermal@37C
... (59 more lines)
```

### `tegrastats_gate4_60s.csv` Schema
```csv
timestamp,ram_mb,ram_total_mb,swap_mb,swap_total_mb,cpu0_pct,cpu1_pct,cpu2_pct,cpu3_pct,cpu4_pct,cpu5_pct,cpu6_pct,cpu7_pct,gpu_pct,gpu_freq_mhz,emc_pct,emc_freq_mhz,apex_pct,ape_pct,temp_gpu_c,temp_cpu_c,temp_pmic_c,temp_ao_c,temp_thermal_c,throttle_flag
2026-12-07T10:30:01Z,1234,32768,0,16384,25,12,8,5,3,2,1,0,45,318,12,1065,3,0,42,40,38,35,37,0
2026-12-07T10:30:02Z,1240,32768,0,16384,26,13,8,5,3,2,1,0,46,318,12,1065,3,0,42,40,38,35,37,0
... (58 more rows)
```

### `power_mode_verification.txt` Format
```
Current power mode: MAXN (mode 0)
nvpmodel output: NV Power Mode: MAXN
```

### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| Power mode | MAXN (mode 0) confirmed |
| tegrastats duration | `≥ 60 seconds` (60+ samples at 1Hz) |
| Throttling events | `0` (zero THROTTLE flags in log) |
| Maximum temperature | `≤ 85°C` (all thermal zones) |
| CSV export complete | All 60+ rows parsed, no missing fields |
| Sustained load during monitoring | Benchmarks running concurrently |

### Validation Commands
```bash
# Set MAXN mode
sudo nvpmodel -m 0

# Run tegrastats for 60s
sudo tegrastats --interval 1000 --logfile ${PROFILING_DIR}/tegrastats_gate4_60s.log --strlen 0 &
TEGRA_PID=$!
sleep 60
sudo pkill -f "tegrastats.*${PROFILING_DIR}/tegrastats_gate4_60s.log"

# Parse to CSV (simplified - use proper parser in production)
echo "timestamp,ram_mb,ram_total_mb,swap_mb,swap_total_mb,cpu0_pct,cpu1_pct,cpu2_pct,cpu3_pct,cpu4_pct,cpu5_pct,cpu6_pct,cpu7_pct,gpu_pct,gpu_freq_mhz,emc_pct,emc_freq_mhz,apex_pct,ape_pct,temp_gpu_c,temp_cpu_c,temp_pmic_c,temp_ao_c,temp_thermal_c,throttle_flag" > ${PROFILING_DIR}/tegrastats_gate4_60s.csv
# ... proper parsing logic ...

# Verify criteria
THROTTLE_COUNT=$(grep -c "THROTTLE" ${PROFILING_DIR}/tegrastats_gate4_60s.log || echo 0)
MAX_TEMP=$(grep -oE '[0-9]+C' ${PROFILING_DIR}/tegrastats_gate4_60s.log | sed 's/C//' | sort -n | tail -1)
```

---

## Evidence 4: ARM64 sm_87 Engine Verification

### Required Files
| File | Path | Description |
|------|------|-------------|
| `engine_manifest.json` | `${DEPLOY_DIR}/engine_manifest.json` | All TensorRT engines with metadata |
| `build_verification.log` | `${BUILD_DIR}/build_verification.log` | CUDA kernel build logs for sm_87 |
| `architecture_verification.txt` | `${BUILD_DIR}/architecture_verification.txt` | Confirms ARM64 (aarch64) binaries |

### `engine_manifest.json` Schema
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
      "path": "tensorrt_models/audio_classifier_percentile.engine",
      "calibration_method": "percentile",
      "calibration_percentile": 99.9,
      "precision": "INT8",
      "size_bytes": 2097152,
      "sha256": "f6e5d4c3b2a1...",
      "layers": 42,
      "input_shape": [1, 1, 157, 40],
      "output_shape": [1, 4],
      "dla_compatible": true,
      "benchmark_fps": 236.4,
      "benchmark_ms_avg": 4.23,
      "benchmark_ms_std": 0.15
    },
    {
      "name": "audio_classifier_fp16.engine",
      "path": "tensorrt_models/audio_classifier_fp16.engine",
      "calibration_method": "none",
      "precision": "FP16",
      "size_bytes": 4194304,
      "sha256": "1a2b3c4d5e6f...",
      "layers": 42,
      "input_shape": [1, 1, 157, 40],
      "output_shape": [1, 4],
      "dla_compatible": false,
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
      "launch_geometric_dive",
      "launch_spiral_dive", 
      "launch_sine_dive",
      "launch_jink",
      "launch_lut_interpolate",
      "get_trajectory_backend"
    ]
  }
}
```

### `architecture_verification.txt` Format
```
Library: libtrajectory_kernels.so
Architecture: aarch64
CUDA Arch: sm_87
File type: ELF 64-bit LSB shared object, ARM aarch64, version 1 (SYSV), dynamically linked
Build mode: Release
CUDA Toolkit: 12.2
```

### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| Host architecture | `aarch64` (ARM64) confirmed |
| CUDA compute capability | `sm_87` (8.7) confirmed |
| CUDA library architecture | `aarch64` (not x86_64) |
| TensorRT engines built | `≥ 2` (INT8 entropy + INT8 percentile required; FP16 optional) |
| Engine precision matches intent | INT8 engines use INT8 calibration; FP16 engine uses FP16 |
| CUDA backend active | `get_trajectory_backend()` returns `cuda` (not `numpy`) |
| Benchmark execution | All 4 trajectory kernels benchmark successfully |

### Validation Commands
```bash
# Verify ARM64
uname -m  # must output aarch64

# Verify CUDA arch
nvidia-smi --query-gpu=compute_cap --format=csv,noheader  # must output 8.7

# Verify library architecture
file build/libtrajectory_kernels.so  # must contain aarch64/ARM

# Verify CUDA backend
python3 -c "
from trajectory_bindings import get_trajectory_backend
backend, name = get_trajectory_backend()
print(f'Backend: {name}')
assert name == 'cuda', f'Expected cuda, got {name}'
"
```

---

## Evidence 5: Full Pipeline CSV/JSON Output

### Required Files
| File | Path | Description |
|------|------|-------------|
| `phase2_validation_results.json` | `${PROJECT_DIR}/phase2_validation_results.json` | Complete Gate 1-6 results |
| `phase2_validation_summary.csv` | `${PROJECT_DIR}/phase2_validation_summary.csv` | Summary table of all gates |
| `deploy_package_manifest.txt` | `${DEPLOY_DIR}/MANIFEST_PHASE2.txt` | Final deploy package manifest with SHA256 |

### `phase2_validation_results.json` Schema
```json
{
  "validation_id": "phase2-jetson-orin-20261207-103000",
  "timestamp_utc": "2026-12-07T10:30:00Z",
  "host": {
    "hostname": "jetson-orin-01",
    "model": "Jetson AGX Orin 64GB",
    "architecture": "aarch64",
    "jetpack": "6.0",
    "cuda": "12.2",
    "tensorrt": "8.6.3",
    "driver": "550.x"
  },
  "gates": [
    {
      "gate": 1,
      "name": "DLA Execution + Fallback Logs",
      "status": "PASS",
      "evidence": {
        "dla_cores": 2,
        "dla_execution_tested": true,
        "fallback_logs_checked": true,
        "benchmark_csv": "profiling/dla_benchmark.csv"
      },
      "duration_seconds": 15
    },
    {
      "gate": 2,
      "name": "Native INT8 Cache Regeneration + rtol < 1e-2 + Hash Match",
      "status": "PASS",
      "evidence": {
        "cache_regenerated": true,
        "hash_match": true,
        "rtol": 1.2e-5,
        "rtol_pass": true,
        "cache_manifest": "tensorrt_models/calibration_cache_manifest.json"
      },
      "duration_seconds": 120
    },
    {
      "gate": 3,
      "name": "ARM64 sm_87 Engine + FP16/INT8 Benchmarks",
      "status": "PASS",
      "evidence": {
        "architecture": "aarch64",
        "compute_capability": "8.7",
        "engines_built": 3,
        "cuda_library_arch": "aarch64",
        "benchmarks": {
          "geometric_dive_ms": 0.042,
          "spiral_dive_ms": 0.038,
          "sine_dive_ms": 0.035,
          "jink_ms": 0.045,
          "fp16_fps": 412.7,
          "int8_entropy_fps": 245.3,
          "int8_percentile_fps": 236.4
        },
        "engine_manifest": "deploy_package/engine_manifest.json"
      },
      "duration_seconds": 180
    },
    {
      "gate": 4,
      "name": "MAXN tegrastats 60s + 0 Throttling + ≤85°C + CSV",
      "status": "PASS",
      "evidence": {
        "power_mode": "MAXN (mode 0)",
        "tegrastats_duration_s": 62,
        "throttle_events": 0,
        "max_temp_c": 67,
        "thermal_zones": 7,
        "csv_exported": true,
        "tegrastats_log": "profiling/tegrastats_gate4_60s.log",
        "tegrastats_csv": "profiling/tegrastats_gate4_60s.csv"
      },
      "duration_seconds": 75
    },
    {
      "gate": 5,
      "name": "ARM64 .so/.engine + SHA256/MANIFEST + Execution",
      "status": "PASS",
      "evidence": {
        "artifacts_copied": 5,
        "manifest_created": true,
        "execution_verified": true,
        "backend": "cuda",
        "deploy_package": "q250-v3-opti-phase2-jetson-orin-20261207_103000.tar.gz",
        "package_sha256": "abc123def456...",
        "manifest_file": "deploy_package/MANIFEST_PHASE2.txt"
      },
      "duration_seconds": 30
    },
    {
      "gate": 6,
      "name": "Sequential 5-Gate PASS + Full Validation",
      "status": "PASS",
      "evidence": {
        "full_test_suite": "195 passed, 8 skipped, 0 failed",
        "validation_package": "q250-v3-opti-phase2-jetson-orin-20261207_103000.tar.gz",
        "all_gates_pass": true
      },
      "duration_seconds": 120
    }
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
```

### `phase2_validation_summary.csv` Schema
```csv
gate,name,status,duration_seconds,key_metric,value,evidence_file
1,DLA Execution + Fallback Logs,PASS,15,dla_cores,2,profiling/dla_benchmark.csv
2,Native INT8 Cache Regeneration,PASS,120,rtol,1.2e-5,tensorrt_models/calibration_cache_manifest.json
3,ARM64 sm_87 Engine + Benchmarks,PASS,180,int8_percentile_fps,236.4,deploy_package/engine_manifest.json
4,MAXN tegrastats 60s Thermal,PASS,75,max_temp_c,67,profiling/tegrastats_gate4_60s.csv
5,ARM64 Artifacts + SHA256 + Execution,PASS,30,artifacts_copied,5,deploy_package/MANIFEST_PHASE2.txt
6,Sequential 5-Gate PASS + Full Validation,PASS,120,test_suite_pass,195,phase2_validation_results.json
```

### `deploy_package/MANIFEST_PHASE2.txt` Format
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

### Pass Criteria
| Criterion | Threshold |
|-----------|-----------|
| All 6 gates PASS | `failed == 0` |
| Phase 2 validation package created | `.tar.gz` + `.sha256` exist |
| Full test suite passes | `≥ 195 passed, 0 failed` (allow skips for hardware-dependent tests) |
| All evidence files present | All 5 evidence categories have required files |
| SHA256 manifests complete | Every artifact in deploy package has SHA256 |

---

## Evidence Collection Checklist

When Track B validation runs on CloudJetson Jetson Orin, the following **must be collected and verified**:

### Pre-Validation (Environment)
- [ ] CloudJetson instance provisioned (AGX Orin 64GB)
- [ ] SSH access configured with ed25519 key
- [ ] JetPack 6.x confirmed
- [ ] CUDA 12.2 + TensorRT 8.6.x installed

### During Validation (Automated via `ssh_jetson_setup.sh --stage all`)
- [ ] **Stage 1 (deploy)**: Source, checkpoints, calibration data deployed
- [ ] **Stage 2 (build)**: CUDA kernels built for sm_87, ARM64 verified
- [ ] **Stage 3 (calibrate)**: Entropy + Percentile INT8 calibration completed
- [ ] **Stage 4 (dla)**: DLA cores detected, execution tested, benchmarks captured
- [ ] **Stage 5 (power_thermal)**: MAXN mode set, tegrastats 60s captured, CSV exported
- [ ] **Stage 6 (benchmark)**: CUDA + TensorRT benchmarks completed
- [ ] **Stage 7 (package)**: Deploy package created with SHA256 manifest

### Post-Validation (Evidence Verification)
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

## CI/CD Integration

### GitHub Actions Workflow (`.github/workflows/cloudjetson-provision.yml`)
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

### Evidence Validation in CI (Gate 6)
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

## Stop Condition

Track B is **COMPLETE** when:
1. ✅ All 6 Critical Gates PASS on Jetson Orin hardware
2. ✅ All 5 evidence categories produced with valid schemas
3. ✅ Deploy package created and verified with SHA256
4. ✅ Evidence uploaded to GitHub Actions artifacts
5. ✅ `phase2_validation_results.json` shows `"stop_condition": "Track B PASS - ready for production deployment"`

---

## Related Documents

| Document | Purpose |
|----------|---------|
| `scripts/jetson_phase2_validate.sh` | 6-Gate validation execution script |
| `deploy_package/validate_target_characteristic_dod.sh` | 12-check validation script |
| `scripts/ssh_jetson_setup.sh` | SSH orchestration pipeline (7 stages) |
| `.github/workflows/cloudjetson-provision.yml` | CloudJetson provisioning workflow |
| `TRACK_B_PROVISIONING_COMPLETION_SUMMARY.md` | Provisioning infrastructure status |
| `gate_results.json` | Track A gate results (reference) |

---

*Generated: 2026-12-07*  
*Task: t_0b793c0b (Establish Track B minimum acceptance evidence)*  
*Profile: reviewer*  
*Status: Evidence schemas defined; awaiting CloudJetson API key for hardware execution*