# gate_results.json Schema Specification

**Version:** 1.1.0  
**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)  
**Tenant:** agora-q250-v3-opti  
**Last Updated:** 2026-12-08

---

## Overview

The `gate_results.json` artifact is the canonical quality gate report for the Q250-V3-Opti project. It implements the **Two-Track validation strategy**:

- **Track A (Functional DoD ~80%)**: AWS g5.xlarge (A10G, sm_86) — 8 Quality Gates
- **Track B (Target Characteristic DoD ~20%)**: Jetson Orin (sm_87) — 6 Critical Gates

The schema enforces **validation_mode tracking** to prevent false positives and ensure honest reporting.

---

## Schema Definition (v1.1.0)

### Root Object

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `phase` | integer (1\|2) | Yes | Validation phase: 1=Track A, 2=Track B |
| `schema_version` | string | Yes | Semantic version (e.g., "1.1.0") |
| `validation_mode` | enum | Yes | Mode: `functional` \| `target` \| `dry_run` \| `static` |
| `generated_at` | ISO8601 datetime | Yes | UTC timestamp of generation |
| `execution_host` | object | Yes | Host capability snapshot |
| `gates_executed_locally` | array[int] | Yes | Gate numbers that executed on current host |
| `gates_requires_docker_daemon` | array[int] | Yes | Gates needing Docker (Track A: 4,5) |
| `gates_requires_aws_g5` | array[int] | Yes | Gates needing AWS g5.xlarge (Track A: 6,7,8) |
| `gates_requires_jetson_orin` | array[int] | Yes | Gates needing Jetson Orin (Track B: 1-6) |
| `all_gates_executed` | boolean | Yes | True only if all gates ran on required hardware |
| `all_gates_pass` | boolean | Yes | True only if all gates PASS in functional/target mode |
| `target` | string | Yes | Human-readable target description |
| `cuda_arch` | string | Yes | CUDA compute capability: "86" or "87" |
| `gates` | array[object] | Yes | Per-gate results (5-8 items) |
| `blocker` | string/null | Yes | Blocker message for non-functional modes |
| `next_step` | string | Yes | Actionable next step |
| `track_a_enforcement` | object | Phase 1 only | 9 Track A enforcement checks |
| `int8_comparison` | object | Phase 1 only | 3 INT8 calibration comparison checks |
| `track_b_critical` | object | Phase 2 only | 6 Track B critical gate checks |

### Validation Modes

| Mode | Phase | Description | `all_gates_pass` | `all_gates_executed` | CI Pass? |
|------|-------|-------------|------------------|---------------------|----------|
| `functional` | 1 | Track A: Full hardware execution on AWS g5.xlarge (sm_86) | Must be `true` | Must be `true` | ✅ Yes |
| `target` | 2 | Track B: Full hardware execution on Jetson Orin (sm_87) | Must be `true` | Must be `true` | ✅ Yes |
| `dry_run` | 1\|2 | Simulation: shows what WOULD run without execution | Must be `false` | Must be `false` | ❌ No |
| `static` | 1 | Legacy: config/code verification only, no hardware | Must be `false` | Must be `false` | ❌ No |

### Execution Host Object

```json
{
  "platform": "darwin|linux",
  "docker_available": true,
  "nvidia_gpu_available": true,
  "cuda_toolkit_available": true,
  "tensorrt_available": true
}
```

### Gate Object (Track A: 8 gates, Track B: 5 gates)

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `gate` | integer (1-8) | Yes | Gate number |
| `name` | string | Yes | Gate name |
| `status` | enum | Yes | `PASS` \| `FAIL` \| `NOT_EXECUTABLE` \| `dry_run_validated` |
| `validation_mode` | enum | Yes | Must match root `validation_mode` (except static mode gates 1-3) |
| `evidence` | string | Conditional | Required for `PASS` in functional/target; required for `dry_run_validated` |
| `reason` | string | Conditional | Required for `NOT_EXECUTABLE` |
| `static_verification` | string | Conditional | Required for `static` mode |
| `execution_host` | string | Yes | Host label (e.g., "aws-g5.xlarge-self-hosted") |
| `duration_seconds` | number | Yes | > 0 for executed gates, 0 for dry_run/static |

#### Status Rules by Validation Mode

| validation_mode | Allowed status values | Evidence required? |
|-----------------|----------------------|-------------------|
| `functional` | `PASS` only | Yes, substantive |
| `target` | `PASS` only | Yes, substantive |
| `dry_run` | `dry_run_validated` only | Yes, must start with `[DRY RUN]` |
| `static` | `PASS` (gates 1-3), `NOT_EXECUTABLE` (gates 4-8) | `static_verification` for NOT_EXECUTABLE |

### Enforcement Check Object (Track A & B & INT8)

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `status` | enum | Yes | `PASS` \| `FAIL` \| `NOT_EXECUTABLE` \| `CONFIG_VERIFIED_NOT_EXECUTED` \| `dry_run_validated` |
| `validation_mode` | enum | Yes | Must match root `validation_mode` |
| `evidence` | string | Conditional | Required for `PASS` in functional/target; required for `dry_run_validated` |
| `reason` | string | Conditional | Required for `NOT_EXECUTABLE` |
| `static_verification` | string | Conditional | Required for `static` mode and `CONFIG_VERIFIED_NOT_EXECUTED` |
| `execution_host` | string | Yes | Host label |

---

## Track A: Phase 1 - 8 Quality Gates (AWS g5.xlarge, sm_86)

| Gate | Name | Requirements |
|------|------|--------------|
| 1 | Lint & Format Check | black, isort, ruff clean on all source dirs |
| 2 | Unit Tests (CPU) | pytest ≥ 195 passed, GPU tests properly skipped |
| 3 | MAVLink Generation Test | verify_mavlink.py: 5 message IDs + 10 C++/Python classes |
| 4 | Docker Build | Multi-stage nvidia/cuda:12.1.1 build succeeds |
| 5 | Docker Compose Validate | docker-compose.yml validates with 5 required services |
| 6 | CUDA Build & Kernel Tests | build_cuda.sh Release (sm_86), libtrajectory_kernels.so, ctest 12/12 |
| 7 | TensorRT FP16 Export & Validation | export_tensorrt.py --fp16, rtol < 1e-3 vs ONNX |
| 8 | TensorRT INT8 Calibration Comparison | Entropy vs Percentile 99.9%, accuracy comparison, cache roundtrip |

### Track A Enforcement Checks (9 checks)

1. `gpu_detection` — A10G, sm_86 confirmed via nvidia-smi
2. `cuda_toolkit` — CUDA 12.2 confirmed via nvcc
3. `kernel_build` — Release build, sm_86, library created
4. `backend_load` — get_trajectory_backend() == "cuda"
5. `ctest` — 12 kernel tests pass
6. `tensorrt_int8_entropy_percentile` — Both entropy + percentile engines built
7. `algorithm_comparison_percentile_ge_entropy` — Percentile ≥ Entropy accuracy
8. `tensorrt_version_pin_8_6_x` — TensorRT 8.6.x pinned
9. `symbol_integrity` — 5 launch_* symbols match bindings

### INT8 Comparison Checks (3 checks)

1. `entropy_calibration` — EntropyCalibrator (IInt8EntropyCalibrator2) engine built
2. `percentile_99_9_calibration` — PercentileCalibrator (IInt8MinMaxCalibrator @ 99.9th) engine built
3. `calibration_cache_roundtrip` — Cache save/load verified, bitwise deterministic

---

## Track B: Phase 2 - 6 Critical Gates (Jetson Orin, sm_87)

| Gate | Name | Requirements |
|------|------|--------------|
| 1 | DLA Execution Validation | 2 DLA cores detected, context created, INT8 latency < 10ms, 0 DLA errors |
| 2 | Native INT8 Calibration Cache | .calib files generated, regeneration hash_match OR rtol < 1e-2, samples ≥ 1000 |
| 3 | ARM64 sm_87 TensorRT Engine | aarch64 arch, sm_87 confirmed, libtrajectory_kernels.so ARM64, 2+ INT8 engines, backend="cuda" |
| 4 | Power/Thermal Profiling (MAXN) | MAXN mode, 60s tegrastats, 0 throttling, max temp ≤ 85°C, valid CSV |
| 5 | System Integration (E2E) | All 5 gates sequential PASS, full validation package, pytest ≥ 195 passed |

### Track B Critical Checks (5 checks)

1. `dla_execution` — DLA cores, benchmark, error-free
2. `native_int8_calibration` — Cache regeneration, both methods, rtol/hash
3. `arm64_sm87_engine` — Architecture, compute capability, engines, backend
4. `power_thermal_profiling` — tegrastats 60s, throttling, temperature, CSV
5. `system_integration` — Full pipeline, all gates PASS, evidence complete

---

## False-Positive Prevention Rules

The schema enforces the following rules to prevent false positives:

### 1. Mode Consistency
- In `functional` mode: ALL gates must have `validation_mode: "functional"` and `status: "PASS"`
- In `target` mode: ALL gates must have `validation_mode: "target"` and `status: "PASS"`
- In `dry_run` mode: ALL gates must have `validation_mode: "dry_run"` and `status: "dry_run_validated"`
- In `static` mode: Gates 1-3 `functional`/`PASS`, Gates 4-8 `static`/`NOT_EXECUTABLE`

### 2. Evidence Requirements
- `PASS` in `functional`/`target` → non-empty `evidence` (substantive, not placeholder)
- `dry_run_validated` → `evidence` must start with `[DRY RUN]`
- `NOT_EXECUTABLE` → non-empty `reason`
- `static` mode → `static_verification` required for NOT_EXECUTABLE

### 3. Execution Verification
- `functional`/`target` mode: `all_gates_executed: true` AND `all_gates_pass: true`
- `dry_run`/`static` mode: `all_gates_executed: false` AND `all_gates_pass: false`
- `PASS` gates in `functional`/`target`: `duration_seconds > 0`
- No `NOT_EXECUTABLE` allowed in `functional`/`target` mode
- No `[DRY RUN]` markers in `functional`/`target` evidence

### 4. Blocker Documentation
- `dry_run` mode: `blocker` field must explain dry-run limitation
- `static` mode: `blocker` and `next_step` fields required

---

## CI/CD Integration

### Track A CI Enforcement (`.github/workflows/aws-quality-gates.yml`)

```yaml
- name: Generate gate_results.json (functional mode)
  run: |
    python3 scripts/generate_gate_results.py --validation-mode ${{ github.event.inputs.validation_mode || 'functional' }}

- name: Validate gate_results.json schema
  run: |
    python3 scripts/ci/validate_gate_results.py gate_results.json

- name: Enforce functional mode on AWS runner
  run: |
    python3 -c "
    import json
    with open('gate_results.json') as f:
        data = json.load(f)
    if data['validation_mode'] not in ('functional', 'target'):
        print(f'❌ AWS runner must produce functional/target mode, got {data[\"validation_mode\"]}')
        exit(1)
    assert data['all_gates_pass'] == True
    assert data['all_gates_executed'] == True
    print('✅ AWS Functional validation: ALL GATES PASSED')
    "
```

### Track B CI Enforcement (`.github/workflows/cloudjetson-provision.yml`)

```yaml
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

### Local Validation

```bash
# Generate functional mode (requires AWS g5.xlarge hardware)
python3 scripts/generate_gate_results.py --validation-mode functional

# Generate dry-run mode (no hardware)
python3 scripts/generate_gate_results.py --validation-mode dry_run

# Generate target mode (requires Jetson Orin)
python3 scripts/generate_gate_results.py --validation-mode target

# Validate any gate_results.json
python3 scripts/ci/validate_gate_results.py gate_results.json
```

---

## Example Outputs

### Functional Mode (PASS - AWS g5.xlarge)
```json
{
  "phase": 1,
  "schema_version": "1.1.0",
  "validation_mode": "functional",
  "all_gates_executed": true,
  "all_gates_pass": true,
  "gates": [
    {"gate": 1, "name": "Lint & Format Check", "status": "PASS", "validation_mode": "functional", "evidence": "black/isort/ruff clean (0 findings)", "execution_host": "aws-g5.xlarge-self-hosted", "duration_seconds": 12.5},
    ...
  ],
  "track_a_enforcement": {
    "gpu_detection": {"status": "PASS", "validation_mode": "functional", "evidence": "nvidia-smi: NVIDIA A10G (sm_86)", "execution_host": "aws-g5.xlarge-self-hosted"},
    ...
  }
}
```

### Dry-Run Mode (Simulation)
```json
{
  "phase": 1,
  "schema_version": "1.1.0",
  "validation_mode": "dry_run",
  "all_gates_executed": false,
  "all_gates_pass": false,
  "gates": [
    {"gate": 1, "name": "Lint & Format Check", "status": "dry_run_validated", "validation_mode": "dry_run", "evidence": "[DRY RUN] black/isort/ruff would run clean", "execution_host": "local-macbook", "duration_seconds": 0.0},
    ...
  ],
  "blocker": "DRY RUN MODE: No hardware execution performed. Gates show simulation only. Not valid for CI pass."
}
```

---

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0.0 | 2026-12-07 | Initial schema with validation_mode tracking |
| 1.1.0 | 2026-12-08 | Added Track B critical gates, int8_comparison, duration_seconds enforcement, false-positive prevention rules |

---

## References

- `scripts/generate_gate_results.py` — Generation logic with mode detection
- `scripts/ci/validate_gate_results.py` — Schema + false-positive validation
- `.github/workflows/aws-quality-gates.yml` — Track A CI pipeline
- `docs/TRACK_A_B_REVIEW_AND_THRESHOLDS.md` — Review & quantitative thresholds
- `docs/CRITICAL_GATES_TRACK_B_ACCEPTANCE_CRITERIA.md` — Track B gate thresholds
- `VALIDATION_REPORT_AND_DOD_CHECKLIST.md` — Complete DoD checklist