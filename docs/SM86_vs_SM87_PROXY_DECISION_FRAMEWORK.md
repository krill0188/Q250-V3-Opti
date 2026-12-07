# Q250-V3-Opti: sm_86 vs sm_87 Mismatch Analysis for Future Proxy Decisions

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)
**Tenant:** agora-q250-v3-opti
**Motion:** t_460bca0b (Action item 6/6)
**Date:** 2026-12-07
**Author:** Architect (김명진)
**Status:** **AUTHORITATIVE REFERENCE** — For evaluating future cloud GPU proxy candidates

---

## 1. Purpose

This document captures the **architectural mismatch findings** between AWS g5.xlarge (A10G, **sm_86**) and Jetson Orin (**sm_87**) to serve as a **decision framework for future proxy evaluations**. When the team considers using any cloud GPU (H100, A100, T4, L4, future NVIDIA architectures) as a validation proxy for Jetson Orin, this document provides the criteria to assess viability.

**Key Conclusion:** AWS g5.xlarge (sm_86) is **not a valid proxy** for Jetson Orin (sm_87) Target Characteristic DoD validation. The same analytical framework must be applied to any future proxy candidate.

---

## 2. Executive Summary: The Four Irreconcilable Gaps

| # | Gap Category | sm_86 (A10G) | sm_87 (Jetson Orin) | Proxy Viability |
|---|--------------|--------------|---------------------|-----------------|
| **1** | **DLA (Deep Learning Accelerator)** | **Absent** (0 cores) | 1-2 cores (NX: 1, AGX: 2) | ❌ **Hard blocker** — No equivalent on any datacenter GPU |
| **2** | **ARM64 Native Execution** | x86_64 only | Native aarch64 | ❌ **Hard blocker** — Binary/engine incompatibility |
| **3** | **TensorRT Engine Portability** | x86_64 TRT engines | ARM64 TRT engines | ❌ **Hard blocker** — Engines not portable across arch/version |
| **4** | **Power/Thermal Profiling (tegrastats)** | Not available (DC cooled) | Native `tegrastats`, `nvpmodel` | ❌ **Hard blocker** — No equivalent thermal telemetry |

> **Rule:** Any proxy candidate must be evaluated against these four gaps. If **any one** is a hard blocker, the proxy is **invalid for Target Characteristic DoD**.

---

## 3. Detailed Gap Analysis

### 3.1 Gap 1: DLA (Deep Learning Accelerator) Absence

#### Technical Reality
- **A10G (sm_86):** Zero DLA cores. `builder.num_DLA_cores == 0` always.
- **Jetson Orin (sm_87):** Dedicated DLA hardware — NX: 1 core, AGX: 2 cores.
- **No datacenter GPU has DLA.** DLA is exclusive to Jetson Orin, Xavier, and Thor SoCs.

#### Validation Impact
| Track B Gate | Requirement | Why Proxy Fails |
|--------------|-------------|-----------------|
| Gate 1 | DLA execution context creation, forced DLA inference, fallback logging | No DLA hardware exists on any cloud GPU |

#### Future Proxy Assessment
```python
def assess_dla_viability(candidate_gpu: str) -> ProxyVerdict:
    """
    NO cloud GPU (H100, A100, T4, L4, A10G, H200, B200) has DLA.
    DLA is ONLY on: Jetson Orin, Jetson Xavier, Drive Thor.
    """
    if candidate_gpu in DATACENTER_GPUS:
        return ProxyVerdict.BLOCKED  # Hard blocker
    elif candidate_gpu in JETSON_SOCS:
        return ProxyVerdict.VIABLE   # Only actual Jetson hardware works
```

#### Mitigation Status: **NONE** — Cannot be de-risked on any proxy. Requires physical Jetson Orin.

---

### 3.2 Gap 2: ARM64 Architecture Incompatibility

#### Technical Reality
| Property | sm_86 (A10G) | sm_87 (Jetson Orin) |
|----------|--------------|---------------------|
| **CPU ISA** | x86_64 (Intel/AMD) | ARM64 aarch64 |
| **ELF Class** | ELFCLASS64 (x86_64) | ELFCLASS64 (ARM aarch64) |
| **CUDA Driver** | x86_64 Linux | ARM64 Linux (JetPack) |
| **glibc/ABI** | x86_64 System V | ARM64 AAPCS64 |

#### Binary Incompatibility Consequences
```bash
# Cross-compiled .so on x86_64 → ARM64 fails at runtime:
$ file libtrajectory_kernels.so
libtrajectory_kernels.so: ELF 64-bit LSB shared object, x86-64  # WRONG

$ python3 -c "import trajectory_bindings"
OSError: libtrajectory_kernels.so: wrong ELF class: ELFCLASS64  # Architecture mismatch

# TensorRT engine portability:
$ trtexec --loadEngine=audio_classifier_fp16.engine  # Built on x86_64
[E] Engine deserialization failed: incompatible architecture
```

#### Validation Impact
| Track B Gate | Requirement | Why Proxy Fails |
|--------------|-------------|-----------------|
| Gate 3 | Native ARM64 `libtrajectory_kernels.so`, `backend == "cuda"` | Cross-compiled binaries fail at runtime |
| Gate 5 | ARM64 deploy package with SHA256 manifest, instant run | Artifacts are architecture-specific |

#### Future Proxy Assessment
```python
def assess_arm64_viability(candidate_gpu: str) -> ProxyVerdict:
    """
    Only ARM64 hosts can produce valid ARM64 artifacts.
    Cloud ARM64 instances exist (AWS Graviton, Ampere Altra) but:
    - No NVIDIA GPU on ARM64 cloud instances (as of 2026)
    - Jetson Orin is the ONLY ARM64 + NVIDIA GPU combination
    """
    if candidate_gpu in DATACENTER_GPUS:  # All x86_64 attached
        return ProxyVerdict.BLOCKED
    elif candidate_gpu == "jetson-orin-cloud":  # CloudJetson, Lambda Labs (if available)
        return ProxyVerdict.VIABLE  # Actual ARM64 + sm_87
```

#### Mitigation Status: **NONE** — Native ARM64 build mandatory. Cross-compilation not supported for CUDA kernels.

---

### 3.3 Gap 3: TensorRT Engine Non-Portability

#### Technical Reality
TensorRT engines (`.engine`) and calibration caches (`.calib`) are **not portable** across:
- **CPU Architecture:** x86_64 ↔ ARM64
- **TensorRT Version:** 8.x ↔ 9.x, or patch versions
- **CUDA Version:** 11.x ↔ 12.x
- **Compute Capability:** sm_86 ↔ sm_87
- **JetPack Version:** Different JetPack = different TRT/CUDA stack

#### Engine Generation Requirements
```bash
# On Jetson Orin (REQUIRED):
export_tensorrt.py --int8 --calib_method percentile --calib_percentile 99.9
# Produces: audio_classifier_percentile.engine + audio_classifier_percentile.calib

# On AWS g5.xlarge (sm_86) — INVALID for Orin:
export_tensorrt.py --int8 --calib_method percentile --calib_percentile 99.9
# Produces: x86_64 engine + x86_64 cache → CANNOT RUN on Orin
```

#### Calibration Cache Specifics
- **Format:** Proprietary binary format tied to TRT version + architecture
- **Round-trip:** Cache generated on x86_64 cannot be loaded on ARM64
- **Hash matching:** SHA256 of `.engine` only matches if generated on identical stack

#### Validation Impact
| Track B Gate | Requirement | Why Proxy Fails |
|--------------|-------------|-----------------|
| Gate 2 | Native INT8 calibration cache regeneration, rtol < 1e-2 | Cache/engine from proxy is architecturally incompatible |

#### Future Proxy Assessment
```python
def assess_trt_engine_viability(candidate_gpu: str, target: str = "jetson-orin-sm87") -> ProxyVerdict:
    """
    TensorRT engines are NEVER portable across architecture boundaries.
    Even same-architecture (x86_64) engines may fail across TRT/CUDA versions.
    """
    if candidate_gpu.arch != target.arch:  # x86_64 vs ARM64
        return ProxyVerdict.BLOCKED
    if candidate_gpu.trt_version != target.trt_version:
        return ProxyVerdict.HIGH_RISK  # Version skew = likely failure
    if candidate_gpu.compute_cap != target.compute_cap:  # sm_86 vs sm_87
        return ProxyVerdict.HIGH_RISK  # PTX/JIT target mismatch
    return ProxyVerdict.CONDITIONAL  # Only if ALL match exactly
```

#### Mitigation Status: **REGENERATE ON TARGET** — Always rebuild engines and caches on Jetson Orin.

---

### 3.4 Gap 4: Power/Thermal Profiling (tegrastats) Absence

#### Technical Reality
| Tool | sm_86 (A10G, DC) | sm_87 (Jetson Orin, Edge) |
|------|------------------|---------------------------|
| **tegrastats** | ❌ Not available | ✅ Native, 1Hz+ sampling |
| **nvpmodel** | ❌ Not available | ✅ MAXN/15W/30W/50W modes |
| **Thermal Zones** | ❌ No exposure | ✅ CPU/GPU/SoC/VDD_IN/VDD_GPU |
| **Throttle Detection** | ❌ DC cooling masks it | ✅ Real-time throttle events |
| **Power Rails** | ❌ Not exposed | ✅ Per-rail mW measurement |

#### Validation Protocol (Gate 4)
```bash
# ONLY executable on Jetson Orin:
sudo nvpmodel -m 0                    # Set MAXN mode
sudo tegrastats --interval 1000 \     # 1Hz sampling
    --logfile profiling/tegrastats_60s.log \
    --strlen 0 &
sleep 60                              # 60 second sustained load
# Parse: 0 THROTTLE events, peak temp ≤ 85°C, CSV export
```

#### Why Data Center GPUs Cannot Substitute
- **Thermal Design:** A10G in g5.xlarge has enterprise cooling (liquid/forced air, ~300W TDP stable)
- **No Throttling:** Datacenter GPUs rarely throttle under sustained load
- **No Power Modes:** Fixed TDP, no `nvpmodel` equivalent
- **No Edge Thermal Profile:** Jetson Orin passive/active cooling behaves fundamentally differently

#### Future Proxy Assessment
```python
def assess_thermal_viability(candidate_gpu: str) -> ProxyVerdict:
    """
    tegrastats/nvpmodel are Jetson-specific tools.
    Datacenter GPUs expose nvidia-smi power/temp but:
    - No thermal throttle events under normal DC operation
    - No configurable power modes (nvpmodel)
    - No per-rail power measurement
    - Different thermal solution (active DC vs passive edge)
    """
    if candidate_gpu in DATACENTER_GPUS:
        return ProxyVerdict.BLOCKED  # Cannot replicate edge thermal behavior
    elif candidate_gpu in JETSON_SOCS:
        return ProxyVerdict.VIABLE
```

#### Mitigation Status: **NONE** — Edge thermal characterization requires physical Jetson hardware.

---

## 4. Proxy Evaluation Framework

### 4.1 Decision Matrix for Future Proxy Candidates

When evaluating ANY cloud GPU as a potential proxy for Jetson Orin (sm_87), apply this framework:

```mermaid
flowchart TD
    A[New Proxy Candidate] --> B{Has DLA?}
    B -->|No| C[HARD BLOCKER - Reject for Target DoD]
    B -->|Yes| D{ARM64 Native?}
    D -->|No| C
    D -->|Yes| E{TRT Engine Portable?}
    E -->|No| C
    E -->|Yes| F{tegrastats/nvpmodel?}
    F -->|No| C
    F -->|Yes| G[VIABLE PROXY - Rare]
    
    style C fill:#ff5252,color:#fff
    style G fill:#4caf50,color:#fff
```

### 4.2 Proxy Candidate Assessment Template

| Candidate | Architecture | DLA | ARM64 Native | TRT Engine Portable | tegrastats | Verdict |
|-----------|-------------|-----|--------------|---------------------|------------|---------|
| **AWS g5.xlarge (A10G, sm_86)** | x86_64 | ❌ | ❌ | ❌ | ❌ | **BLOCKED** |
| **AWS p4d.24xlarge (A100, sm_80)** | x86_64 | ❌ | ❌ | ❌ | ❌ | **BLOCKED** |
| **AWS p5.48xlarge (H100, sm_90)** | x86_64 | ❌ | ❌ | ❌ | ❌ | **BLOCKED** |
| **Lambda Labs H100** | x86_64 | ❌ | ❌ | ❌ | ❌ | **BLOCKED** |
| **RunPod A100/H100** | x86_64 | ❌ | ❌ | ❌ | ❌ | **BLOCKED** |
| **CloudJetson Orin AGX** | ARM64 | ✅ 2 cores | ✅ | ✅ (native) | ✅ | **VIABLE** |
| **Seeed Studio Orin NX** | ARM64 | ✅ 1 core | ✅ | ✅ (native) | ✅ | **VIABLE** |
| **Future: AWS Graviton + GPU?** | ARM64 | ❌ (likely) | ✅ | ❌ | ❌ | **BLOCKED** |

> **Rule:** Only **actual Jetson Orin hardware** (cloud or physical) passes all four criteria.

---

## 5. What CAN Be Validated on sm_86 (Track A — Functional DoD)

Despite the four hard blockers for Target DoD, sm_86 **does** validate ~80% Functional DoD:

| Gate | Validation Area | sm_86 Coverage | Evidence |
|------|-----------------|----------------|----------|
| 1 | Lint & Format | ✅ 100% | ruff/black/isort/mypy |
| 2 | Unit Tests (CPU) | ✅ 100% | 195 tests pass |
| 3 | MAVLink Generation | ✅ 100% | 5 msg IDs + 5 classes |
| 4 | Docker Build | ✅ 100% (x86_64) | Image builds, digest |
| 5 | Docker Compose | ✅ 100% | Config validates |
| 6 | CUDA Kernel Logic | ⚠️ Algorithmic only | sm_86 compile + 12 ctest PASS |
| 7 | TRT FP16 Export Logic | ⚠️ Algorithmic only | FP16 engine builds, benchmarks |
| 8 | TRT INT8 Calibration Math | ⚠️ Algorithmic only | Entropy vs percentile comparison |

> **Key Distinction:** Gates 6-8 on sm_86 validate **algorithmic correctness** (kernel logic, calibration math, API usage) but **NOT** target-specific behavior (DLA, ARM64 execution, thermal, native cache).

---

## 6. Cross-Track Signal: What De-Risks What

| Track A Gate (sm_86) | De-Risks Track B Gate (sm_87) | How |
|---------------------|------------------------------|-----|
| Gate 6: CUDA Build sm_86 | Gate 3: ARM64 Engine Build | Validates kernel logic, CMake config, symbol integrity |
| Gate 7: TRT FP16 Export | Gate 3: ARM64 FP16 Benchmarks | Validates `export_tensorrt.py` FP16 path, ONNX→TRT conversion |
| Gate 8: TRT INT8 Comparison | Gate 2: Native INT8 Cache | Validates calibration algorithms, comparison logic, rtol thresholds |
| Gates 1-5: CI Pipeline | Gate 6: Full Integration | Validates lint, tests, MAVLink, Docker — arch-independent prerequisites |

---

## 7. Hard-Blocker Gates: Track B ONLY (No Proxy Substitute)

| Track B Gate | Hardware Requirement | Why No Proxy Works |
|--------------|---------------------|-------------------|
| **Gate 1: DLA Execution** | Physical DLA cores | No cloud GPU has DLA |
| **Gate 2: Native INT8 Cache** | ARM64 TRT + JetPack | Cache/engine arch-bound |
| **Gate 3: ARM64 Execution** | Native aarch64 + sm_87 | Cross-compile fails at runtime |
| **Gate 4: MAXN Thermal** | tegrastats + nvpmodel | DC cooling ≠ edge thermal |
| **Gate 5: ARM64 Package** | All artifacts ARM64 native | Package verification target-specific |

---

## 8. Decision History & Precedent

| Date | Decision | Document | Outcome |
|------|----------|----------|---------|
| 2026-11-28 | Jetson Orin procurement | ADR-2026-11-28-001 | Approved; physical hardware blocked |
| 2026-12-06 | Two-Track strategy adoption | ADR-2026-12-06-001 | Consensus: sm_86 not a valid proxy |
| 2026-12-06 | Architectural oversight validation | ARCHITECTURAL_CONSISTENCY_OVERSIGHT... | Validated: 5 gaps → 5 Track B gates |
| 2026-12-06 | Follow-up work items for delay | ADR-2026-12-06-002 | 5 discrete tasks if CloudJetson >72h |

---

## 9. Recommendations for Future Teams

### 9.1 When Evaluating a New Cloud GPU as Proxy
1. **Run the 4-gap checklist** (Section 4.1) — if any hard blocker, reject for Target DoD
2. **Document the assessment** in project ADR with same structure as ADR-2026-12-06-001
3. **Default to Two-Track** — Functional DoD on proxy, Target DoD on Jetson Orin

### 9.2 If Jetson Orin Cloud Access Is Unavailable
- **Do NOT attempt** to substitute with other cloud GPUs for Target DoD
- **Execute follow-up work items** from `docs/TRACK_B_HARDWARE_GAPS_FOLLOWUP_WORK_ITEMS.md`
- **Escalate procurement** for physical Jetson Orin hardware

### 9.3 For New NVIDIA Architectures (Blackwell, Rubin, etc.)
- **Compute capability (sm_XX) ≠ proxy viability** — architecture gaps are structural (DLA, ARM64, tegrastats), not compute-capability-specific
- **Apply the same 4-gap framework** — new datacenter GPUs will still lack DLA, ARM64, tegrastats

---

## 10. Quick Reference: Proxy Decision Checklist

```bash
# For ANY candidate proxy GPU, ask these 4 questions:
# 1. Does it have DLA hardware? (Yes/No) → No = BLOCKED
# 2. Is it ARM64 native with NVIDIA GPU? (Yes/No) → No = BLOCKED  
# 3. Can it produce ARM64 TensorRT engines portable to Jetson Orin? (Yes/No) → No = BLOCKED
# 4. Does it expose tegrastats/nvpmodel for edge thermal profiling? (Yes/No) → No = BLOCKED

# If ALL 4 are Yes → Viable proxy (currently ONLY Jetson Orin cloud instances)
# If ANY 1 is No  → NOT a valid proxy for Target Characteristic DoD
```

---

## 11. Related Documents

| Document | Purpose |
|----------|---------|
| `docs/SM86_vs_SM87_GAP_ANALYSIS_AND_TWO_TRACK_STRATEGY.md` | Comprehensive gap analysis + Two-Track strategy |
| `docs/ARCHITECTURAL_CONSISTENCY_OVERSIGHT_SM86_SM87_RISK_VALIDATION.md` | Risk validation & consistency verification |
| `docs/TRACK_B_HARDWARE_GAPS_FOLLOWUP_WORK_ITEMS.md` | 5 follow-up work items if CloudJetson delayed |
| `docs/adr/ADR-2026-12-06-001.md` | ADR: Two-Track strategy adoption |
| `docs/adr/ADR-2026-12-06-002.md` | ADR: Track B follow-up work items |
| `HANDOFF_GUIDE.md` | Hardware team handoff with Section 4.1 gap details |
| `docs/T-01_TO_T-05_DOD_ACCEPTANCE_CRITERIA.md` | Exact DoD acceptance criteria per task |

---

## 12. Version History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-07 | Architect (김명진) | Initial creation: proxy decision framework from Agora Action item 6/6 |

---

## 13. Approval

- **Architect (김명진):** ✅ Approved 2026-12-07
- **Agora Consensus:** ✅ Referenced from Motion t_460bca0b Action item 6/6

---

**End of Document**

*This document serves as the authoritative reference for evaluating future cloud GPU proxy candidates for Jetson Orin (sm_87) validation. All four architectural gaps (DLA, ARM64, TensorRT portability, tegrastats) are structural and not specific to A10G/sm_86 — they apply to ANY datacenter GPU. Only actual Jetson Orin hardware (cloud or physical) satisfies Target Characteristic DoD requirements.*