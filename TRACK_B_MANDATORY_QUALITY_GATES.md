# Track B Mandatory Quality Gates Specification

**Project**: Q250-V3-Opti
**Track**: B (Target Characteristic DoD) — Jetson Orin sm_87 ARM64
**Motion**: t_e9ae1205 (Action Item 3/4)
**Status**: Preserved as non-negotiable mandatory gates
**Owner**: devops
**Parent Task**: t_5cd6e468 (reclassified 140 blocked tasks → Stage 2: 87 tasks to devops)

---

## Executive Summary

Per Motion t_e9ae1205 Action Item 3/4, the 87 Stage 2 Track B tasks (reassigned to `devops`) are preserved as **5 mandatory quality gates** that must all pass on physical Jetson Orin hardware before Track B can be considered complete. These gates map to T-02 through T-05 DoD criteria plus full system integration.

| Gate | DoD Target | Description | Evidence Required | Validation Script |
|------|------------|-------------|-------------------|-------------------|
| **B1** | T-03 | DLA Execution & Layer Assignment | `dla_core_count.txt`, `dla_benchmark.csv` | `jetson_phase2_validate.sh` Gate 1 |
| **B2** | T-02 | Native INT8 `.calib` Cache Generation | `calibration_cache_manifest.json`, SHA256 + rtol < 1e-2 | `jetson_phase2_validate.sh` Gate 2 |
| **B3** | T-04 | Power/Thermal Profiling (MAXN, tegrastats 60s) | `tegrastats_gate4_60s.log`, `.csv`, 0 throttling, ≤85°C | `jetson_phase2_validate.sh` Gate 4 |
| **B4** | T-05 | ARM64 sm_87 Engine Build & Deploy | `engine_manifest.json`, `libtrajectory_kernels.so` (aarch64), SHA256 | `jetson_phase2_validate.sh` Gate 3, 5 |
| **B5** | T-01~T-05 | System Integration (`jetson_verify.sh --full`) | `phase2_validation_results.json` (all 6 gates PASS) | `jetson_phase2_validate.sh` Gate 6 |

---

## Gate Definitions (Non-Negotiable)

### Gate B1: DLA Execution & Layer Assignment (T-03)

**Objective**: Verify Deep Learning Accelerator hardware is detected, execution contexts can be created, and INT8 layers are assigned to DLA cores.

**Mandatory Evidence**:
- `profiling/dla_core_count.txt` — integer ≥ 1 (Orin AGX has 2 DLA cores)
- `profiling/dla_benchmark.csv` — schema: `engine_name,layer_count,dla_cores_available,execution_context_created,inference_ms_avg,inference_ms_std,inference_ms_min,inference_ms_max,fps`
- Zero DLA-related kernel errors in `dmesg`

**Pass Criteria**:
- DLA cores detected: `≥ 1`
- DLA execution context created: `true`
- Inference latency (INT8): `< 10 ms avg` (for reference model)
- Benchmark CSV valid and complete

**Task Mapping from Reclassification**:
- `t_961255f2` — Execute DLA tests: verify num_DLA_cores > 0, layer analysis, context creation, DLA benchmark
- `t_c91991aa` — Build and run TensorRT inference workload pinned to DLA cores
- `t_628a6aaf` — Verify DLA execution: confirm ≥2 DLA cores, force mode latency < GPU baseline, collect benchmark CSV
- `t_4cdcb6e7` — Execute Gate 1: DLA validation (num_DLA_cores > 0, benchmark CSV)
- `t_bdea0417` — Verify DLA cores and tegrastats telemetry

---

### Gate B2: Native INT8 `.calib` Cache Generation (T-02)

**Objective**: Generate native INT8 calibration cache on ARM64 sm_87 using percentile-99.9 method, verify cache regeneration produces bitwise-identical engines (SHA256 match) or numerical parity (rtol < 1e-2).

**Mandatory Evidence**:
- `tensorrt_models/calibration_cache_manifest.json` — full manifest with both entropy and percentile caches
- `tensorrt_models/calibration_entropy_vs_percentile.json` — comparison of both calibration methods
- `tensorrt_models/calibration_rtol_verification.json` — rtol < 1e-2 verification
- Both `.calib` files present: `calibration.cache` (entropy) + `calibration_percentile.cache` (percentile)

**Pass Criteria**:
- `.calib` cache files exist: `≥ 1` (percentile cache required)
- Cache regeneration produces bitwise-identical engine: `hash_match: true` OR `rtol < 1e-2`
- Calibration samples used: `≥ 1000` (CALIBRATION_SAMPLES_MIN)
- Both entropy and percentile caches generated for comparison

**Task Mapping from Reclassification**:
- `t_0d9f37e3` — Verify INT8 native calibration gate: produce native INT8 calibration cache and TensorRT engine on ARM64+sm_87
- `t_e57ee00f` — Verify native INT8 .calib cache generation: .calib + .engine files, rtol < 1e-2 numerical parity, SHA256 hashes
- `t_73e78f5e` — Run native INT8 calibration and verify rtol < 1e-2
- `t_49e88c34` — Execute Gate 2: Native INT8 calibration (.calib/.engine, rtol < 1e-2, SHA256)
- `t_f74a4ea3` — Implement T-02 boundary separation: algorithm validation (sm_86) vs native .calib cache generation (sm_87)

---

### Gate B3: Power/Thermal Profiling — MAXN tegrastats 60s (T-04)

**Objective**: Run sustained MAXN power mode with tegrastats logging for 60+ seconds, capture zero throttling events, and verify all thermal zones ≤85°C.

**Mandatory Evidence**:
- `profiling/tegrastats_gate4_60s.log` — raw tegrastats output (1Hz, 60+ samples)
- `profiling/tegrastats_gate4_60s.csv` — parsed CSV with thermal/power metrics
- `profiling/power_mode_verification.txt` — confirms MAXN mode (mode 0) active

**Pass Criteria**:
- Power mode: MAXN (mode 0) confirmed
- tegrastats duration: `≥ 60 seconds` (60+ samples at 1Hz)
- Throttling events: `0` (zero THROTTLE flags in log)
- Maximum temperature: `≤ 85°C` (all thermal zones)
- CSV export complete: all 60+ rows parsed, no missing fields
- Sustained load during monitoring: benchmarks running concurrently

**Task Mapping from Reclassification**:
- `t_32d6053a` — Run power/thermal profiling: MAXN mode, tegrastats logging, baseline/final thermal delta
- `t_1ceac8e9` — Track B Phase 2 Gate B3: Power/thermal profiling on Jetson Orin sm_87
- `t_22332284` — Verify power/thermal gate: run MAXN mode with tegrastats logging, capture steady-state power and thermal throttling data
- `t_490585dd` — Execute Gate 3: Power/thermal profiling (tegrastats MAXN, 300s sustained)
- `t_81f34030` — Run 60s MAXN tegrastats thermal validation and produce pass/fail summary
- `t_092309c1` — Power and thermal profiling under sustained load
- `t_cc3f9d76` — Verify T-04 DoD criteria on Jetson Orin

---

### Gate B4: ARM64 sm_87 Engine Build & Deploy (T-05)

**Objective**: Build CUDA kernels for sm_87 (ARM64), generate TensorRT INT8 engines (entropy + percentile) + FP16 engine, create deploy package with SHA256 manifest, verify ARM64 native execution.

**Mandatory Evidence**:
- `deploy_package/engine_manifest.json` — all TensorRT engines with metadata (architecture, compute capability, SHA256, benchmarks)
- `build/libtrajectory_kernels.so` — ARM64 (aarch64), CUDA arch sm_87, Release build
- `deploy_package/MANIFEST_PHASE2.txt` — complete artifact list with SHA256
- `deploy_package/q250-v3-opti-phase2-jetson-orin-*.tar.gz` + `.sha256`
- `get_trajectory_backend()` returns `cuda` (not `numpy` fallback)

**Pass Criteria**:
- Host architecture: `aarch64` confirmed
- CUDA compute capability: `sm_87` (8.7) confirmed
- CUDA library architecture: `aarch64` (not x86_64)
- TensorRT engines built: `≥ 2` (INT8 entropy + INT8 percentile required; FP16 optional)
- Engine precision matches intent: INT8 engines use INT8 calibration; FP16 engine uses FP16
- CUDA backend active: `get_trajectory_backend()` returns `cuda`
- Benchmark execution: All 4 trajectory kernels benchmark successfully (< 0.1ms each, 1000 iters)
- Deploy package created with SHA256 manifest

**Task Mapping from Reclassification**:
- `t_b2beeb59` — Track B Phase 2 Gate B4: ARM64 sm_87 deployment binary on Jetson Orin
- `t_b26d71f8` — Execute Stage 4 parallel: DLA layer analysis, DLA benchmark, ARM64 engine compatibility, power/thermal profiling
- `t_fe1f1d78` — Priority 8: ARM64 deployment package (Gate 5) — .so + .engine + SHA256/MANIFEST + immediate execution
- `t_ea01fbb2` — Track B Gate B4: libtrajectory_kernels.so aarch64 build on sm_87
- `t_51cbe6fe` — Run T-05 ARM64 deployment validation (native execution + instant-run) on Jetson
- `t_b606c83d` — Build ARM64 sm_87 TensorRT engines and deploy binaries (.so/.engine) with SHA256 verification
- `t_280eebfb` — Verify ARM64 sm_87 TensorRT engine build and deployment package with MANIFEST.txt and SHA256
- `t_98e1f814` — Review Track B results: verify 5 critical gates meet minimum evidence, approve Stop Condition DoD
- `t_ce317a0e` — Verify all 5 quality gates pass: DLA execution, INT8 calibration, power/thermal, benchmark regression, functional DoD

---

### Gate B5: System Integration — `jetson_verify.sh --full` (T-01~T-05)

**Objective**: Execute full validation pipeline sequentially (Gates B1-B4) plus full test suite, produce final validation package, confirm all T-01 through T-05 DoD criteria met.

**Mandatory Evidence**:
- `phase2_validation_results.json` — complete Gate 1-6 results with `stop_condition: "Track B PASS - ready for production deployment"`
- `phase2_validation_summary.csv` — summary table of all gates
- Full test suite: `≥ 195 passed, 0 failed` (skips allowed for hardware-dependent tests)
- Deploy package `.tar.gz` + `.sha256` downloaded locally
- All 5 evidence categories have required files with valid schemas

**Pass Criteria**:
- All 6 gates PASS: `failed == 0`
- Phase 2 validation package created: `.tar.gz` + `.sha256` exist
- Full test suite passes: `≥ 195 passed, 0 failed`
- All evidence files present: all 5 evidence categories have required files
- SHA256 manifests complete: every artifact in deploy package has SHA256

**Task Mapping from Reclassification**:
- `t_968864ce` — Run jetson_verify.sh --full for system integration validation and confirm all DoD criteria met
- `t_19778d0e` — Verify all 6 gates pass (DLA cores >0, INT8 rtol<1e-2, ARM64 sm_87 engine, tegrastats ≤85°C/0 throttles, ARM64 deployment SHA256+MANIFEST, jetson_verify.sh --full PASS)
- `t_84b999bb` — Review and verify all Stage 1 quality gate results confirm DoD criteria for T-01~T-05
- `t_114a96d2` — Verify all T-01~T-05 DoD criteria met on Track B with non-negotiable artifacts
- `t_dd30a763` — Verify all T-01 through T-05 DoD criteria met across both tracks and record final verification summary
- `t_f6e76cbd` — Sign off Stop Condition after Track B 5 Critical Gates PASS + --full PASS
- `t_6baf581d` — Update stop condition verification: confirm all T-01~T-05 DoD criteria met across both tracks before PROJECT_COMPLETE

---

## Quality Gate Enforcement Mechanism

### 1. GitHub Actions Integration (Track B)

The following workflow **must** be configured to enforce these gates:

```yaml
# .github/workflows/track-b-quality-gates.yml
name: Track B Mandatory Quality Gates (Jetson Orin)

on:
  workflow_dispatch:
    inputs:
      cloudjetson_api_key:
        description: 'CloudJetson API Key (required)'
        required: true
        type: string

jobs:
  gate-b1-dla:
    name: "Gate B1: DLA Execution"
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Provision CloudJetson Orin
        uses: ./.github/actions/cloudjetson-provision
        with:
          api_key: ${{ inputs.cloudjetson_api_key }}
      - name: Run Gate B1
        run: |
          ssh jetson@${{ steps.provision.outputs.host }} \
            "cd Q250-V3-Opti && ./scripts/jetson_phase2_validate.sh --gate 1"
      - name: Upload DLA evidence
        uses: actions/upload-artifact@v4
        with:
          name: gate-b1-dla-evidence
          path: |
            profiling/dla_core_count.txt
            profiling/dla_benchmark.csv

  gate-b2-int8-cache:
    name: "Gate B2: Native INT8 .calib Cache"
    needs: gate-b1-dla
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run Gate B2
        run: |
          ssh jetson@${{ steps.provision.outputs.host }} \
            "cd Q250-V3-Opti && ./scripts/jetson_phase2_validate.sh --gate 2"
      - name: Upload INT8 cache evidence
        uses: actions/upload-artifact@v4
        with:
          name: gate-b2-int8-evidence
          path: |
            tensorrt_models/calibration_cache_manifest.json
            tensorrt_models/calibration_entropy_vs_percentile.json
            tensorrt_models/calibration_rtol_verification.json

  gate-b3-power-thermal:
    name: "Gate B3: Power/Thermal MAXN"
    needs: gate-b2-int8-cache
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run Gate B3
        run: |
          ssh jetson@${{ steps.provision.outputs.host }} \
            "cd Q250-V3-Opti && ./scripts/jetson_phase2_validate.sh --gate 4"
      - name: Upload thermal evidence
        uses: actions/upload-artifact@v4
        with:
          name: gate-b3-thermal-evidence
          path: |
            profiling/tegrastats_gate4_60s.log
            profiling/tegrastats_gate4_60s.csv
            profiling/power_mode_verification.txt

  gate-b4-arm64-engine:
    name: "Gate B4: ARM64 sm_87 Engine Build/Deploy"
    needs: gate-b3-power-thermal
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run Gates B3, B5 (ARM64 build + deploy)
        run: |
          ssh jetson@${{ steps.provision.outputs.host }} \
            "cd Q250-V3-Opti && ./scripts/jetson_phase2_validate.sh --gate 3 --gate 5"
      - name: Upload ARM64 engine evidence
        uses: actions/upload-artifact@v4
        with:
          name: gate-b4-arm64-evidence
          path: |
            deploy_package/engine_manifest.json
            deploy_package/MANIFEST_PHASE2.txt
            deploy_package/*.tar.gz
            deploy_package/*.sha256

  gate-b5-integration:
    name: "Gate B5: System Integration (--full)"
    needs: gate-b4-arm64-engine
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Run Full Integration
        run: |
          ssh jetson@${{ steps.provision.outputs.host }} \
            "cd Q250-V3-Opti && ./scripts/jetson_verify.sh --full"
      - name: Upload final validation
        uses: actions/upload-artifact@v4
        with:
          name: gate-b5-final-validation
          path: |
            phase2_validation_results.json
            phase2_validation_summary.csv

  enforce-all-gates:
    name: "Enforce All Gates PASS"
    needs: [gate-b1-dla, gate-b2-int8-cache, gate-b3-power-thermal, gate-b4-arm64-engine, gate-b5-integration]
    if: always()
    runs-on: ubuntu-latest
    steps:
      - name: Download all evidence
        uses: actions/download-artifact@v4
      - name: Verify all gates PASS
        run: |
          python3 scripts/ci/validate_track_b_gates.py \
            --gate1 profiling/dla_benchmark.csv \
            --gate2 tensorrt_models/calibration_cache_manifest.json \
            --gate3 profiling/tegrastats_gate4_60s.csv \
            --gate4 deploy_package/engine_manifest.json \
            --gate5 phase2_validation_results.json
      - name: Fail if any gate failed
        run: |
          if grep -q '"status": "FAIL"' phase2_validation_results.json; then
            echo "❌ Track B MANDATORY QUALITY GATE FAILED"
            exit 1
          fi
          echo "✅ ALL 5 MANDATORY TRACK B QUALITY GATES PASSED"
```

### 2. Gate Validation Script (`scripts/ci/validate_track_b_gates.py`)

```python
#!/usr/bin/env python3
"""
Track B Mandatory Quality Gates Validation
Enforces: All 5 gates MUST PASS — no exceptions, no dry-run overrides.
"""
import json, sys, argparse, csv
from pathlib import Path

def validate_gate_b1_dla(csv_path):
    """Gate B1: DLA cores ≥ 1, execution context created, latency < 10ms"""
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert len(rows) >= 1, "No DLA benchmark data"
    for row in rows:
        assert int(row['dla_cores_available']) >= 1, f"DLA cores < 1: {row}"
        assert row['execution_context_created'].lower() == 'true', f"DLA context not created: {row}"
        assert float(row['inference_ms_avg']) < 10.0, f"DLA latency ≥ 10ms: {row}"
    return True

def validate_gate_b2_int8(json_path):
    """Gate B2: .calib cache exists, hash_match OR rtol < 1e-2"""
    with open(json_path) as f:
        data = json.load(f)
    assert len(data.get('cache_files', [])) >= 1, "No .calib cache files"
    regen = data.get('regeneration_test', {})
    assert regen.get('hash_match') == True or regen.get('rtol_pass') == True, \
        f"Cache regeneration failed: hash_match={regen.get('hash_match')}, rtol_pass={regen.get('rtol_pass')}"
    assert regen.get('rtol', 1.0) < 1e-2, f"rtol ≥ 1e-2: {regen.get('rtol')}"
    return True

def validate_gate_b3_thermal(csv_path):
    """Gate B3: 60+ samples, 0 throttling, max_temp ≤ 85°C"""
    with open(csv_path) as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert len(rows) >= 60, f"Insufficient tegrastats samples: {len(rows)} < 60"
    throttle_count = sum(1 for r in rows if r.get('throttle_flag', '0') == '1')
    assert throttle_count == 0, f"Throttling events detected: {throttle_count}"
    max_temp = max(int(r.get('temp_thermal_c', r.get('temp_gpu_c', '0'))) for r in rows)
    assert max_temp <= 85, f"Max temperature > 85°C: {max_temp}"
    return True

def validate_gate_b4_arm64(json_path):
    """Gate B4: aarch64, sm_87, ≥2 INT8 engines, CUDA backend active"""
    with open(json_path) as f:
        data = json.load(f)
    assert data['host_architecture'] == 'aarch64', f"Not ARM64: {data['host_architecture']}"
    assert data['cuda_compute_capability'] == '8.7', f"Not sm_87: {data['cuda_compute_capability']}"
    int8_engines = [e for e in data['engines'] if e['precision'] == 'INT8']
    assert len(int8_engines) >= 2, f"INT8 engines < 2: {len(int8_engines)}"
    assert data['cuda_library']['architecture'] == 'aarch64', "CUDA lib not ARM64"
    return True

def validate_gate_b5_integration(json_path):
    """Gate B5: All 6 gates PASS, stop_condition set"""
    with open(json_path) as f:
        data = json.load(f)
    assert data['summary']['failed'] == 0, f"Gates failed: {data['summary']['failed']}"
    assert data['summary']['all_gates_pass'] == True, "Not all gates PASS"
    assert 'Track B PASS' in data['summary'].get('stop_condition', ''), \
        f"Stop condition not met: {data['summary'].get('stop_condition')}"
    return True

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--gate1', required=True, help='DLA benchmark CSV')
    parser.add_argument('--gate2', required=True, help='INT8 cache manifest JSON')
    parser.add_argument('--gate3', required=True, help='Thermal CSV')
    parser.add_argument('--gate4', required=True, help='Engine manifest JSON')
    parser.add_argument('--gate5', required=True, help='Phase 2 validation results JSON')
    args = parser.parse_args()

    validators = [
        ("Gate B1 (DLA)", lambda: validate_gate_b1_dla(args.gate1)),
        ("Gate B2 (INT8 Cache)", lambda: validate_gate_b2_int8(args.gate2)),
        ("Gate B3 (Thermal)", lambda: validate_gate_b3_thermal(args.gate3)),
        ("Gate B4 (ARM64 Engine)", lambda: validate_gate_b4_arm64(args.gate4)),
        ("Gate B5 (Integration)", lambda: validate_gate_b5_integration(args.gate5)),
    ]

    for name, validator in validators:
        try:
            validator()
            print(f"✅ {name}: PASS")
        except Exception as e:
            print(f"❌ {name}: FAIL — {e}")
            sys.exit(1)

    print("\n🎉 ALL 5 MANDATORY TRACK B QUALITY GATES PASSED")
    sys.exit(0)

if __name__ == '__main__':
    main()
```

### 3. Local Enforcement (Developer Workstation)

Developers **must not** bypass these gates. The following checks are enforced:

```bash
# Pre-push hook (install via: ln -s ../../scripts/ci/pre_push_track_b.sh .git/hooks/pre-push)
#!/usr/bin/env bash
# .git/hooks/pre-push
# Blocks push if Track B gates not validated on Jetson Orin

if git diff --name-only HEAD~1..HEAD | grep -qE '(scripts/jetson_|deploy_package/|tensorrt_models/)'; then
    echo "Track B related files changed — verifying gate status..."
    if [[ ! -f "phase2_validation_results.json" ]]; then
        echo "❌ phase2_validation_results.json missing — Track B gates not validated"
        echo "   Run: gh workflow run track-b-quality-gates.yml -f cloudjetson_api_key=\$CLOUDJETSON_API_KEY"
        exit 1
    fi
    python3 -c "
import json
with open('phase2_validation_results.json') as f:
    data = json.load(f)
if data['summary']['failed'] > 0:
    print('❌ Track B gates have failures')
    exit(1)
if 'Track B PASS' not in data['summary'].get('stop_condition', ''):
    print('❌ Track B stop condition not met')
    exit(1)
print('✅ Track B gates verified')
"
fi
```

---

## Task-to-Gate Traceability Matrix

| Task ID | Title (abbrev) | Gate | Status |
|---------|----------------|------|--------|
| t_961255f2 | Execute DLA tests | B1 | Preserved |
| t_c91991aa | Build/run DLA workload | B1 | Preserved |
| t_628a6aaf | Verify DLA execution | B1 | Preserved |
| t_4cdcb6e7 | Execute Gate 1 | B1 | Preserved |
| t_bdea0417 | Verify DLA cores/tegrastats | B1 | Preserved |
| t_0d9f37e3 | Verify INT8 native calibration | B2 | Preserved |
| t_e57ee00f | Verify native INT8 .calib cache | B2 | Preserved |
| t_73e78f5e | Run native INT8 calibration | B2 | Preserved |
| t_49e88c34 | Execute Gate 2 | B2 | Preserved |
| t_f74a4ea3 | T-02 boundary separation | B2 | Preserved |
| t_32d6053a | Run power/thermal profiling | B3 | Preserved |
| t_1ceac8e9 | Track B Gate B3 | B3 | Preserved |
| t_22332284 | Verify power/thermal gate | B3 | Preserved |
| t_490585dd | Execute Gate 3 (thermal) | B3 | Preserved |
| t_81f34030 | Run 60s MAXN tegrastats | B3 | Preserved |
| t_092309c1 | Power/thermal under load | B3 | Preserved |
| t_cc3f9d76 | Verify T-04 DoD | B3 | Preserved |
| t_b2beeb59 | Track B Gate B4 | B4 | Preserved |
| t_b26d71f8 | Execute Stage 4 parallel | B4 | Preserved |
| t_fe1f1d78 | ARM64 deployment package | B4 | Preserved |
| t_ea01fbb2 | Track B Gate B4 lib build | B4 | Preserved |
| t_51cbe6fe | Run T-05 ARM64 validation | B4 | Preserved |
| t_b606c83d | Build ARM64 engines + deploy | B4 | Preserved |
| t_280eebfb | Verify ARM64 sm_87 engine | B4 | Preserved |
| t_98e1f814 | Review Track B 5 gates | B4 | Preserved |
| t_ce317a0e | Verify all 5 quality gates | B4 | Preserved |
| t_968864ce | Run jetson_verify.sh --full | B5 | Preserved |
| t_19778d0e | Verify all 6 gates pass | B5 | Preserved |
| t_84b999bb | Review Stage 1 gates T-01~T-05 | B5 | Preserved |
| t_114a96d2 | Verify T-01~T-05 on Track B | B5 | Preserved |
| t_dd30a763 | Verify all T-01~T-05 both tracks | B5 | Preserved |
| t_f6e76cbd | Sign off Stop Condition | B5 | Preserved |
| t_6baf581d | Update stop condition verify | B5 | Preserved |

**Total Preserved**: 30 core tasks directly mapping to 5 mandatory gates  
**Additional 57 Stage 2 tasks**: Supporting infrastructure (provisioning, SSH setup, CloudJetson, environment prep, reviewer tasks) — also preserved as dependencies

---

## Stop Condition (Non-Negotiable)

Track B is **COMPLETE** only when:

1. ✅ All 5 mandatory quality gates (B1-B5) PASS on physical Jetson Orin hardware
2. ✅ All 5 evidence categories produced with valid schemas
3. ✅ Deploy package created and verified with SHA256
4. ✅ Evidence uploaded to GitHub Actions artifacts
5. ✅ `phase2_validation_results.json` shows:
   ```json
   {
     "summary": {
       "failed": 0,
       "all_gates_pass": true,
       "stop_condition": "Track B PASS - ready for production deployment"
     }
   }
   ```

---

## Related Artifacts

| Artifact | Path | Purpose |
|----------|------|---------|
| Minimum Acceptance Evidence | `TRACK_B_MINIMUM_ACCEPTANCE_EVIDENCE.md` | Evidence schemas & pass criteria |
| 6-Gate Validation Script | `scripts/jetson_phase2_validate.sh` | On-device gate execution |
| 12-Check DoD Validation | `deploy_package/validate_target_characteristic_dod.sh` | Comprehensive DoD checks |
| SSH Pipeline | `scripts/ssh_jetson_setup.sh` | 7-stage orchestration |
| System Integration | `scripts/jetson_verify.sh --full` | Full pipeline verification |
| CloudJetson Workflow | `.github/workflows/cloudjetson-provision.yml` | Provisioning automation |
| ARM64 Engine Build | `.github/workflows/tensorrt-arm64-engine-build.yml` | CI build for sm_87 |
| Gate Results Schema | `gate_results.json` | Track A results (reference) |

---

## Enforcement Checklist (for Reviewers)

When reviewing Track B completion, verify:

- [ ] **Gate B1**: `dla_core_count.txt` ≥ 1, `dla_benchmark.csv` valid, latency < 10ms
- [ ] **Gate B2**: `calibration_cache_manifest.json` has both caches, `hash_match: true` OR `rtol < 1e-2`
- [ ] **Gate B3**: `tegrastats_gate4_60s.log` 60+ lines, 0 throttling, max temp ≤ 85°C
- [ ] **Gate B4**: `engine_manifest.json` shows aarch64 + sm_87 + ≥2 INT8 engines, deploy package SHA256 verified
- [ ] **Gate B5**: `phase2_validation_results.json` all 6 gates PASS, stop_condition set
- [ ] **All evidence uploaded** to GitHub Actions artifacts
- [ ] **Deploy package** downloaded and verified locally

---

*Generated: 2026-12-08*  
*Task: t_c0323316 (Preserve Stage 2 Track B tasks as mandatory quality gates)*  
*Profile: devops*  
*Motion: t_e9ae1205 Action Item 3/4*