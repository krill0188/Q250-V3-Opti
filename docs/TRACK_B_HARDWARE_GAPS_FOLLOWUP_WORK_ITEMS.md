# Q250-V3-Opti: Track B Hardware-Dependent Gaps — Follow-Up Work Items for Cloud Jetson Access Delay

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)  
**Tenant:** agora-q250-v3-opti  
**Motion:** t_6546c377 (Action item 5/5)  
**Parent Task:** t_f39e5e03 — Provider validation: Lambda Labs/RunPod do NOT offer Jetson Orin; CloudJetson is verified provider  
**Date:** 2026-12-06  
**Author:** Architect (김명진)  
**Status:** **DRAFT — FOR REVIEW AND ADOPTION**

---

## 1. Executive Summary

This document defines **concrete, actionable follow-up work items** for each of the 5 Track B hardware-dependent validation gaps in the event that **CloudJetson access is delayed or unavailable**. Each work item is scoped to be independently executable, with clear acceptance criteria, estimated effort, and dependency mapping to T-01~T-05 DoD criteria.

### 1.1 Current Provider Status (from t_f39e5e03)

| Provider | Jetson AGX Orin Availability | Status | Notes |
|----------|------------------------------|--------|-------|
| **CloudJetson** | ✅ AGX Orin 64GB ($1.70/hr, 2 DLA), Orin NX 16GB | **Verified Primary** | Only confirmed ARM64/sm_87 cloud provider |
| Lambda Labs | ❌ No Jetson Orin instances | **Confirmed Absent** | x86_64 datacenter GPUs only |
| RunPod | ❌ No Jetson Orin instances | **Confirmed Absent** | x86_64 datacenter GPUs only |
| Seeed Studio | ⚠️ Orin NX 16GB (~$1.20/hr) | **Script Ready** | Provisioning script exists; API access unverified |

> **Critical Finding:** CloudJetson is the **sole verified provider** for Jetson AGX Orin (sm_87) cloud access. If CloudJetson access is delayed (>72 hours), all 5 Track B gates are blocked.

---

## 2. The 5 Hardware-Dependent Gaps (Recap from Gap Analysis)

From `docs/SM86_vs_SM87_GAP_ANALYSIS_AND_TWO_TRACK_STRATEGY.md` Section 2.2:

| # | Validation Area | Track B Gate | T-01~T-05 Mapping | Why Physical sm_87 Required |
|---|-----------------|--------------|-------------------|----------------------------|
| **GAP-01** | **DLA Execution** | Gate 1 | T-03 | A10G has no DLA; `builder.num_DLA_cores == 0` always |
| **GAP-02** | **Native INT8 Calibration Cache** | Gate 2 | T-02 | x86_64 `.calib` incompatible with ARM64 TRT; cache roundtrip requires native TRT |
| **GAP-03** | **ARM64 sm_87 TensorRT Engine Build** | Gate 3 | T-05 | Cross-compiled engines fail at runtime (ELF class, CUDA version skew) |
| **GAP-04** | **Power/Thermal Profiling (tegrastats, MAXN)** | Gate 4 | T-04 | No tegrastats/nvpmodel on A10G; data center cooling masks throttling |
| **GAP-05** | **End-to-End ARM64 Integration** | Gate 5 | T-05 | Deploy package (`.so` + `.engine` + `.calib` + MANIFEST) only verifiable on target |

---

## 3. Follow-Up Work Items per Gap

Each work item below is a **self-contained Kanban task** that can be created independently. They are ordered by **criticality to production release** (highest first).

---

### WORK-01: DLA Execution Validation on Physical Jetson Orin
**Gap:** GAP-01 | **Gate:** Track B Gate 1 | **DoD:** T-03

#### 3.1.1 Objective
Validate Deep Learning Accelerator (DLA) hardware presence, engine deserialization on DLA, forced DLA execution context creation, and benchmark latency/FPS on Jetson Orin.

#### 3.1.2 Trigger Condition
CloudJetson access delayed > 72 hours OR CloudJetson instance shows `builder.num_DLA_cores == 0` (Orin NX 8GB variant).

#### 3.1.3 Work Item Specification

| Field | Value |
|-------|-------|
| **Task ID** | `track-b-gap-01-dla-execution` |
| **Assignee** | `hardware-validator` (or `developer` with Jetson access) |
| **Priority** | **P0 — Blocks Release** |
| **Estimated Effort** | 4–6 hours on target |
| **Dependencies** | Physical Jetson Orin (AGX 64GB preferred for 2 DLA cores) |
| **Blocking** | T-03 sign-off; Track B Gate 1 PASS |

#### 3.1.4 Acceptance Criteria (from T-03 DoD)

| Criterion | Verification Method | Pass Threshold |
|-----------|---------------------|----------------|
| T-03.1: DLA hardware detected | `python3 -c "import tensorrt as trt; b=trt.Builder(trt.Logger(trt.Logger.WARNING)); print(b.num_DLA_cores)"` | Integer > 0 |
| T-03.2: DLA FP16/INT8 support | Same command; `platform_has_fast_fp16`, `platform_has_fast_int8` | Both `True` |
| T-03.3: Engine deserialized + context created | `runtime.deserialize_cuda_engine()` + `create_execution_context()` on DLA | No error; context valid |
| T-03.4: DLA benchmark executed | Timed inference loop (warmup + 100 iterations) | `mean_ms` and `fps` recorded |
| T-03.5: DLA vs GPU comparison (recommended) | Side-by-side benchmark | Comparison table present |

#### 3.1.5 Required Evidence Artifacts
- `dla_benchmark.csv` — latency/FPS measurements
- `num_DLA_cores` output log (>0)
- Engine deserialization + context creation log
- Optional: DLA vs GPU comparison table

#### 3.1.6 Contingency if No DLA Hardware Available
- **Document limitation:** Record `num_DLA_cores == 0` in validation report
- **Fallback validation:** Verify GPU-only INT8 path meets latency targets
- **Create follow-up:** `track-b-gap-01-dla-deferred` for future AGX Orin access

---

### WORK-02: Native INT8 Calibration Cache Validation on ARM64
**Gap:** GAP-02 | **Gate:** Track B Gate 2 | **DoD:** T-02

#### 3.2.1 Objective
Execute both entropy and percentile INT8 calibration methods natively on ARM64 Jetson Orin, verify `.calib` cache generation and cache-hit on re-run, and confirm rtol < 1e-2 vs ONNX Runtime for both engines.

#### 3.2.2 Trigger Condition
CloudJetson access delayed > 72 hours OR calibration cache validation fails on provisioned instance.

#### 3.2.3 Work Item Specification

| Field | Value |
|-------|-------|
| **Task ID** | `track-b-gap-02-native-int8-cache` |
| **Assignee** | `ml-engineer` (or `developer` with Jetson access) |
| **Priority** | **P0 — Blocks Release** |
| **Estimated Effort** | 6–8 hours on target (calibration takes time) |
| **Dependencies** | Physical Jetson Orin + calibration dataset (`data/calibration/` ≥100 samples) |
| **Blocking** | T-02 sign-off; Track B Gate 2 PASS |

#### 3.2.4 Acceptance Criteria (from T-02 DoD)

| Criterion | Verification Method | Pass Threshold |
|-----------|---------------------|----------------|
| T-02.1: Entropy calibration runs | `export_tensorrt.py --int8 --calib_method entropy --calib_batches 32 --calib_batch_size 32 --benchmark --model_name audio_classifier_entropy` | Engine file exists; exit code 0 |
| T-02.2: Percentile calibration runs | `export_tensorrt.py --int8 --calib_method percentile --calib_percentile 99.9 --calib_batches 32 --calib_batch_size 32 --benchmark --model_name audio_classifier_percentile` | Engine file exists; exit code 0 |
| T-02.3: Native `.calib` cache written | `ls -la tensorrt_models/*.calib` after first run | `.calib` file present, non-zero |
| T-02.4: Cache hit on second run | Re-run same command; log shows "Loaded calibration cache from" | Cache loaded; no recomputation |
| T-02.5: Algorithm comparison documented | `verify_tensorrt_engine(engine, onnx, test_input, rtol=1e-2)` for both | Comparison table present |
| T-02.6: rtol < 1e-2 for both engines | `verify_tensorrt_engine` with `rtol=1e-2` | `rel_diff < 1e-2` for both (PASS printed) |

#### 3.2.5 Required Evidence Artifacts
- `audio_classifier_entropy.engine` + `audio_classifier_entropy.calib`
- `audio_classifier_percentile.engine` + `audio_classifier_percentile.calib`
- Verification logs showing `rel_diff < 1e-2` for both methods
- Cache-hit log on second run

#### 3.2.6 Contingency if Calibration Dataset Unavailable
- **Generate synthetic calibration data:** Use `torch.randn` with same shape as training data
- **Document deviation:** Record synthetic data usage in validation report
- **Create follow-up:** `track-b-gap-02-real-calibration-data` for production dataset

---

### WORK-03: ARM64 sm_87 Native TensorRT Engine Build & Benchmark
**Gap:** GAP-03 | **Gate:** Track B Gate 3 | **DoD:** T-05 (partial)

#### 3.3.1 Objective
Build `libtrajectory_kernels.so` natively for ARM64 sm_87, verify CUDA backend activates (`backend == "cuda"`), export FP16/INT8 TensorRT engines, and run performance benchmarks.

#### 3.3.2 Trigger Condition
CloudJetson access delayed > 72 hours OR cross-compiled artifacts fail validation on target.

#### 3.3.3 Work Item Specification

| Field | Value |
|-------|-------|
| **Task ID** | `track-b-gap-03-arm64-engine-build` |
| **Assignee** | `cuda-engineer` (or `developer` with Jetson access) |
| **Priority** | **P0 — Blocks Release** |
| **Estimated Effort** | 3–4 hours on target |
| **Dependencies** | Physical Jetson Orin + CUDA 12.x + JetPack 6.x |
| **Blocking** | T-05 sign-off (instant-run); Track B Gate 3 PASS |

#### 3.3.4 Acceptance Criteria (from T-03/T-05 DoD)

| Criterion | Verification Method | Pass Threshold |
|-----------|---------------------|----------------|
| ARM64 architecture confirmed | `uname -m` | `aarch64` |
| sm_87 compute capability | `nvidia-smi --query-gpu=compute_cap --format=csv` | `8.7` |
| Native `.so` is aarch64 | `file libtrajectory_kernels.so` | `ELF 64-bit LSB shared object, ARM aarch64` |
| CUDA backend active | `from trajectory_bindings import get_trajectory_backend; print(backend)` | `cuda` (not `python_fallback`) |
| FP16 engine builds + benchmarks | `export_tensorrt.py --fp16 --benchmark` | Engine exists; latency recorded |
| INT8 engines build + benchmarks | `export_tensorrt.py --int8 --calib_method percentile --benchmark` | Both engines exist; latency recorded |

#### 3.3.5 Required Evidence Artifacts
- `uname -m` + `nvidia-smi` output
- `file libtrajectory_kernels.so` output
- `get_trajectory_backend()` log showing `cuda`
- FP16/INT8 engine files + benchmark results

#### 3.3.6 Contingency if Native Build Fails
- **Verify CUDA toolkit:** `nvcc --version` matches JetPack version
- **Check CMake config:** `CMAKE_CUDA_ARCHITECTURES=87` in `build_cuda.sh`
- **Fallback:** Cross-compile on Linux x86_64 host using `cmake/toolchain_jetson_orin.cmake` (documented in `DEPLOYMENT_ARM64_SM87.md`)
- **Create follow-up:** `track-b-gap-03-cross-compile-fallback` for CI integration

---

### WORK-04: Power/Thermal Profiling at MAXN (tegrastats, nvpmodel)
**Gap:** GAP-04 | **Gate:** Track B Gate 4 | **DoD:** T-04

#### 3.4.1 Objective
Set Jetson Orin to MAXN power mode (`nvpmodel -m 0`), run sustained load for 60+ seconds while capturing `tegrastats` at 1Hz, verify zero thermal throttling events, and confirm peak temperature ≤ 85°C.

#### 3.4.2 Trigger Condition
CloudJetson access delayed > 72 hours OR cloud instance lacks `nvpmodel`/`tegrastats` access (container limitations).

#### 3.4.3 Work Item Specification

| Field | Value |
|-------|-------|
| **Task ID** | `track-b-gap-04-power-thermal-maxn` |
| **Assignee** | `hardware-validator` (requires `sudo` on Jetson) |
| **Priority** | **P0 — Blocks Release** |
| **Estimated Effort** | 2–3 hours on target (including 60s sustained load) |
| **Dependencies** | Physical Jetson Orin + `sudo` access + bare-metal (not container) |
| **Blocking** | T-04 sign-off; Track B Gate 4 PASS |

#### 3.4.4 Acceptance Criteria (from T-04 DoD)

| Criterion | Verification Method | Pass Threshold |
|-----------|---------------------|----------------|
| T-04.1: MAXN mode applied | `sudo nvpmodel -m 0` then `nvpmodel -q` | Reports MAXN / mode 0 |
| T-04.2: tegrastats monitoring active | `sudo tegrastats --interval 1000 --logfile profiling/tegrastats_power_thermal.log --strlen 0 &` during load | PID running; log grows |
| T-04.3: No thermal throttling | Parse log for `THROTTLE` events and GR3D_FREQ | No throttle events; freq stable at max |
| T-04.4: Peak temp ≤ 85°C | Parse thermal zones in log | All zones ≤ 85000 (milli°C) |
| T-04.5: Log retained as evidence | `profiling/tegrastats_power_thermal.log` present | Non-empty; full load window captured |

#### 3.4.5 Required Evidence Artifacts
- `nvpmodel -q` output (MAXN confirmed)
- `profiling/tegrastats_power_thermal.log` (full 60s+ capture)
- `profiling/tegrastats_power_thermal.csv` (parsed CSV)
- Statement: "No throttle events observed during sustained load window"

#### 3.4.6 Contingency if Container/VM Limits tegrastats
- **Request bare-metal access:** CloudJetson provides bare-metal; containers may lack `/sys/class/thermal`
- **Alternative:** Use `tegrastats` on host if available via CloudJetson console
- **Document limitation:** Record container vs bare-metal in validation report
- **Create follow-up:** `track-b-gap-04-baremetal-thermal` for dedicated hardware run

---

### WORK-05: End-to-End ARM64 Deploy Package + Instant Run
**Gap:** GAP-05 | **Gate:** Track B Gate 5 | **DoD:** T-05

#### 3.5.1 Objective
Assemble deploy package with all artifacts (`libtrajectory_kernels.so`, `.engine` files, `.calib` files, `trajectory_bindings.py`, `trajectory_kernels.cuh`), generate `MANIFEST.txt` with SHA256 per artifact, verify `sha256sum -c MANIFEST.txt` passes, create package tarball + `.sha256`, and validate instant run (backend `cuda`, inference without rebuild).

#### 3.5.2 Trigger Condition
CloudJetson access delayed > 72 hours OR prior gates (1-4) complete but package assembly fails.

#### 3.5.3 Work Item Specification

| Field | Value |
|-------|-------|
| **Task ID** | `track-b-gap-05-deploy-package-instant-run` |
| **Assignee** | `devops` (or `developer` with Jetson access) |
| **Priority** | **P0 — Blocks Release** |
| **Estimated Effort** | 2–3 hours on target (after Gates 1-4 artifacts exist) |
| **Dependencies** | All prior gate artifacts: `.so` (Gate 3), `.engine`/`.calib` (Gate 2), tegrastats log (Gate 4) |
| **Blocking** | T-05 sign-off; Track B Gate 5 PASS; Project stop condition |

#### 3.5.4 Acceptance Criteria (from T-05 DoD)

| Criterion | Verification Method | Pass Threshold |
|-----------|---------------------|----------------|
| T-05.1: MANIFEST.txt with SHA256 | `deploy_package/MANIFEST.txt` lists all artifacts with 64-hex SHA256 | Every artifact listed |
| T-05.2: Manifest verification passes | `cd deploy_package && sha256sum -c MANIFEST.txt` | All lines `OK`; exit code 0 |
| T-05.3: Package tarball + `.sha256` verified | `sha256sum -c q250-v3-opti-gpu-<date>.tar.gz.sha256` | `OK`; exit code 0 |
| T-05.4: Instant run verified | Extract package → `python3 -c "from trajectory_bindings import get_trajectory_backend; ..."` + engine deserialize + inference | Backend prints `cuda`; engine deserializes; inference completes without rebuild |

#### 3.5.5 Required Evidence Artifacts
- `deploy_package/MANIFEST.txt`
- `sha256sum -c MANIFEST.txt` output (all OK)
- Package tarball `.sha256` verification output
- Instant-run log: backend `cuda` + successful inference + no rebuild

#### 3.5.6 Contingency if Artifacts Missing from Prior Gates
- **Re-run prior gates:** Execute WORK-01 through WORK-04 to generate missing artifacts
- **Document partial package:** Note which artifacts are placeholder vs validated
- **Create follow-up:** `track-b-gap-05-complete-package` after all gates PASS

---

## 4. Cross-Gap Dependency Graph

```mermaid
graph TD
    A[CloudJetson Access] --> B{Gate 1: DLA}
    A --> C{Gate 2: Native INT8 Cache}
    A --> D{Gate 3: ARM64 Engine Build}
    A --> E{Gate 4: Power/Thermal}
    A --> F{Gate 5: Deploy Package}
    
    B -->|PASS| F
    C -->|PASS| F
    D -->|PASS| F
    E -->|PASS| F
    
    C -->|provides .calib| F
    D -->|provides .so| F
    B -->|provides DLA benchmark| F
    E -->|provides thermal log| F
    
    style A fill:#ffeb3b,stroke:#f57f17
    style F fill:#4caf50,stroke:#1b5e20,color:#fff
```

**Key Insight:** Gate 5 (Deploy Package) **depends on all prior gates' artifacts**. If CloudJetson is delayed, **all 5 work items must execute sequentially on the same physical Jetson Orin** to produce a complete, verifiable deploy package.

---

## 5. CloudJetson Delay Contingency Plans

### 5.1 Delay Thresholds & Escalation

| Delay Duration | Action | Responsible |
|----------------|--------|-------------|
| **0–24 hours** | Monitor CloudJetson provisioning; retry with backoff | `devops` |
| **24–48 hours** | Try secondary provider (Seeed Studio Orin NX 16GB via `provision_seeed.sh`) | `devops` |
| **48–72 hours** | Execute local Jetson Orin validation (if physical hardware available) | `hardware-validator` |
| **>72 hours** | **Create all 5 follow-up work items** as Kanban tasks; assign to available Jetson owners | `architect` → `kanban_create` |

### 5.2 Alternative Hardware Access Strategies

| Strategy | Description | Pros | Cons | Status |
|----------|-------------|------|------|--------|
| **Seeed Studio Cloud** | Orin NX 16GB @ ~$1.20/hr via `provision_seeed.sh` | Lower cost; script ready | Only 1 DLA core (NX); 16GB RAM | Script ready; API unverified |
| **Local Jetson Orin** | Physical AGX Orin/NX on-site | Full control; no network latency | Requires hardware procurement | **Procurement blocked** (per ADR-2026-11-28-001) |
| **NVIDIA DGX Cloud** | Enterprise-grade ARM64 instances | Guaranteed availability | High cost; enterprise contract needed | Not evaluated |
| **Jetson Orin Emulation** | QEMU aarch64 + GPU passthrough | No hardware cost | No real DLA; no thermal; not production-representative | **Not acceptable for DoD** |

### 5.3 Minimum Viable Validation (If Only Orin NX 16GB Available)

If only Orin NX 16GB (1 DLA core) is accessible via Seeed Studio:

| Gate | Impact | Mitigation |
|------|--------|------------|
| Gate 1 (DLA) | 1 DLA core vs 2 (AGX) | Document core count; validation still valid |
| Gate 2 (INT8 Cache) | No impact | Full validation possible |
| Gate 3 (ARM64 Engine) | 16GB vs 64GB RAM | Reduce calibration batch size if OOM |
| Gate 4 (Power/Thermal) | Different thermal profile | Document NX thermal limits; still valid |
| Gate 5 (Package) | No impact | Full package assembly possible |

> **Decision:** Orin NX 16GB is **acceptable for Track B DoD** with documented hardware differences. AGX Orin 64GB preferred for production-parity thermal/DLA validation.

---

## 6. Kanban Task Creation Template

When CloudJetson delay exceeds 72 hours, the Architect creates these 5 tasks via `kanban_create`:

```yaml
# WORK-01: DLA Execution
- title: "Track B Gate 1: DLA Execution Validation on Jetson Orin"
  assignee: "hardware-validator"
  body: |
    Validate DLA hardware presence, engine deserialization, forced DLA execution context, and benchmark.
    See docs/TRACK_B_HARDWARE_GAPS_FOLLOWUP_WORK_ITEMS.md WORK-01 for full spec.
    Acceptance: T-03.1 through T-03.5 PASS with evidence artifacts.
  parents: [t_02d9e381]
  priority: 100
  skills: ["jetson-validation"]

# WORK-02: Native INT8 Cache
- title: "Track B Gate 2: Native INT8 Calibration Cache Validation on ARM64"
  assignee: "ml-engineer"
  body: |
    Execute entropy + percentile INT8 calibration natively on ARM64 Jetson Orin.
    Verify .calib cache generation, cache-hit on re-run, rtol < 1e-2 vs ONNX Runtime.
    See docs/TRACK_B_HARDWARE_GAPS_FOLLOWUP_WORK_ITEMS.md WORK-02 for full spec.
    Acceptance: T-02.1 through T-02.6 PASS with evidence artifacts.
  parents: [t_02d9e381]
  priority: 95
  skills: ["tensorrt-calibration"]

# WORK-03: ARM64 Engine Build
- title: "Track B Gate 3: ARM64 sm_87 Native TensorRT Engine Build & Benchmark"
  assignee: "cuda-engineer"
  body: |
    Build libtrajectory_kernels.so natively for ARM64 sm_87.
    Verify CUDA backend active, export FP16/INT8 engines, run benchmarks.
    See docs/TRACK_B_HARDWARE_GAPS_FOLLOWUP_WORK_ITEMS.md WORK-03 for full spec.
    Acceptance: ARM64 aarch64, sm_87, backend=cuda, engines benchmarked.
  parents: [t_02d9e381]
  priority: 90
  skills: ["cuda-kernel-development"]

# WORK-04: Power/Thermal
- title: "Track B Gate 4: MAXN Power/Thermal Profiling (tegrastats, nvpmodel)"
  assignee: "hardware-validator"
  body: |
    Set MAXN mode, capture 60s tegrastats at 1Hz during sustained load.
    Verify zero throttle events, peak temp <= 85C.
    See docs/TRACK_B_HARDWARE_GAPS_FOLLOWUP_WORK_ITEMS.md WORK-04 for full spec.
    Acceptance: T-04.1 through T-04.5 PASS with tegrastats log.
  parents: [t_02d9e381]
  priority: 85
  skills: ["jetson-validation"]

# WORK-05: Deploy Package
- title: "Track B Gate 5: ARM64 Deploy Package Creation + Instant Run Verification"
  assignee: "devops"
  body: |
    Assemble deploy package with all artifacts, generate MANIFEST.txt with SHA256,
    verify checksums, create tarball + .sha256, validate instant run (backend=cuda, no rebuild).
    See docs/TRACK_B_HARDWARE_GAPS_FOLLOWUP_WORK_ITEMS.md WORK-05 for full spec.
    Acceptance: T-05.1 through T-05.4 PASS with all evidence artifacts.
  parents: [t_02d9e381]
  priority: 80
  skills: ["deployment-automation"]
```

---

## 7. Evidence Collection Checklist (Reviewer Handoff)

When all 5 work items complete, the reviewer validates against this checklist before `kanban_complete` on T-01~T-05 DoD task:

| Gate | Evidence Required | Collected By | Attached To |
|------|-------------------|--------------|-------------|
| 1 (DLA) | `dla_benchmark.csv`, `num_DLA_cores` log, context creation log | WORK-01 | T-03 task |
| 2 (INT8 Cache) | 2×`.engine`, 2×`.calib`, verification logs (rtol<1e-2), cache-hit log | WORK-02 | T-02 task |
| 3 (ARM64 Engine) | `uname -m`, `nvidia-smi`, `file .so`, backend log, FP16/INT8 benchmarks | WORK-03 | T-05 task |
| 4 (Power/Thermal) | `nvpmodel -q` (MAXN), `tegrastats_*.log`, `tegrastats_*.csv`, throttle-free statement | WORK-04 | T-04 task |
| 5 (Package) | `MANIFEST.txt`, `sha256sum -c` output, package `.sha256`, instant-run log | WORK-05 | T-05 task |

---

## 8. Version History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-06 | Architect (김명진) | Initial creation: 5 follow-up work items mapped to Track B gates and T-01~T-05 DoD |

---

## 9. Approval

- **Architect (김명진):** ⬜ Pending
- **Reviewer (@reviewer):** ⬜ Pending
- **Agora Consensus:** ⬜ Pending (Motion t_6546c377 Action item 5/5)

---

**End of Document**  
*This document serves as the authoritative reference for Track B hardware-dependent gap follow-up work items. When CloudJetson access delay exceeds 72 hours, create the 5 Kanban tasks defined in Section 6 using the templates provided.*