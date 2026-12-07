# Q250-V3-Opti: PR-Blocking Gate Criteria for Track A Acceptance

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)
**Tenant:** agora-q250-v3-opti
**Status:** APPROVED — Reviewer specification for PR merge enforcement
**Date:** 2026-12-06
**Author:** Reviewer (@reviewer)

---

## 1. Purpose

Define which Track A quality gates are **mandatory PR-blocking gates** (must PASS on every PR to `main`) versus **conditional gates** (require AWS g5.xlarge self-hosted runner). This specification enforces the Two-Track strategy decision: *"Track A Gates Block PR Merge; Track B Gates Block Release"* (ADR-2026-12-06-001, Section 5.2, Decision #5).

---

## 2. Track A Quality Gates Summary

| Gate | Name | Runner | Execution Mode | PR-Blocking? |
|------|------|--------|----------------|--------------|
| 1 | Lint & Format Check | `ubuntu-latest` | Always (every PR) | **YES** |
| 2 | Unit Tests (CPU) | `ubuntu-latest` (matrix py3.10, py3.11) | Always (every PR) | **YES** |
| 3 | MAVLink Generation Test | `ubuntu-latest` | Always (every PR) | **YES** |
| 4 | Docker Build | `ubuntu-latest` | Push to `main` + `workflow_dispatch` | **CONDITIONAL** |
| 5 | Docker Compose Validate | `ubuntu-latest` | Always (every PR) | **YES** |
| 6 | CUDA Build & Kernel Tests (sm_86) | `self-hosted, cuda, g5` | Push to `main` + `workflow_dispatch` | **CONDITIONAL** |
| 7 | TensorRT FP16 Export & Validation | `self-hosted, cuda, g5` | Push to `main` + `workflow_dispatch` | **CONDITIONAL** |
| 8 | TensorRT INT8 Calibration Comparison | `self-hosted, cuda, g5` | Push to `main` + `workflow_dispatch` | **CONDITIONAL** |

---

## 3. PR-Blocking Gate Classification

### 3.1 MANDATORY PR-Blocking Gates (Gates 1-3, 5)
**These gates MUST PASS on every PR to `main` before merge is allowed.**

| Gate | Criteria | Failure Blocks PR? |
|------|----------|-------------------|
| **Gate 1: Lint & Format** | `ruff check`, `black --check`, `isort --check-only`, `mypy bridge/ voice/` all exit 0 with 0 findings | **YES** |
| **Gate 2: Unit Tests (CPU)** | `pytest` matrix (py3.10, py3.11) both `success`; 195 tests pass minimum | **YES** |
| **Gate 3: MAVLink Generation** | Python + C++ `mavgen` succeeds; `verify_mavlink.py` exit 0; 5 msg IDs + 5 classes verified | **YES** |
| **Gate 5: Docker Compose Validate** | `docker compose config -q` passes; required services present (`q250-dev`, `px4-sitl`, `mavros2`, `jupyter`, `tensorboard`) | **YES** |

**Enforcement:** Configure GitHub Branch Protection Rules on `main` branch requiring these 4 jobs to pass:
- `lint` (Gate 1)
- `test-unit` (Gate 2) — both matrix entries
- `mavlink-gen` (Gate 3)
- `docker-compose` (Gate 5)

### 3.2 CONDITIONAL PR-Blocking Gates (Gates 4, 6-8)
**These gates require specific infrastructure and run conditionally:**

| Gate | Runner Requirement | Trigger | PR-Blocking Policy |
|------|-------------------|---------|-------------------|
| **Gate 4: Docker Build** | `ubuntu-latest` (Docker daemon) | Push to `main` OR `workflow_dispatch` | **NOT required for PR merge** — runs post-merge on `main`; manual dispatch available for PR validation |
| **Gate 6: CUDA Build (sm_86)** | `self-hosted, cuda, g5` (AWS g5.xlarge A10G) | Push to `main` OR `workflow_dispatch` | **NOT required for PR merge** — requires AWS g5.xlarge runner; run on `main` or via manual dispatch |
| **Gate 7: TensorRT FP16** | `self-hosted, cuda, g5` + TensorRT 8.6.x | Push to `main` OR `workflow_dispatch` | **NOT required for PR merge** — requires AWS g5.xlarge + TensorRT |
| **Gate 8: TensorRT INT8 Comparison** | `self-hosted, cuda, g5` + TensorRT 8.6.x | Push to `main` OR `workflow_dispatch` | **NOT required for PR merge** — requires AWS g5.xlarge + TensorRT |

**Rationale:** Gates 4, 6-8 require either Docker push permissions (Gate 4) or AWS g5.xlarge self-hosted runner with GPU + TensorRT (Gates 6-8). These resources are not available on every PR run. They are **enforced on `main` branch pushes** and via **manual workflow dispatch** for pre-merge validation.

---

## 4. CI Enforcement Configuration

### 4.1 Branch Protection Rules (Required for `main`)

Configure in GitHub Repository Settings → Branches → Branch protection rules for `main`:

```yaml
# Required status checks (must pass before merge)
required_status_checks:
  strict: true
  contexts:
    - "Gate 1: Lint & Format Check"
    - "Gate 2: Unit Tests (CPU) (3.10)"
    - "Gate 2: Unit Tests (CPU) (3.11)"
    - "Gate 3: MAVLink Generation Test"
    - "Gate 5: Docker Compose Validate"
```

### 4.2 Workflow Trigger Configuration (ci.yml)

Current `ci.yml` triggers (lines 3-11, 107, 154, 205, 258):
```yaml
on:
  push:
    branches: [main, develop]
  pull_request:
    branches: [main, develop]
  workflow_dispatch:
```

**Gate-specific conditions:**
- Gates 1-3, 5: Run on `pull_request` to `main`/`develop` (always)
- Gate 4: `if: github.event_name == 'workflow_dispatch' || github.ref == 'refs/heads/main'`
- Gates 6-8: `runs-on: [self-hosted, cuda, g5]` + same conditional as Gate 4

### 4.3 Summary Job Gate Aggregation

The summary job (`CI Summary (8 Phase 1 Quality Gates)`) aggregates all 8 gates but **allows skipped gates** (Gates 6-8 when runner unavailable). This is correct for `main` branch monitoring but **must not be the sole PR-blocking check**.

---

## 5. Acceptance Criteria for Track A Functional DoD (T-01)

Per `docs/T-01_TO_T-05_DOD_ACCEPTANCE_CRITERIA.md`, T-01 requires:

| Criterion | Verification | Pass Threshold |
|-----------|--------------|----------------|
| T-01.1 Gate 1 PASS | CI job `lint` result | `success` (0 findings) |
| T-01.2 Gate 2 PASS | CI job `test-unit` matrix py3.10 + py3.11 | `success` on both |
| T-01.3 Gate 3 PASS | CI job `mavlink-gen` | `success` |
| T-01.4 Gate 4 PASS | CI job `docker-build` (push to main) | `success`; image digest present |
| T-01.5 Gate 5 PASS | CI job `docker-compose` | `success` |
| T-01.6 Gate 6 PASS | CI job `cuda-build` (self-hosted g5) | `success` (skip allowed when no GPU) |
| T-01.7 Gate 7 PASS | CI job `tensorrt-fp16` (self-hosted g5) | `success` (skip allowed when no TensorRT) |
| T-01.8 Gate 8 PASS | CI job `tensorrt-int8` + `generate_gate_results.py` | `success` (skip allowed when no TensorRT) |
| T-01.9 Summary PASS | CI job `CI Summary` | All 8 = `success` |

**Required Evidence for T-01 Sign-off:**
- CI run URL/link
- `gate_results.json` artifact (from Gate 8 job)
- Summary job log line: `All 8 Phase 1 quality gates PASSED`

---

## 6. Track A vs Track B Enforcement Boundary

| Enforcement Level | Track A (Functional DoD) | Track B (Target Characteristic DoD) |
|-------------------|-------------------------|-----------------------------------|
| **Blocks** | PR merge to `main` | Release tags (`v*`) only |
| **Mandatory Gates** | Gates 1-3, 5 (CI hygiene) | Gates 1-5 (production readiness) |
| **Conditional Gates** | Gates 4, 6-8 (require GPU/Docker) | Gate 6 (full test suite on Orin) |
| **Runner** | GitHub-hosted + optional self-hosted g5 | Self-hosted Jetson Orin only |
| **Reviewer Sign-off** | T-01 (Track A complete) | T-02~T-05 + Stop Condition |

---

## 7. Pre-Merge Validation Checklist (For Developers)

Before requesting PR review, developers SHOULD:

```bash
# 1. Local lint check (Gate 1)
ruff check . && black --check . && isort --check-only . && mypy bridge/ voice/ --ignore-missing-imports

# 2. Local unit tests (Gate 2) - CPU subset
python -m pytest tests/test_cuda_kernel_numpy_sim.py tests/test_percentile_calibrator.py tests/test_aws_cuda_kernels.py -v

# 3. Local MAVLink generation (Gate 3)
python scripts/verify_mavlink.py

# 4. Local Docker Compose validate (Gate 5)
docker compose config -q

# 5. Optional: Trigger AWS g5.xlarge gates via workflow_dispatch
# GitHub Actions → Q250-V3-Opti CI → Run workflow → run_aws_gates: true
```

---

## 8. Escalation Path for Gate Failures

| Gate | Failure Type | Action |
|------|--------------|--------|
| 1-3, 5 | Code quality / test regression | Fix code, push update; PR auto-rechecks |
| 4 | Docker build failure | Fix Dockerfile; push to `main` triggers rebuild |
| 6 | CUDA build / kernel test failure | Fix kernel/CMake; trigger `workflow_dispatch` on g5 runner |
| 7 | TensorRT FP16 export failure | Verify TensorRT 8.6.x on runner; check `export_tensorrt.py` |
| 8 | INT8 calibration comparison failure | Check `compare_int8_calibration.py` logic; percentile ≥ entropy required |

---

## 9. Approval

- **Reviewer (@reviewer):** ✅ Approved — This specification defines the PR-blocking gate criteria for Track A acceptance per Two-Track strategy (ADR-2026-12-06-001).
- **Effective Date:** Immediately upon merge to `main` branch.
- **Review Cycle:** Re-evaluate when Track B Target DoD validation completes (Stop Condition).

---

## 10. References

- ADR-2026-12-06-001: sm_86 vs sm_87 Gap Analysis & Two-Track Strategy
- `docs/T-01_TO_T-05_DOD_ACCEPTANCE_CRITERIA.md`: Exact acceptance criteria
- `.github/workflows/ci.yml`: CI pipeline implementation
- `.github/workflows/aws-quality-gates.yml`: AWS g5.xlarge quality gates workflow
- `scripts/generate_gate_results.py`: Gate results artifact generator
- `gate_results.json`: Track A gate execution status artifact