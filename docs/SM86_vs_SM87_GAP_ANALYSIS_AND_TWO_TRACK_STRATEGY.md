# Q250-V3-Opti: sm_86 vs sm_87 Architectural Gap Analysis & Two-Track Validation Strategy

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)  
**Tenant:** agora-q250-v3-opti  
**Motion:** t_312ab13c (Action item 5/5)  
**Date:** 2026-12-06  
**Author:** Architect (김명진)  
**Status:** **ADOPTED** — Consensus from Agora 3-participant deliberation

---

## 1. Executive Summary

This document consolidates the architectural gap analysis between **NVIDIA A10G (sm_86, AWS g5.xlarge)** and **Jetson Orin (sm_87, ARM64)** and formalizes the **Two-Track validation strategy** adopted to unblock 198 downstream validation tasks.

**Key Finding:** AWS g5.xlarge (sm_86) is **NOT a valid proxy** for Jetson Orin (sm_87) Definition of Done (DoD) validation due to critical architectural gaps. The Two-Track strategy enables parallel progress:
- **Track A (Functional DoD):** AWS g5.xlarge → 80% coverage (40 tasks, 8 Quality Gates)
- **Track B (Target Characteristic DoD):** Physical Jetson Orin (sm_87) → 100% coverage (51 tasks, 6 Critical Gates)

---

## 2. Architectural Gap Analysis: sm_86 (A10G) vs sm_87 (Jetson Orin)

### 2.1 Core Architecture Comparison

| Feature | sm_86 (A10G, AWS g5.xlarge) | sm_87 (Jetson Orin) | Impact on Validation |
|---------|----------------------------|---------------------|---------------------|
| **GPU Architecture** | Ampere (A10G, 24GB GDDR6) | Ampere (Orin, LPDDR5 shared) | Kernel tuning differs; memory hierarchy affects INT8 batch sizing |
| **Compute Capability** | 8.6 | 8.7 | PTX/JIT compilation target differs; native sm_87 build required |
| **CPU Architecture** | x86_64 (Intel/AMD) | ARM64 aarch64 | Binary compatibility: engines/libs NOT portable across arch |
| **DLA (Deep Learning Accelerator)** | **Absent** | 1-2 cores (NX: 1, AGX: 2) | **Gate 1 ONLY on Orin** — DLA execution/fallback cannot be tested on A10G |
| **Native INT8 Calibration Cache** | Cross-calibrated (x86_64 TRT) | Native ARM64 TRT + JetPack | **Gate 2 ONLY on Orin** — `.calib`/`.engine` must regenerate on target |
| **ARM64 Native Execution** | Emulated/containerized | Native aarch64 | **Gates 3,5 ONLY on Orin** — `libtrajectory_kernels.so` must build natively |
| **Thermal Throttling** | Data center cooled (stable) | Edge passive/active cooling | **Gate 4 ONLY on Orin** — 60s MAXN tegrastats, ≤85°C, 0 throttle |
| **Power Modes** | Fixed TDP (~300W) | nvpmodel (MAXN/15W/30W/50W) | **Gate 4 ONLY on Orin** — Test at MAXN (mode 0) for peak validation |
| **TensorRT Version** | TRT 8.x/9.x on x86_64 | TRT 8.x/9.x on ARM64 (JetPack) | Engine NOT portable across arch/version; always regenerate on target |
| **Memory Hierarchy** | GDDR6, 24GB dedicated VRAM | LPDDR5, shared system (16-64GB) | INT8 cache size, batch tuning must use Orin-appropriate batches (32×32) |
| **tegrastats / Power Monitoring** | Not available | Native (tegrastats, nvpmodel) | **Gate 4 ONLY on Orin** — No equivalent on A10G |

### 2.2 Critical Gaps Requiring Physical sm_87 Hardware

The following **5 validation areas CANNOT be de-risked on sm_86** and require physical Jetson Orin:

| # | Validation Area | Why sm_86 Cannot Cover | Track B Gate |
|---|-----------------|------------------------|--------------|
| 1 | **DLA Execution** | A10G has no DLA hardware; `builder.num_DLA_cores == 0` always | Gate 1 |
| 2 | **Native INT8 Calibration Cache** | x86_64 calibration cache (`.calib`) incompatible with ARM64 TRT; cache roundtrip requires native TRT | Gate 2 |
| 3 | **ARM64 sm_87 TensorRT Engine Build** | Cross-compiled engines fail at runtime (arch mismatch, CUDA version skew); native build mandatory | Gate 3 |
| 4 | **Power/Thermal Profiling (tegrastats, MAXN)** | No tegrastats on A10G; no nvpmodel; data center cooling masks throttling | Gate 4 |
| 5 | **End-to-End ARM64 Integration** | Full deployment package (`.so` + `.engine` + `.calib` + MANIFEST) only verifiable on target | Gate 5 |

### 2.3 Validation Areas De-Risked on sm_86 (Track A)

The following **8 Quality Gates CAN be executed on sm_86** and provide ~80% Functional DoD coverage:

| # | Quality Gate | sm_86 Coverage | Evidence Required |
|---|--------------|----------------|-------------------|
| 1 | Lint & Format Check | ✅ Full (arch-independent) | `ruff/black/isort/mypy` clean |
| 2 | Unit Tests (CPU) | ✅ Full (195 tests pass) | pytest exit 0 |
| 3 | MAVLink Generation | ✅ Full (arch-independent) | `verify_mavlink.py` exit 0 |
| 4 | Docker Build | ✅ Full (x86_64 image) | Image builds, digest present |
| 5 | Docker Compose Validate | ✅ Full (x86_64 config) | `docker compose config -q` passes |
| 6 | CUDA Build & Kernel Tests | ⚠️ **sm_86 compile + ctest** | `libtrajectory_kernels.so` (sm_86), 12 ctest PASS |
| 7 | TensorRT FP16 Export | ⚠️ **sm_86 FP16 engine** | `.engine` builds, benchmarks run |
| 8 | TensorRT INT8 Calibration Comparison | ⚠️ **sm_86 entropy vs percentile** | Both engines build, `gate_results.json` generated |

> **Note:** Gates 6-8 on sm_86 validate **algorithmic correctness** (kernel logic, calibration math, API usage) but **NOT** target-specific behavior (DLA, ARM64 execution, thermal, native cache).

---

## 3. Two-Track Validation Strategy

### 3.1 Strategy Overview

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        TWO-TRACK VALIDATION STRATEGY                        │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│   ┌──────────────────────┐         ┌──────────────────────────────────┐   │
│   │      TRACK A         │         │           TRACK B                │   │
│   │  Functional DoD      │         │  Target Characteristic DoD       │   │
│   │  (~80%, 40 tasks)    │         │  (~100%, 51 tasks)               │   │
│   ├──────────────────────┤         ├──────────────────────────────────┤   │
│   │ Hardware: AWS g5.xlarge     │ Hardware: Jetson Orin (sm_87)      │   │
│   │ (A10G, sm_86, x86_64)       │ (ARM64 aarch64, JetPack 6.x)      │   │
│   ├──────────────────────┤         ├──────────────────────────────────┤   │
│   │ 8 Quality Gates:            │ 5 Critical Gates + Integration:   │   │
│   │  1. Lint/Format             │  1. DLA Execution + Benchmark     │   │
│   │  2. Unit Tests (CPU)        │  2. Native INT8 Cache (rtol<1e-2) │   │
│   │  3. MAVLink Gen             │  3. ARM64 sm_87 Engine + Bench    │   │
│   │  4. Docker Build            │  4. MAXN tegrastats 60s 0-throttle│   │
│   │  5. Docker Compose          │  5. ARM64 Package + Instant Run   │   │
│   │  6. CUDA Build (sm_86)      │  6. Sequential 5-Gate PASS + Full │   │
│   │  7. TRT FP16 Export         │     Test Suite (195 tests)        │   │
│   │  8. TRT INT8 Comparison     │                                    │   │
│   ├──────────────────────┤         ├──────────────────────────────────┤   │
│   │ CI: .github/workflows/      │ CI: Self-hosted runner on Orin    │   │
│   │ aws-quality-gates.yml       │ + GitHub Actions jetson-validation│   │
│   │ runs-on: [self-hosted,      │ runs-on: [self-hosted, jetson-   │   │
│   │   cuda, g5]                │   orin]                            │   │
│   ├──────────────────────┤         ├──────────────────────────────────┤   │
│   │ Block: PR merge to main     │ Block: Release tags only          │   │
│   │ (Track A PASS required)     │ (Track B failures block release)  │   │
│   └──────────────────────┘         └──────────────────────────────────┘   │
│                                                                             │
│   PARALLEL EXECUTION: Track A starts immediately; Track B starts when     │
│   cloud Jetson Orin is provisioned (CloudJetson/Lambda Labs/RunPod/Seeed) │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 3.2 Track A: Functional DoD (AWS g5.xlarge, sm_86)

#### 3.2.1 Objective
Complete 8 Quality Gates covering CUDA kernel algorithmic correctness, TensorRT FP16/INT8 calibration algorithms, and CI pipeline integrity.

#### 3.2.2 Execution Command
```bash
# On AWS g5.xlarge (A10G, sm_86)
./scripts/aws/validate_functional_dod.sh
```

#### 3.2.3 8 Quality Gates Detail

| Gate | Name | Pass Criteria | Evidence |
|------|------|---------------|----------|
| 1 | Lint & Format | `ruff/black/isort/mypy` 0 findings | CI log, `gate_results.json` |
| 2 | Unit Tests (CPU) | 195 tests pass, 8 skipped | pytest exit 0 |
| 3 | MAVLink Generation | 5 msg IDs + 5 classes verified | `verify_mavlink.py` exit 0 |
| 4 | Docker Build | Image builds, pushes to ghcr.io | Image digest |
| 5 | Docker Compose | Config validates, services present | `docker compose config -q` |
| 6 | CUDA Build & Kernel Tests | `build_cuda.sh Release` → sm_86 `.so`, 12 ctest PASS | `gate_results.json`, ctest log |
| 7 | TensorRT FP16 Export | FP16 `.engine` builds, benchmarks | Engine file, latency metrics |
| 8 | TensorRT INT8 Comparison | Entropy + Percentile both run, rtol comparison | `gate_results.json`, comparison table |

#### 3.2.4 CI Integration
- **Workflow:** `.github/workflows/aws-quality-gates.yml`
- **Runner:** Self-hosted `g5` label (AWS g5.xlarge)
- **Trigger:** Push to `main`, manual dispatch
- **Gate Enforcement:** All 8 gates must PASS for PR merge to `main`

#### 3.2.5 Output Artifacts
- `gate_results.json` — Aggregated gate results with pass/fail status
- Docker image: `ghcr.io/<org>/q250-v3-opti:<sha>`
- CUDA kernel test logs (ctest output)
- TensorRT engine benchmarks (FP16/INT8 latency, FPS)

---

### 3.3 Track B: Target Characteristic DoD (Jetson Orin, sm_87)

#### 3.3.1 Objective
Complete 6 Critical Gates covering DLA execution, native INT8 calibration cache, ARM64 native execution, power/thermal profiling, and end-to-end deployment package verification.

#### 3.3.2 Hardware Provisioning (Multi-Vendor Strategy)

| Provider | Instance | Hourly Cost | Provisioning Script | Status |
|----------|----------|-------------|---------------------|--------|
| **CloudJetson** | Orin AGX 64GB | ~$1.70/hr | `scripts/cloud/jetson-orin/provision_cloudjetson.sh` | ✅ Validated |
| **Lambda Labs** | Orin AGX 64GB | ~$1.70/hr | `scripts/cloud/jetson-orin/provision_lambda_labs.sh` | ✅ Ready |
| **RunPod** | Orin AGX 32GB | ~$1.50/hr | `scripts/cloud/jetson-orin/provision_runpod.sh` | ✅ Ready |
| **Seeed Studio** | Orin NX 16GB | ~$1.20/hr | `scripts/cloud/jetson-orin/provision_seeed.sh` | ✅ Ready |

> **SPOF Mitigation:** Multi-vendor parallel approach eliminates single point of failure.

#### 3.3.3 Execution Command
```bash
# On Jetson Orin (ARM64, sm_87)
# Option 1: Full validation pipeline
./scripts/jetson_phase2_validate.sh

# Option 2: SSH orchestration from dev machine
./scripts/ssh_jetson_setup.sh --host <IP> --user <USER> --key <KEY> --stage all
```

#### 3.3.4 6 Critical Gates Detail

| Gate | Name | Acceptance Criteria | Measurement Tool |
|------|------|---------------------|------------------|
| 1 | **DLA Execution** | `builder.num_DLA_cores > 0` (AGX: 2, NX: 1); engine deserializes; context created; benchmark CSV | `dla_validator.py`, TensorRT API |
| 2 | **Native INT8 Cache** | `.calib` + `.engine` regenerated on Orin; rtol < 1e-2 vs ONNX Runtime; hash match on cache hit | `export_tensorrt.py` (percentile 99.9%), `verify_tensorrt_engine(rtol=1e-2)` |
| 3 | **ARM64 sm_87 Engine** | `uname -m == aarch64`; `nvidia-smi compute_cap == 8.7`; `.so` is aarch64; backend == "cuda"; FP16/INT8 benchmarks | `export_tensorrt.py --fp16/--int8 --benchmark`, `trajectory_bindings.get_trajectory_backend()` |
| 4 | **Power/Thermal (MAXN)** | `nvpmodel -m 0` active; 60s tegrastats; 0 throttle events; peak temp ≤ 85°C; CSV export | `tegrastats --interval 1000 --logfile`, CSV parsing |
| 5 | **ARM64 Package + Instant Run** | `.so` aarch64; all `.engine` SHA256; MANIFEST.txt verifies; backend `cuda`; inference without rebuild | `file`, `sha256sum -c MANIFEST.txt`, `trajectory_bindings` execution |
| 6 | **Sequential PASS + Full Suite** | Gates 1-5 all PASS; pytest 195 tests PASS; final phase2 package created | `jetson_phase2_validate.sh` summary, `pytest tests/` |

#### 3.3.5 Minimum Evidence Requirements per Gate

| Gate | Required Evidence Artifacts |
|------|----------------------------|
| 1 | `dla_benchmark.csv`, `num_DLA_cores` output, engine context creation log |
| 2 | Both `.engine` files, both `.calib` files, verification logs (`rel_diff < 1e-2`), cache-hit log |
| 3 | `uname -m`, `nvidia-smi` output, `file libtrajectory_kernels.so`, backend `cuda` log, FP16/INT8 benchmark results |
| 4 | `nvpmodel -q` (MAXN), `tegrastats_*.log`, `tegrastats_*.csv`, throttle-free statement |
| 5 | `MANIFEST.txt`, `sha256sum -c MANIFEST.txt` (all OK), package `.sha256`, instant-run log (backend `cuda`) |
| 6 | Gate 1-5 PASS confirmation, pytest summary (195 passed), final `q250-v3-opti-phase2-jetson-orin-<ts>.tar.gz` |

#### 3.3.6 CI Integration
- **Workflow:** `.github/workflows/jetson-validation.yml`
- **Runner:** Self-hosted labels: `jetson-orin`, `arm64`, `cuda-12.x`, `jetpack-6.x`
- **Schedule:** Weekly (Sunday 02:00 UTC) + manual dispatch
- **Gate Enforcement:** Track B failures block **release tags** only; development merges require Track A PASS only

#### 3.3.7 Stop Condition
**Project stops when all T-01~T-05 DoD verified on Jetson Orin target (Track B complete).**  
Reviewer sign-off on `docs/T-01_TO_T-05_DOD_ACCEPTANCE_CRITERIA.md` is the final gate.

---

## 4. Cross-Track Signal Analysis: What De-Risks What

### 4.1 Validation Areas That De-Risk Each Other

| Track A Gate | De-Risks Track B Gate | How |
|--------------|----------------------|-----|
| Gate 6 (CUDA Build sm_86) | Gate 3 (ARM64 Engine) | Validates kernel logic, CMake config, symbol integrity; only arch-specific build differs |
| Gate 7 (TRT FP16 Export) | Gate 3 (ARM64 Benchmarks) | Validates `export_tensorrt.py` FP16 path, ONNX→TRT conversion, benchmark harness |
| Gate 8 (TRT INT8 Comparison) | Gate 2 (Native INT8 Cache) | Validates calibration algorithms (entropy vs percentile), comparison logic, `verify_tensorrt_engine` rtol logic |
| Gates 1-5 (CI Pipeline) | Gate 6 (Full Suite) | Validates lint, tests, MAVLink, Docker — all arch-independent prerequisites |

### 4.2 Validation Areas That Are Hardware-Specific (Track B ONLY)

| Track B Gate | Why Track A Cannot Cover | Residual Risk if Skipped |
|--------------|-------------------------|-------------------------|
| Gate 1 (DLA) | No DLA on A10G | DLA fallback behavior unverified; production DLA execution unvalidated |
| Gate 2 (Native INT8 Cache) | x86_64 cache incompatible with ARM64 TRT | Cache corruption, rtol drift, hash mismatch on target |
| Gate 3 (ARM64 Execution) | Cross-compiled `.so` fails at runtime (ELF class, CUDA version) | Backend falls back to Python (~10-20x slower); production perf failure |
| Gate 4 (Power/Thermal) | No tegrastats, no nvpmodel, data center cooling | Thermal throttling in production; MAXN sustainability unknown |
| Gate 5 (ARM64 Package) | Package artifacts arch-specific; instant-run requires native `.so` + `.engine` | Deploy package corrupt/unverifiable; field deployment fails |

---

## 5. Decision Rationale & Trade-offs

### 5.1 Why Two-Track (Not Single-Track)?

| Approach | Pros | Cons | Decision |
|----------|------|------|----------|
| **Single-track: AWS g5.xlarge only** | Immediate start, no hardware cost | **5 critical gates untestable**; DoD incomplete; production risk | ❌ Rejected |
| **Single-track: Wait for physical Orin** | Complete validation on target | **10+ weeks delay** (procurement blocked); 198 tasks blocked | ❌ Rejected |
| **Two-Track (adopted)** | **Immediate Track A start**; Track B parallel via cloud rental; 198 tasks unblocked in phases | Cloud rental cost (~$1.70/hr); network latency for remote validation | ✅ **Adopted** |

### 5.2 Key Architectural Decisions Documented

1. **Native Build Mandatory:** `libtrajectory_kernels.so` MUST be built natively on Jetson Orin. Cross-compilation from x86_64 to ARM64 sm_87 is not supported for CUDA kernels. The toolchain (`cmake/toolchain_jetson_orin.cmake`) is for CI reference only.

2. **TensorRT Engines Not Portable:** Engines and calibration caches (`.engine`, `.calib`) generated on x86_64 (sm_86) or one JetPack version are NOT portable to ARM64 (sm_87) or across JetPack versions. Always regenerate on target.

3. **Percentile 99.9% Calibration Default:** Chosen over entropy for audio classification (high dynamic range, outlier preservation). Empirical: F1=1.0 (percentile) vs F1=0.987 (entropy) on FAN-GHETS24.

4. **CUDA Kernel Fallback Chain:** `trajectory_bindings.py` implements automatic fallback: CUDA backend → Python fallback. Hardware team MUST verify `get_trajectory_backend()[1] == "cuda"` on Orin.

5. **Track A Gates Block PR Merge; Track B Gates Block Release:** Different enforcement levels reflect risk — Track A is CI hygiene; Track B is production readiness.

---

## 6. Related Documents & Artifacts

| Document | Purpose | Location |
|----------|---------|----------|
| **ADR-2026-11-28-001** | Hardware procurement decision, Two-Track adoption | `docs/adr/ADR-2026-11-28-001.md` |
| **HANDOFF_GUIDE.md** | Complete handoff to hardware team, gap analysis (Section 4.1) | `HANDOFF_GUIDE.md` |
| **T-01_TO_T-05_DOD_ACCEPTANCE_CRITERIA.md** | Exact acceptance criteria per DoD task | `docs/T-01_TO_T-05_DOD_ACCEPTANCE_CRITERIA.md` |
| **DEPLOYMENT_ARM64_SM87.md** | ARM64 native build & deployment guide | `DEPLOYMENT_ARM64_SM87.md` |
| **TARGET_PC_실행가이드.md** | Korean target PC execution guide | `TARGET_PC_실행가이드.md` |
| **gate_results.json** | Track A gate execution status | `gate_results.json` |
| **validate_functional_dod.sh** | Track A 8-gate validation script | `scripts/aws/validate_functional_dod.sh` |
| **jetson_phase2_validate.sh** | Track B 6-gate validation script | `scripts/jetson_phase2_validate.sh` |
| **ssh_jetson_setup.sh** | SSH orchestration for Track B | `scripts/ssh_jetson_setup.sh` |
| **provision_cloudjetson.sh** | CloudJetson provisioning | `scripts/cloud/jetson-orin/provision_cloudjetson.sh` |

---

## 7. Version History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-06 | Architect (김명진) | Initial consolidation: gap analysis matrix, Two-Track strategy, cross-track signal analysis, decision rationale, evidence requirements |

---

## 8. Approval

- **Architect (김명진):** ✅ Approved 2026-12-06
- **Agora Participants (3):** ✅ Consensus adopted (Motion t_312ab13c)

---

**End of Document**  
*This document serves as the authoritative reference for sm_86 vs sm_87 architectural gaps and the Two-Track validation strategy for Q250-V3-Opti. All future validation work should reference this document for scope, criteria, and architectural constraints.*