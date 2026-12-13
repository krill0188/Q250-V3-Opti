# Q250-V3-Opti: Track B CI/CD Pipeline Integration & Automated DoD Gates

## Overview

This document describes the complete CI/CD pipeline integration for **Track B (Target Characteristic DoD)** on **Jetson Orin (ARM64, sm_87)** using **CloudJetson** as the hardware provider.

Track B validates the 5 **Mandatory Quality Gates** that map to T-01 through T-05 DoD criteria:
- **B1**: DLA Execution & Layer Assignment (T-03)
- **B2**: Native INT8 `.calib` Cache Generation (T-02)
- **B3**: Power/Thermal Profiling — MAXN tegrastats 60s (T-04)
- **B4**: ARM64 sm_87 Engine Build & Deploy (T-05)
- **B5**: System Integration — `jetson_verify.sh --full` (T-01~T-05)

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        Q250-V3-Opti CI/CD Pipeline                          │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌──────────────┐     ┌──────────────┐     ┌──────────────┐                │
│  │   Track A    │     │   Track B    │     │  Integration │                │
│  │  (Phase 1)   │     │  (Phase 2)   │     │   Summary    │                │
│  └──────┬───────┘     └──────┬───────┘     └──────┬───────┘                │
│         │                    │                    │                         │
│  ┌──────▼───────┐     ┌──────▼───────┐     ┌──────▼───────┐                │
│  │ AWS g5.xlarge│     │CloudJetson   │     │   Branch     │                │
│  │ (sm_86, x86) │     │ Jetson Orin  │     │ Protection   │                │
│  │              │     │ (sm_87, ARM64)│    │   (Both)     │                │
│  └──────┬───────┘     └──────┬───────┘     └──────────────┘                │
│         │                    │                                              │
│  8 Quality Gates       5 Critical Gates                                    │
│  - Lint/Format         - DLA Execution                                     │
│  - Unit Tests          - Native INT8 Cache                                 │
│  - MAVLink Gen         - Power/Thermal                                     │
│  - Docker Build        - ARM64 Engine Build                                │
│  - Docker Compose      - System Integration                                │
│  - CUDA Build (sm_86)                                                         │
│  - TensorRT FP16                                                             │
│  - TensorRT INT8                                                             │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## Track B Workflows

### 1. Primary: `track-b-quality-gates.yml` (5 Mandatory Gates)

**File**: `.github/workflows/track-b-quality-gates.yml`

**Triggers**:
- `workflow_dispatch` — Manual with CloudJetson API key
- `push` tags matching `v*-track-b*` — Release validation
- `schedule` — Weekly Monday 3 AM UTC (regression testing)

**Jobs**:
| Job | Description | Depends On |
|-----|-------------|------------|
| `provision-jetson` | Provision CloudJetson AGX Orin 64GB | — |
| `deploy-to-jetson` | Deploy source code & artifacts | `provision-jetson` |
| `gate-b1-dla` | DLA Execution & Layer Assignment | `deploy-to-jetson` |
| `gate-b2-int8-cache` | Native INT8 `.calib` Cache | `gate-b1-dla` |
| `gate-b3-power-thermal` | Power/Thermal MAXN 60s | `gate-b2-int8-cache` |
| `gate-b4-arm64-engine` | ARM64 sm_87 Engine Build & Deploy | `gate-b3-power-thermal` |
| `gate-b5-integration` | System Integration (`--full`) | `gate-b4-arm64-engine` |
| `enforce-all-gates` | Validate all 5 gates PASS | All gates |
| `track-b-gate-results` | Generate `gate_results.json` (target mode) | `enforce-all-gates` |
| `cleanup-jetson` | Terminate CloudJetson instance | `track-b-gate-results` |

**Required Inputs**:
- `cloudjetson_api_key` — CloudJetson API key (required)
- `instance_type` — AGX Orin 64GB / Orin NX 16GB (default: AGX Orin 64GB)
- `validation_mode` — target / dry_run / static (default: target)
- `dry_run` — Validate config only (default: false)

**Run Command**:
```bash
gh workflow run track-b-quality-gates.yml \
  -f cloudjetson_api_key=$CLOUDJETSON_API_KEY \
  -f instance_type=agx-orin-64gb \
  -f validation_mode=target
```

---

### 2. Provisioning: `cloudjetson-provision.yml`

**File**: `.github/workflows/cloudjetson-provision.yml`

**Purpose**: Standalone provisioning and validation for interactive development.

**Actions**:
- `provision` — Provision instance only
- `validate` — Run validation on existing instance
- `provision-and-validate` — Full pipeline
- `deprovision` — Terminate instance

**Stages** (for `validate` action):
- `deploy` — Deploy source code
- `build` — Build CUDA kernels (sm_87)
- `calibrate` — INT8 calibration (entropy + percentile)
- `dla` — DLA testing
- `power_thermal` — Power/thermal profiling
- `benchmark` — Performance benchmarks
- `package` — Create deploy package
- `all` — All stages (default)

---

### 3. CI/CD Pipeline: `jetson-orin-ci.yml`

**File**: `.github/workflows/jetson-orin-ci.yml`

**Purpose**: Lightweight pipeline for hardware verification and DLA hello-world.

**Actions**:
- `full-pipeline` — Provision → Health Check → DLA Hello World → Deprovision
- `provision-only` — Provision instance (keep for debugging)
- `health-check-only` — Run health check on existing instance
- `dla-hello-world` — Run DLA TensorRT sample
- `deprovision-only` — Terminate instance

---

## Validation Scripts (On-Device)

| Script | Purpose | Gates |
|--------|---------|-------|
| `scripts/jetson_phase2_validate.sh` | **Primary** 6-gate validation | B1-B5 + Gate 6 |
| `scripts/ssh_jetson_setup.sh` | SSH automation pipeline | All stages |
| `scripts/jetson_verify.sh` | System-wide verification | Full integration |
| `scripts/jetson_pipeline.sh` | Individual pipeline stages | Per-stage |
| `scripts/jetson_health_check.sh` | Quick hardware validation | Pre-flight |
| `scripts/dla_hello_world.py` | DLA TensorRT sample | Gate B1 prep |

---

## CI Validation Scripts (Host-Side)

| Script | Purpose |
|--------|---------|
| `scripts/ci/validate_track_b_gates.py` | Validate all 5 Track B gates from evidence artifacts |
| `scripts/ci/validate_gate_results.py` | Validate `gate_results.json` schema & mode rules |
| `scripts/ci/pre_push_track_b.sh` | Pre-push hook: blocks push if Track B gates not validated |
| `scripts/ci/apply_branch_protection_track_b.sh` | Generate branch protection config for Track B |

---

## Branch Protection (Track B)

**Status Checks Required**:
1. `Gate B1: DLA Execution & Layer Assignment`
2. `Gate B2: Native INT8 .calib Cache`
3. `Gate B3: Power/Thermal MAXN tegrastats 60s`
4. `Gate B4: ARM64 sm_87 Engine Build & Deploy`
5. `Gate B5: System Integration (--full)`
6. `Enforce All 5 Mandatory Gates PASS`

**Apply Configuration**:
```bash
# Generate config
./scripts/ci/apply_branch_protection_track_b.sh

# Apply via gh CLI (requires admin permissions)
gh api --method PUT /repos/${OWNER}/${REPO}/branches/main/protection \
  --input /tmp/branch-protection-track-b.json
```

**Note**: Track B gates require physical Jetson Orin hardware (CloudJetson). These gates run on `workflow_dispatch`, tag push, or schedule — NOT on every PR. The `Enforce All 5 Mandatory Gates PASS` job aggregates results and can be used as a PR gate when triggered manually before merge.

---

## Pre-Push Hook (Local Enforcement)

**Install**:
```bash
ln -sf ../../scripts/ci/pre_push_track_b.sh .git/hooks/pre-push
chmod +x .git/hooks/pre-push
```

**Behavior**:
- Detects Track B file changes in commit
- Checks for mandatory evidence files:
  - `phase2_validation_results.json`
  - `profiling/dla_benchmark.csv`
  - `tensorrt_models/calibration_cache_manifest.json`
  - `profiling/tegrastats_gate4_60s.csv`
  - `deploy_package/engine_manifest.json`
- Validates `phase2_validation_results.json` has `failed=0`, `all_gates_pass=true`, stop condition met
- Blocks push if any check fails

---

## Evidence Artifacts (Required for Each Gate)

| Gate | Evidence Files | Validation Criteria |
|------|----------------|---------------------|
| **B1** | `profiling/dla_core_count.txt` (≥1), `profiling/dla_benchmark.csv` | DLA cores ≥1, context created, latency <10ms |
| **B2** | `tensorrt_models/calibration_cache_manifest.json`, `.calib` files | Cache exists, hash_match OR rtol <1e-2 |
| **B3** | `profiling/tegrastats_gate4_60s.log`, `.csv`, `power_mode_verification.txt` | 60+ samples, 0 throttling, max temp ≤85°C |
| **B4** | `deploy_package/engine_manifest.json`, `libtrajectory_kernels.so`, SHA256 | aarch64, sm_87, ≥2 INT8 engines, CUDA lib ARM64 |
| **B5** | `phase2_validation_results.json`, `phase2_validation_summary.csv` | All 6 gates PASS, stop condition set |

All evidence is uploaded as GitHub Actions artifacts with 30-day retention.

---

## gate_results.json Schema (Track B Target Mode)

```json
{
  "phase": 2,
  "schema_version": "1.1.0",
  "validation_mode": "target",
  "generated_at": "2026-12-09T10:30:00Z",
  "execution_host": "jetson-orin-target",
  "all_gates_executed": true,
  "all_gates_pass": true,
  "target": "Jetson AGX Orin (sm_87)",
  "cuda_arch": "87",
  "gates": [
    {"gate": 1, "name": "DLA Execution Validation", "status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target", "duration_seconds": 60.0},
    {"gate": 2, "name": "Native INT8 Calibration Cache", "status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target", "duration_seconds": 120.0},
    {"gate": 3, "name": "ARM64 sm_87 TensorRT Engine", "status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target", "duration_seconds": 60.0},
    {"gate": 4, "name": "Power/Thermal Profiling (MAXN)", "status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target", "duration_seconds": 90.0},
    {"gate": 5, "name": "System Integration (E2E)", "status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target", "duration_seconds": 300.0}
  ],
  "track_b_critical": {
    "dla_execution": {"status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target"},
    "native_int8_calibration": {"status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target"},
    "arm64_sm87_engine": {"status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target"},
    "power_thermal_profiling": {"status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target"},
    "system_integration": {"status": "PASS", "validation_mode": "target", "evidence": "...", "execution_host": "jetson-orin-target"}
  },
  "blocker": null,
  "next_step": "Track B COMPLETE — Ready for production deployment on Jetson Orin"
}
```

**Validation Rules (Enforced by `validate_gate_results.py`)**:
- `validation_mode` MUST be `"target"`
- `phase` MUST be `2`
- All 5 gates MUST have `validation_mode: "target"` and `status: "PASS"`
- All gates MUST have non-empty `evidence`
- NO gate can have `status: "dry_run_validated"` or `status: "NOT_EXECUTABLE"`
- `all_gates_executed` MUST be `true`
- `all_gates_pass` MUST be `true`
- `track_b_critical` checks MUST all be `target` PASS with evidence

---

## Cost Estimation

| Component | Rate | Duration | Cost |
|-----------|------|----------|------|
| CloudJetson AGX Orin 64GB | ~$1.70/hour | 30-60 min | ~$1.00-2.00 |
| GitHub Actions (ubuntu-latest) | Free (public) / $0.008/min | 10 min | Negligible |
| **Total per run** | | | **~$1.00-2.00** |

---

## Quick Start

### 1. Configure CloudJetson API Key
```bash
# Get API key from https://cloudjetson.com/settings/api-keys
export CLOUDJETSON_API_KEY="your-key-here"

# Add as GitHub secret (for workflows)
gh secret set CLOUDJETSON_API_KEY --body "$CLOUDJETSON_API_KEY"
```

### 2. Run Track B Validation (Manual)
```bash
# Option A: Full 5-gate pipeline via track-b-quality-gates.yml
gh workflow run track-b-quality-gates.yml -f cloudjetson_api_key=$CLOUDJETSON_API_KEY

# Option B: Step-by-step via cloudjetson-provision.yml
gh workflow run cloudjetson-provision.yml -f action=provision-and-validate

# Option C: Local provisioning + validation
./scripts/cloud/jetson-orin/provision_cloudjetson.sh
# Update ~/.config/q250/jetson.env with provisioned IP
./scripts/ssh_jetson_setup.sh --stage all
```

### 3. Verify Results
```bash
# Download artifacts from workflow run
gh run download <run-id> -n gate-results-track-b

# Validate gate_results.json
python3 scripts/ci/validate_gate_results.py gate_results.json

# Validate individual gate evidence
python3 scripts/ci/validate_track_b_gates.py \
  --gate1 profiling/dla_benchmark.csv \
  --gate2 tensorrt_models/calibration_cache_manifest.json \
  --gate3 profiling/tegrastats_gate4_60s.csv \
  --gate4 deploy_package/engine_manifest.json \
  --gate5 phase2_validation_results.json
```

### 4. Install Pre-Push Hook (Local)
```bash
ln -sf ../../scripts/ci/pre_push_track_b.sh .git/hooks/pre-push
```

---

## Troubleshooting

### CloudJetson Provisioning Fails
```bash
# Verify API key
curl -H "Authorization: Bearer $CLOUDJETSON_API_KEY" \
  https://api.cloudjetson.com/v1/instance-types

# Check instance type availability in region
```

### SSH Connection Fails
```bash
# Test SSH manually
ssh -o StrictHostKeyChecking=no -o ConnectTimeout=10 \
  -i ~/.ssh/q250_jetson_orin_cloudjetson_key ubuntu@<IP> "echo OK"

# Fix key permissions
chmod 600 ~/.ssh/q250_jetson_orin_cloudjetson_key
```

### TensorRT Not Available
```bash
# On Jetson, verify TensorRT
python3 -c "import tensorrt; print(tensorrt.__version__)"
# JetPack 6.x includes TensorRT 8.6.x
```

### DLA Not Available
```bash
# Check DLA cores (Orin NX 8GB may have 0)
python3 -c "
import tensorrt as trt
l = trt.Logger(trt.Logger.WARNING)
b = trt.Builder(l)
print(f'DLA cores: {b.num_DLA_cores}')
"
```

### Power Mode Issues
```bash
# Check current mode
nvpmodel -q

# Set to MAXN (mode 0)
sudo nvpmodel -m 0
```

---

## Integration with Track A

Track A (Phase 1) and Track B (Phase 2) are independent but complementary:

| Aspect | Track A (Phase 1) | Track B (Phase 2) |
|--------|-------------------|-------------------|
| **Hardware** | AWS g5.xlarge (A10G, sm_86) | CloudJetson AGX Orin (sm_87) |
| **Architecture** | x86_64 | ARM64 (aarch64) |
| **Gates** | 8 Quality Gates | 5 Critical Gates |
| **Validation Mode** | `functional` | `target` |
| **DoD Coverage** | Functional DoD (80%) | Target Characteristic DoD (20%) |
| **Branch Protection** | CUDA Build + CI Summary | All 5 Gates + Enforce Job |

Both tracks produce `gate_results.json` with their respective validation modes. The final project completion requires **both** Track A and Track B to pass.

---

## References

- `TRACK_B_MANDATORY_QUALITY_GATES.md` — Detailed gate specifications
- `TRACK_B_CLOUDJETSON_GUIDE.md` — Provisioning & validation guide
- `JETSON_ORIN_CI_CD_GUIDE.md` — CI/CD pipeline documentation
- `scripts/ci/validate_track_b_gates.py` — Gate validation logic
- `scripts/ci/validate_gate_results.py` — Schema & mode validation
- `.github/workflows/track-b-quality-gates.yml` — Primary Track B workflow
- `.github/workflows/cloudjetson-provision.yml` — Provisioning workflow
- `.github/workflows/jetson-orin-ci.yml` — Lightweight CI/CD pipeline

---

*Generated: 2026-12-09*  
*Task: t_ab216f53 — [Track B] Jetson Orin: CI Pipeline Integration & Automated DoD Gates*  
*Profile: devops*
