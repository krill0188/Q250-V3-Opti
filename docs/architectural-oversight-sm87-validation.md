# Q250-V3-Opti: Architectural Oversight on sm_87-Specific Validation

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)
**Tenant:** agora-q250-v3-opti
**Task:** t_6e7000cd — Provide architectural oversight on sm_87-specific validation
**Author:** Architect (김명진)
**Date:** 2026-12-07
**Status:** **ADOPTED** — Reference for Track B hardware validation

---

## 1. Executive Summary

This document provides architectural oversight for the four sm_87-specific validation areas that **cannot be de-risked on sm_86 (AWS A10G)** and require physical Jetson Orin hardware:

| Validation Area | Track B Gate | T-01~T-05 DoD | Criticality |
|-----------------|--------------|---------------|-------------|
| **DLA Core Count & Execution** | Gate 1 | T-03 | P0 — Blocks Release |
| **Native INT8 Calibration Cache Format** | Gate 2 | T-02 | P0 — Blocks Release |
| **ARM64 sm_87 TensorRT Engine Compatibility** | Gate 3 | T-05 (partial) | P0 — Blocks Release |
| **Power/Thermal Thresholds (MAXN, tegrastats)** | Gate 4 | T-04 | P0 — Blocks Release |

**Architectural Principle:** These validations are **hardware-bound** — no amount of x86_64 sm_86 testing, cross-compilation, or emulation can substitute for native ARM64 sm_87 execution on physical Jetson Orin silicon.

---

## 2. DLA Core Count & Execution Validation (Gate 1 / T-03)

### 2.1 Hardware Specification

| Jetson Orin Variant | DLA Cores | INT8 TOPS | FP16 TOPS | Notes |
|---------------------|-----------|-----------|-----------|-------|
| **AGX Orin 64GB** | **2** | 170 | 85 | Production target; preferred for validation |
| **AGX Orin 32GB** | 2 | 170 | 85 | Acceptable alternative |
| **Orin NX 16GB** | **1** | 85 | 42 | Acceptable with documented core count difference |
| **Orin NX 8GB** | **0** | — | — | **Not acceptable** for DLA gate |

### 2.2 Validation Requirements (from T-03 DoD)

| Criterion | Verification Method | Pass Threshold |
|-----------|---------------------|----------------|
| T-03.1: DLA hardware detected | `builder.num_DLA_cores` via TensorRT API | **Integer > 0** (AGX: 2, NX 16GB: 1) |
| T-03.2: DLA FP16/INT8 support | `builder.platform_has_fast_fp16`, `platform_has_fast_int8` | Both `True` |
| T-03.3: Engine deserialized + context created | `runtime.deserialize_cuda_engine()` + `create_execution_context()` | No error; context valid |
| T-03.4: DLA benchmark executed | Timed inference loop (warmup + 100 iterations) | `mean_ms` and `fps` recorded |
| T-03.5: DLA vs GPU comparison (recommended) | Side-by-side benchmark | Comparison table present |

### 2.3 Architectural Decisions

1. **DLA Core Count is Non-Negotiable:** If `num_DLA_cores == 0` (Orin NX 8GB), the instance is **invalid for Track B Gate 1**. Document as limitation and create follow-up task for AGX Orin access.

2. **Forced DLA Mode Required:** Engine must be executed with explicit DLA context creation. TensorRT does not auto-fallback to DLA — must verify `create_execution_context()` succeeds on DLA.

3. **Benchmark Methodology:** Use `benchmark_tensorrt_engine()` from `export_tensorrt.py` with DLA execution context. Minimum 100 iterations after 10 warmup runs.

4. **Engine Portability Constraint:** DLA engines **must be built on the target Orin** with matching JetPack/TensorRT version. Cross-compiled or sm_86-built engines will fail deserialization on DLA.

### 2.4 Evidence Artifacts Required

- `dla_benchmark.csv` — latency/FPS measurements (mean_ms, std_ms, min_ms, max_ms, fps)
- `num_DLA_cores` output log (>0)
- Engine deserialization + context creation log
- Optional: DLA vs GPU comparison table

### 2.5 Risk if Skipped

| Risk | Impact | Likelihood |
|------|--------|------------|
| DLA fallback behavior unverified | Production inference falls back to GPU silently, 2-5x latency increase | **High** |
| INT8 quantization accuracy on DLA unknown | Model accuracy drift on edge deployment | **High** |
| DLA power/thermal profile unknown | Thermal throttling during sustained DLA workloads | **Medium** |

---

## 3. Native INT8 Calibration Cache Format (Gate 2 / T-02)

### 3.1 Cache Format Specification

The TensorRT calibration cache (`.calib`) on Jetson Orin uses **ARM64-native binary format** with **version binding**:

```
Cache File: {engine_name}.calib
Version Sidecar: {engine_name}.calib.version
```

**Cache Version String Format:**
```
trt_calib_v1|{calib_method}|{calib_batch_size}|{num_samples}|{network_hash}
```

**Fields:**
- `calib_method`: `entropy` (IInt8EntropyCalibrator2) or `percentile` (IInt8MinMaxCalibrator)
- `calib_batch_size`: Samples per batch (default 32)
- `num_samples`: Total calibration samples (calib_batches × calib_batch_size)
- `network_hash`: First 16 chars of SHA-256 of ONNX model bytes

### 3.2 Calibration Methods

| Method | TensorRT Interface | Use Case | Default |
|--------|-------------------|----------|---------|
| **Entropy** | `IInt8EntropyCalibrator2` | General purpose, KL-divergence minimization | Default CLI |
| **Percentile (99.9%)** | `IInt8MinMaxCalibrator` | **Audio classification** — high dynamic range, outlier preservation | **Production default** |

**Empirical Finding:** On FAN-GHETS24 (drone audio), Percentile 99.9% achieves **F1=1.0** vs Entropy **F1=0.987**.

### 3.3 Validation Requirements (from T-02 DoD)

| Criterion | Verification Method | Pass Threshold |
|-----------|---------------------|----------------|
| T-02.1: Entropy calibration runs | `export_tensorrt.py --int8 --calib_method entropy` | Engine file exists; exit code 0 |
| T-02.2: Percentile calibration runs | `export_tensorrt.py --int8 --calib_method percentile --calib_percentile 99.9` | Engine file exists; exit code 0 |
| T-02.3: Native `.calib` cache written | `ls -la tensorrt_models/*.calib` after first run | `.calib` file present, non-zero size |
| T-02.4: Cache hit on second run | Re-run same command; log shows "Loaded calibration cache from" | Cache loaded; no recomputation |
| T-02.5: Algorithm comparison documented | `verify_tensorrt_engine(engine, onnx, test_input, rtol=1e-2)` for both | Comparison table present |
| T-02.6: rtol < 1e-2 for both engines | `verify_tensorrt_engine` with `rtol=1e-2` | `rel_diff < 1e-2` for both (PASS printed) |

### 3.4 Architectural Decisions

1. **Cache NOT Portable Across Architectures:** x86_64 (sm_86) `.calib` files **cannot** be used on ARM64 (sm_87). The cache contains architecture-specific quantization parameters.

2. **Cache NOT Portable Across JetPack Versions:** Different TensorRT versions (e.g., JetPack 5.x vs 6.x) produce incompatible cache formats. Always regenerate on target.

3. **Version Binding is Mandatory:** The `.calib.version` sidecar file **must** be written and validated. Prevents silent cache corruption when model/calibration settings change.

4. **Calibration Dataset Requirements:** Minimum 1024 samples (32 batches × 32 batch_size) from `data/calibration/` with same preprocessing as training.

### 3.5 Evidence Artifacts Required

- `audio_classifier_entropy.engine` + `audio_classifier_entropy.calib`
- `audio_classifier_percentile.engine` + `audio_classifier_percentile.calib`
- Verification logs showing `rel_diff < 1e-2` for both methods
- Cache-hit log on second run ("Loaded calibration cache from...")

### 3.6 Risk if Skipped

| Risk | Impact | Likelihood |
|------|--------|------------|
| Cache corruption on target | Engine builds with wrong quantization ranges → accuracy collapse | **High** |
| Cache version mismatch undetected | Stale cache reused after model change → silent accuracy drift | **Medium** |
| Cross-arch cache reuse attempt | Build fails or produces invalid engine | **High** (if attempted) |

---

## 4. ARM64 sm_87 TensorRT Engine Compatibility (Gate 3 / T-05 Partial)

### 4.1 Compatibility Matrix

| Artifact | Portable Across Arch? | Portable Across JetPack? | Portable Across CUDA? | Build Location |
|----------|----------------------|-------------------------|----------------------|----------------|
| `libtrajectory_kernels.so` (CUDA kernels) | ❌ **No** | ⚠️ Minor version only | ❌ Major version breaks | **Native on Orin** |
| `.engine` (TensorRT) | ❌ **No** | ❌ **No** | ❌ **No** | **Native on Orin** |
| `.calib` (Calibration cache) | ❌ **No** | ❌ **No** | N/A | **Native on Orin** |
| `.onnx` (Model) | ✅ Yes | ✅ Yes | ✅ Yes | Anywhere |
| `trajectory_bindings.py` | ✅ Yes (pure Python) | ✅ Yes | ✅ Yes | Anywhere |

### 4.2 Native Build Requirements

**Target Environment (Jetson Orin):**
- Architecture: `aarch64` (`uname -m`)
- GPU Compute Capability: `8.7` (`nvidia-smi --query-gpu=compute_cap`)
- CUDA Toolkit: 12.x (JetPack 6.x ships this)
- TensorRT: 8.x/9.x (JetPack bundled)
- CMake: ≥ 3.18

**Build Command:**
```bash
# Native build on Jetson Orin (recommended)
./build_cuda.sh Release

# Cross-compile reference ONLY (not supported for production)
CMAKE_CUDA_ARCHITECTURES=87 cmake -DCMAKE_TOOLCHAIN_FILE=cmake/toolchain_jetson_orin.cmake ...
```

### 4.3 Validation Requirements (from T-03/T-05 DoD)

| Criterion | Verification Method | Pass Threshold |
|-----------|---------------------|----------------|
| ARM64 architecture confirmed | `uname -m` | `aarch64` |
| sm_87 compute capability | `nvidia-smi --query-gpu=compute_cap --format=csv` | `8.7` |
| Native `.so` is aarch64 | `file libtrajectory_kernels.so` | `ELF 64-bit LSB shared object, ARM aarch64` |
| CUDA backend active | `from trajectory_bindings import get_trajectory_backend; print(backend)` | `cuda` (not `python_fallback`) |
| FP16 engine builds + benchmarks | `export_tensorrt.py --fp16 --benchmark` | Engine exists; latency recorded |
| INT8 engines build + benchmarks | `export_tensorrt.py --int8 --calib_method percentile --benchmark` | Both engines exist; latency recorded |

### 4.4 Architectural Decisions

1. **Native Build is Mandatory:** Cross-compilation from x86_64 to ARM64 sm_87 for CUDA kernels is **not supported for production**. The toolchain file exists for CI reference only. Kernel register pressure, PTX/JIT compilation, and shared memory behavior differ between sm_86 and sm_87.

2. **Backend Auto-Select Must Be Verified:** `trajectory_bindings.py` implements automatic fallback: CUDA → Python. On Orin, **must verify** `get_trajectory_backend()[1] == "cuda"`. Python fallback is ~10-20x slower — production failure if undetected.

3. **Engine Regeneration on Target:** Every TensorRT engine (FP16, INT8 entropy, INT8 percentile) **must be built natively on the target Orin** with matching JetPack version. No exceptions.

4. **sm_87-Specific Kernel Tuning:** The 5 trajectory kernels (`geometric_dive`, `spiral_dive`, `sine_dive`, `jink`, `large_num_points_stress`) are compiled with:
   - `-maxrregcount=64` (register pressure optimization for sm_87)
   - `-use_fast_math` (Ampere-specific fast math)
   - `-Xptxas -O3` (PTX assembler optimization)

### 4.5 Evidence Artifacts Required

- `uname -m` + `nvidia-smi` output
- `file libtrajectory_kernels.so` output
- `get_trajectory_backend()` log showing `cuda`
- FP16/INT8 engine files + benchmark results

### 4.6 Risk if Skipped

| Risk | Impact | Likelihood |
|------|--------|------------|
| Cross-compiled `.so` fails at runtime (ELF class mismatch) | Backend falls back to Python (~10-20x slower) | **Certain** if cross-compiled |
| CUDA version skew (sm_86 vs sm_87 PTX) | Kernel launch failures, incorrect results | **High** |
| TensorRT engine arch mismatch | Deserialization failure, `create_execution_context()` returns null | **Certain** if sm_86 engine used |

---

## 5. Power/Thermal Thresholds — MAXN Mode & tegrastats (Gate 4 / T-04)

### 5.1 Power Mode Specification

| nvpmodel Mode | TDP | Use Case | Track B Requirement |
|---------------|-----|----------|---------------------|
| **Mode 0: MAXN** | **Uncapped (max performance)** | **Production validation, peak benchmarking** | **MANDATORY** |
| Mode 1: 50W | 50W | Balanced | Optional |
| Mode 2: 30W | 30W | Power-constrained | Optional |
| Mode 3: 15W | 15W | Ultra-low power | Optional |

**Command:** `sudo nvpmodel -m 0` then verify with `nvpmodel -q` → must report `MAXN` / `mode 0`.

### 5.2 Thermal Thresholds

| Metric | Threshold | Measurement | Action if Exceeded |
|--------|-----------|-------------|---------------------|
| **Peak Temperature** | **≤ 85°C** (85000 millicelsius) | `/sys/class/thermal/thermal_zone*/temp` | FAIL — thermal design inadequate |
| **Throttle Events** | **0 events** during 60s sustained load | `tegrastats` log: `THROTTLE` flag | FAIL — thermal throttling detected |
| **GPU Frequency Stability** | GR3D_FREQ at max during load | `tegrastats` log: `GR3D_FREQ` | WARN if throttling observed |

**Thermal Zones on Jetson Orin:** GPU, CPU, SOC, CV0, CV1, CV2, etc. All zones must stay ≤ 85°C.

### 5.3 tegrastats Monitoring Protocol

```bash
# Start monitoring at 1Hz (1000ms interval)
sudo tegrastats --interval 1000 --logfile profiling/tegrastats_power_thermal.log --strlen 0 &
TEGRA_PID=$!

# Run sustained load for 60+ seconds (benchmark, DLA inference, kernel tests)
# ...

# Stop monitoring
sudo pkill -f tegrastats
```

**Log Format:** CSV-parseable output with timestamps, power rails (VDD_GPU, VDD_CPU, VDD_SOC), frequencies, temperatures, and throttle flags.

### 5.4 Validation Requirements (from T-04 DoD)

| Criterion | Verification Method | Pass Threshold |
|-----------|---------------------|----------------|
| T-04.1: MAXN mode applied | `sudo nvpmodel -m 0` then `nvpmodel -q` | Reports MAXN / mode 0 |
| T-04.2: tegrastats monitoring active | `tegrastats --interval 1000 --logfile ...` PID running | Log file grows during load |
| T-04.3: No thermal throttling | Parse log for `THROTTLE` events and GR3D_FREQ | No throttle events; freq stable at max |
| T-04.4: Peak temp ≤ 85°C | Parse thermal zones in log | All zones ≤ 85000 (millicelsius) |
| T-04.5: Log retained as evidence | `profiling/tegrastats_power_thermal.log` present | Non-empty; full load window captured |

### 5.5 Architectural Decisions

1. **BARE METAL REQUIRED:** `tegrastats` and `nvpmodel` require **bare-metal access** to `/sys/class/thermal` and kernel interfaces. Container/VM environments typically lack these. CloudJetson provides bare-metal; verify before provisioning.

2. **60-Second Minimum Sustained Load:** Short bursts (<10s) do not trigger thermal throttling. Must sustain load for **60+ seconds** covering: CUDA kernel benchmarks + TensorRT INT8 inference + DLA execution.

3. **MAXN is Non-Negotiable for Validation:** Lower power modes (15W/30W/50W) mask thermal behavior. Production peak performance validation **must** run at MAXN.

4. **Data Center Cooling Masks Throttling:** AWS g5.xlarge (sm_86) has aggressive liquid cooling — no thermal throttling observed even at 100% GPU. This is **why Track A cannot de-risk Gate 4**.

### 5.6 Evidence Artifacts Required

- `nvpmodel -q` output (MAXN confirmed)
- `profiling/tegrastats_power_thermal.log` (full 60s+ capture)
- `profiling/tegrastats_power_thermal.csv` (parsed CSV)
- Statement: "No throttle events observed during sustained load window"

### 5.7 Risk if Skipped

| Risk | Impact | Likelihood |
|------|--------|------------|
| Thermal throttling in production | Sustained inference latency spikes, frame drops, watchdog resets | **High** (passive-cooled Orin NX) |
| Power mode misconfiguration | Running at 15W instead of MAXN → 3-5x performance loss | **Medium** |
| No thermal baseline for field deployment | Cannot size enclosures, heatsinks, or predict MTBF | **High** |

---

## 6. Cross-Validation Dependency Graph

```mermaid
graph TD
    A[CloudJetson Orin Provisioned] --> B[Gate 1: DLA Execution]
    A --> C[Gate 2: Native INT8 Cache]
    A --> D[Gate 3: ARM64 Engine Build]
    A --> E[Gate 4: Power/Thermal MAXN]
    
    B -->|provides DLA benchmark| F[Gate 5: Deploy Package]
    C -->|provides .engine + .calib| F
    D -->|provides libtrajectory_kernels.so| F
    E -->|provides thermal log| F
    
    F -->|instant run verified| G[Project Stop Condition: T-01~T-05 PASS]
    
    style A fill:#ffeb3b,stroke:#f57f17
    style G fill:#4caf50,stroke:#1b5e20,color:#fff
```

**Key Insight:** Gate 5 (Deploy Package + Instant Run) **depends on all prior gates' artifacts**. If any gate fails, the deploy package is incomplete and instant-run verification will fail.

---

## 7. Contingency Matrix (If Hardware Access Delayed)

| Delay Duration | Action | Responsible |
|----------------|--------|-------------|
| **0–24 hours** | Monitor CloudJetson provisioning; retry with backoff | DevOps |
| **24–48 hours** | Try secondary provider (Seeed Studio Orin NX 16GB via `provision_seeed.sh`) | DevOps |
| **48–72 hours** | Execute local Jetson Orin validation (if physical hardware available) | Hardware Validator |
| **>72 hours** | **Create all 5 follow-up work items** as Kanban tasks (see `docs/TRACK_B_HARDWARE_GAPS_FOLLOWUP_WORK_ITEMS.md`) | Architect → `kanban_create` |

**Orin NX 16GB (1 DLA core) Acceptable With:**
- Documented core count difference (1 vs 2 on AGX)
- Reduced calibration batch size if OOM (16GB vs 64GB RAM)
- Documented NX thermal profile differences

**QEMU Emulation NOT Acceptable:** No real DLA, no thermal, not production-representative.

---

## 8. Reviewer Sign-Off Checklist

Before `kanban_complete` on T-01~T-05 DoD task, reviewer validates:

| Gate | Evidence Required | Collected By | Attached To |
|------|-------------------|--------------|-------------|
| 1 (DLA) | `dla_benchmark.csv`, `num_DLA_cores` log, context creation log | WORK-01 | T-03 task |
| 2 (INT8 Cache) | 2×`.engine`, 2×`.calib`, verification logs (rtol<1e-2), cache-hit log | WORK-02 | T-02 task |
| 3 (ARM64 Engine) | `uname -m`, `nvidia-smi`, `file .so`, backend log, FP16/INT8 benchmarks | WORK-03 | T-05 task |
| 4 (Power/Thermal) | `nvpmodel -q` (MAXN), `tegrastats_*.log`, `tegrastats_*.csv`, throttle-free statement | WORK-04 | T-04 task |
| 5 (Package) | `MANIFEST.txt`, `sha256sum -c` output, package `.sha256`, instant-run log (backend `cuda`) | WORK-05 | T-05 task |

---

## 9. Version History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-07 | Architect (김명진) | Initial architectural oversight: DLA core count, native cache format, ARM64 engine compatibility, thermal thresholds |

---

## 10. Approval

- **Architect (김명진):** ✅ Approved 2026-12-07
- **Reviewer (@reviewer):** ⬜ Pending
- **Agora Consensus:** ⬜ Pending (Motion t_21827bda Action item 5/5)

---

**End of Document**

*This document serves as the authoritative architectural reference for sm_87-specific validation on Jetson Orin. All Track B validation work should reference this document for scope, criteria, and architectural constraints.*