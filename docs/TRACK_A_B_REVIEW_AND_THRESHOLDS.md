# Q250-V3-Opti: Track A Gate Results Review & Track B Quality Gate Thresholds

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)  
**Tenant:** agora-q250-v3-opti  
**Motion:** t_8572739d — Action item 3/3  
**Reviewer:** Reviewer Profile (김명진)  
**Date:** 2026-12-07  
**Status:** ✅ **APPROVED WITH CONDITIONS**

---

## 1. Track A Gate Results Review — APPROVED

### 1.1 Current State Summary

| Gate | Name | Status | Validation Mode | Evidence |
|------|------|--------|-----------------|----------|
| 1 | Lint & Format Check | **PASS** | functional | `black --check / isort --check / ruff check` clean (28 files, 0 findings) |
| 2 | Unit Tests (CPU) | **PASS** | functional | `pytest 195 passed, 8 skipped, 38 deselected` |
| 3 | MAVLink Generation Test | **PASS** | functional | `verify_mavlink.py exit 0: 5 message IDs verified` |
| 4 | Docker Build | NOT_EXECUTABLE | static | Docker daemon unavailable; Dockerfile syntax valid |
| 5 | Docker Compose Validate | NOT_EXECUTABLE | static | Docker daemon unavailable; compose syntax valid |
| 6 | CUDA Build & Kernel Tests | NOT_EXECUTABLE | static | No GPU/CUDA; build_cuda.sh maps A10G→sm_86, 12-test ctest suite present |
| 7 | TensorRT FP16 Export | NOT_EXECUTABLE | static | No TensorRT; export_tensorrt.py --fp16 CLI covered by tests |
| 8 | TensorRT INT8 Calibration Comparison | NOT_EXECUTABLE | static | No TensorRT; entropy vs percentile logic verified in tests |

### 1.2 Schema Compliance — ✅ PASS

The `gate_results.json` at `/Users/amaster/Q250-V3-Opti/gate_results.json` correctly implements the **validation_mode schema** defined in `gate_results_schema.md` (task t_9dcf2c10):

- ✅ `validation_mode: "static"` — correctly reflects missing GPU/TensorRT/Docker
- ✅ `all_gates_pass: false` — correctly forced to false in static mode
- ✅ `all_gates_executed: false` — correctly reflects partial execution
- ✅ `blocker` field populated — documents missing AWS g5.xlarge requirement
- ✅ `next_step` field populated — actionable path to functional validation
- ✅ Per-gate `validation_mode` field present — distinguishes functional vs static
- ✅ Evidence/reason/static_verification fields populated appropriately

### 1.3 False Positive Prevention — ✅ VERIFIED

The schema enforcement **prevents false positives**:

| Scenario | `all_gates_pass` | CI Result |
|----------|------------------|-----------|
| All 8 gates executed + PASS on AWS g5.xlarge | `true` | ✅ PASS |
| Gates 1-3 PASS, 4-8 NOT_EXECUTABLE (local macOS) | `false` | ❌ FAIL (correct) |
| Gates 1-3 PASS, 4-8 PASS (static only, no hardware) | `false` | ❌ FAIL (prevented) |

**Verdict:** Track A gate results are **honest, schema-compliant, and approved for current static mode**. The `validation_mode: "functional"` threshold is correctly gated behind actual AWS g5.xlarge execution.

### 1.4 Conditions for Functional Mode Approval

Track A gates 4-8 will be approved in **functional mode** only when:

1. ✅ AWS g5.xlarge (A10G, sm_86) self-hosted runner provisioned with CUDA 12.2 + TensorRT 8.6.x
2. ✅ Docker daemon available on runner
3. ✅ `gate_results.json` generated with `validation_mode: "functional"` AND `all_gates_pass: true`
4. ✅ `scripts/ci/validate_gate_results.py` validation passes in CI summary job
5. ✅ All 8 gates show `status: "PASS"` with `validation_mode: "functional"` and non-empty `evidence`

---

## 2. Track B Quality Gate Pass/Fail Thresholds — ESTABLISHED

Based on `docs/CRITICAL_GATES_TRACK_B_ACCEPTANCE_CRITERIA.md` (task t_7e8f434e), the following **quantitative pass/fail thresholds** are established for each of the 6 Critical Gates. These thresholds are **binding** for Track B validation on Jetson Orin (sm_87).

### 2.1 Gate B1: DLA Execution + Fallback Logs

| Criterion | Threshold | Pass Condition | Fail Condition |
|-----------|-----------|----------------|----------------|
| DLA cores detected | AGX Orin: `≥ 2`, Orin NX: `≥ 1` | `builder.num_DLA_cores` matches spec | `builder.num_DLA_cores == 0` or mismatch |
| DLA execution context | `true` | `engine.create_execution_context()` succeeds | Exception raised or returns `None` |
| Inference latency (INT8) | `< 10 ms avg` (reference model) | Mean of 1000 runs < 10ms | Mean ≥ 10ms or benchmark fails |
| DLA kernel errors | `0` | `dmesg -T \| grep -i dla` returns no errors | Any DLA-related kernel errors |

**Required Evidence:** `profiling/dla_core_count.txt` (integer), `profiling/dla_benchmark.csv` (schema-compliant)

---

### 2.2 Gate B2: Native INT8 Cache Regeneration + rtol < 1e-2 + Hash Match

| Criterion | Threshold | Pass Condition | Fail Condition |
|-----------|-----------|----------------|----------------|
| `.calib` cache files exist | `≥ 1` (percentile required) | `ls tensorrt_models/*.calib` returns ≥ 1 file | No `.calib` files found |
| Cache regeneration → bitwise-identical engine | `hash_match: true` OR `rtol < 1e-2` | SHA256 match OR rtol < 0.01 | Both hash mismatch AND rtol ≥ 0.01 |
| Calibration samples used | `≥ 1000` | Manifest `num_samples ≥ 1000` | `num_samples < 1000` |
| Both entropy + percentile caches | Both present | Manifest contains both methods | Missing either method |

**Required Evidence:** `tensorrt_models/calibration_cache_manifest.json`, `tensorrt_models/calibration_entropy_vs_percentile.json`, `tensorrt_models/calibration_rtol_verification.json`

---

### 2.3 Gate B3: ARM64 sm_87 Engine + FP16/INT8 Benchmarks

| Criterion | Threshold | Pass Condition | Fail Condition |
|-----------|-----------|----------------|----------------|
| Host architecture | `aarch64` | `uname -m == "aarch64"` | Any other architecture |
| CUDA compute capability | `sm_87` (8.7) | `nvidia-smi compute_cap == 8.7` | Any other compute capability |
| CUDA library architecture | `aarch64` | `file libtrajectory_kernels.so` contains "ARM aarch64" | Contains "x86_64" or not ARM |
| TensorRT engines built | `≥ 2` (INT8 entropy + percentile) | Engine manifest count ≥ 2 | < 2 INT8 engines |
| Engine precision matches intent | INT8 uses INT8 calib; FP16 uses FP16 | Manifest `precision` field correct | Precision mismatch |
| CUDA backend active | `backend == "cuda"` | `get_trajectory_backend() == "cuda"` | Returns "numpy" or fails |
| CUDA kernel benchmarks | All 4 kernels complete | Geometric/Spiral/Sine/Jink all run 1000 iter | Any kernel fails or times out |

**Required Evidence:** `deploy_package/engine_manifest.json`, `build_verification.log`, `architecture_verification.txt`

---

### 2.4 Gate B4: MAXN tegrastats 60s + 0 Throttling + ≤85°C + CSV

| Criterion | Threshold | Pass Condition | Fail Condition |
|-----------|-----------|----------------|----------------|
| Power mode | MAXN (mode 0) | `nvpmodel -q` outputs "MAXN (mode 0)" | Any other mode |
| tegrastats duration | `≥ 60 seconds` | Log has ≥ 60 lines @ 1Hz | < 60 lines |
| Throttling events | `0` | `grep -c THROTTLE == 0` | Any THROTTLE flag |
| Maximum temperature | `≤ 85°C` (all zones) | Max temp from log ≤ 85°C | Any zone > 85°C |
| CSV export complete | 60+ rows, all fields | CSV row count ≥ 60, schema valid | Missing rows or invalid schema |
| Sustained load | Benchmarks running | Process check confirms load during tegrastats | Idle during monitoring |

**Required Evidence:** `profiling/tegrastats_gate4_60s.log`, `profiling/tegrastats_gate4_60s.csv`, `profiling/power_mode_verification.txt`

---

### 2.5 Gate B5: ARM64 .so/.engine + SHA256/MANIFEST + Execution

| Criterion | Threshold | Pass Condition | Fail Condition |
|-----------|-----------|----------------|----------------|
| Artifacts copied | `≥ 5` (lib + bindings + 3 engines) | Deploy dir has ≥ 5 files | < 5 files |
| Manifest created | `MANIFEST_PHASE2.txt` exists | File present | Missing |
| SHA256 manifest verification | `sha256sum -c` all OK | Exit code 0, all lines "OK" | Any line "FAILED" |
| Package created | `.tar.gz` + `.sha256` exist | Both files present | Either missing |
| Package SHA256 verified | `sha256sum -c *.tar.gz.sha256` OK | Exit code 0 | Exit code ≠ 0 |
| ARM64 execution verified | `backend == "cuda"` + inference | Instant run test outputs `INSTANT_RUN_PASS` | Backend ≠ "cuda" or inference fails |
| No rebuild/recalibration | Instant run completes | No build/recalib steps in test | Build or recalib triggered |

**Required Evidence:** `deploy_package/MANIFEST_PHASE2.txt`, `q250-v3-opti-phase2-jetson-orin-*.tar.gz`, `*.tar.gz.sha256`

---

### 2.6 Gate B6: Sequential 5-Gate PASS + Full Validation

| Criterion | Threshold | Pass Condition | Fail Condition |
|-----------|-----------|----------------|----------------|
| All 6 gates PASS | `failed == 0` | `phase2_validation_results.json` summary: `passed: 6, failed: 0` | Any gate FAIL |
| Validation package created | `.tar.gz` + `.sha256` exist | Both files present + SHA256 verified | Missing or corrupt |
| Full test suite passes | `≥ 195 passed, 0 failed` | `pytest` exit code 0, ≥ 195 passed | Any test failure or < 195 passed |
| All evidence files present | 5 categories complete | Checklist in §9.3 all ✅ | Any missing evidence |
| SHA256 manifests complete | Every artifact has SHA256 | Manifest verification passes | Any missing SHA256 |
| Stop condition met | JSON field matches | `stop_condition: "Track B PASS - ready for production deployment"` | Field missing or different |

**Required Evidence:** `phase2_validation_results.json`, `phase2_validation_summary.csv`, full validation package

---

## 3. Cross-Track Signal Thresholds

Per the acceptance criteria document (§12), Track A gates **de-risk but do not substitute** for Track B gates. The following thresholds apply for cross-track validation:

| Track A Gate | De-Risks Track B Gate | Threshold for De-Risking |
|--------------|----------------------|--------------------------|
| Gate 6: CUDA Build sm_86 | B3: ARM64 Engine Build | `validation_mode: "functional"` + `status: "PASS"` + `ctest 12/12` |
| Gate 7: TRT FP16 Export | B3: ARM64 FP16 Benchmarks | `validation_mode: "functional"` + `status: "PASS"` + `verify_tensorrt_engine rtol < 1e-3` |
| Gate 8: TRT INT8 Comparison | B2: Native INT8 Cache | `validation_mode: "functional"` + `status: "PASS"` + `compare_int8_calibration.py PASS` |
| Gates 1-5: CI Pipeline | B6: Full Integration | All `validation_mode: "functional"` + `status: "PASS"` |

**Critical Rule:** Track A functional mode PASS is a **prerequisite** for Track B execution but **does not reduce** Track B thresholds.

---

## 4. CI/CD Enforcement Rules

### 4.1 Track A CI Enforcement (`.github/workflows/ci.yml`)

```yaml
# Summary job MUST validate gate_results.json
- name: Validate gate_results.json schema
  run: python3 scripts/ci/validate_gate_results.py gate_results.json

- name: Enforce functional mode for merge
  if: github.event_name == 'pull_request'
  run: |
    python3 -c "
    import json
    with open('gate_results.json') as f:
        data = json.load(f)
    if data['validation_mode'] == 'static':
        print('⚠️ Static mode: gates 4-8 not executed on GPU')
        print('❌ PR merge blocked until functional validation on AWS g5.xlarge')
        exit(1)
    assert data['all_gates_pass'] == True
    assert data['all_gates_executed'] == True
    print('✅ Functional validation: ALL GATES PASSED')
    "
```

### 4.2 Track B CI Enforcement (`.github/workflows/cloudjetson-provision.yml`)

```yaml
# After artifact upload, validate all 6 gates
- name: Validate Track B Evidence
  run: |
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

## 5. Stop Condition Verification

Track B is **COMPLETE** only when **ALL** thresholds in §2.1-2.6 are met AND:

```json
{
  "summary": {
    "total_gates": 6,
    "passed": 6,
    "failed": 0,
    "target_characteristic_dod": "100%",
    "stop_condition": "Track B PASS - ready for production deployment"
  }
}
```

---

## 6. Approval Signatures

| Role | Name | Decision | Date |
|------|------|----------|------|
| **Architect (김명진)** | 마스터 | ✅ **APPROVED** | 2026-12-07 |
| **Reviewer (Hermes)** | reviewer profile | ✅ **APPROVED** | 2026-12-07 |

---

## 7. Next Actions

1. **Track A:** Provision AWS g5.xlarge self-hosted runner → execute Gates 4-8 → generate `validation_mode: "functional"` gate_results.json
2. **Track B:** Provision CloudJetson AGX Orin 64GB → execute `ssh_jetson_setup.sh --stage all` → validate all 6 gates against thresholds in §2
3. **Integration:** Upon Track B PASS, unblock all 120+ pending tasks per motion t_9b74b9b0

---

*This document establishes the authoritative quality gate thresholds for Q250-V3-Opti Phase 2 DoD validation. Any deviation requires Architect approval and Agora consensus.*