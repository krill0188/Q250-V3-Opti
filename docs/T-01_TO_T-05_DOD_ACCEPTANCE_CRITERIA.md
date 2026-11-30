# Q250-V3-Opti: T-01~T-05 Jetson Orin Target Validation — DoD Acceptance Criteria

**Project:** Q250-V3-Opti (Jetson Orin TensorRT INT8 + CUDA Kernel Optimization)  
**Tenant:** agora-q250-v3-opti  
**Motion:** t_b88cf2f2 (Action item 3/5)  
**Owner:** Reviewer (@reviewer)  
**Purpose:** Exact, measurable acceptance criteria per Definition of Done (DoD) for reviewer sign-off on T-01 through T-05.

---

## 1. Scope & References

| Ref | Artifact | Purpose |
|-----|----------|---------|
| [R1] | `.github/workflows/ci.yml` | 8 Phase 1 Quality Gates (T-01) |
| [R2] | Parent task `t_da38f301` (commit `73cc079`) | CI gate definitions + `generate_gate_results.py` |
| [R3] | `src/deployment/export_tensorrt.py` | INT8 calibrators (entropy `IInt8EntropyCalibrator2`, percentile `IInt8MinMaxCalibrator` @ 99.9), `verify_tensorrt_engine(rtol=1e-3)` |
| [R4] | `deploy_package/validate_target_characteristic_dod.sh` | Track B checks 1-12 (DLA, tegrastats, MANIFEST, benchmarks) |
| [R5] | `deploy_package/README_DEPLOY.md` | Deploy package contents + integrity verification |
| [R6] | `README_JETSON_SSH.md` | Tier 2 on-device validation pipeline + benchmark targets |
| [R7] | `build_cuda.sh` | CUDA kernel build (sm_87 on Orin, Release) |
| [R8] | `deploy_package/user_data_jetson_orin.sh` | MAXN power mode (`nvpmodel -m 0`) |

**Target environment (Tier 2):** Jetson AGX Orin / Orin NX, sm_87, ARM64 aarch64, JetPack 6.x, CUDA 12.x, TensorRT available, DLA present.

**Stop condition (AGENTS.md):** Project stops when all T-01~T-05 DoD verified on the Jetson Orin target. Reviewer sign-off is the gate.

---

## 2. General Sign-Off Rule

A task (T-01~T-05) is **PASS** only when **every** numbered acceptance criterion below is satisfied, verified by the reviewer against real execution output (logs, artifacts, command output), and the required evidence is attached. Warnings/partial-credit are **not** acceptable for sign-off unless explicitly marked "optional". No criterion may be skipped because a cloud runner lacks GPU/TensorRT — on the **Jetson Orin target** those are real hardware and must pass.

---

## 3. Task-by-Task Acceptance Criteria

### T-01 — 8 Phase 1 Quality Gates PASS (Cloud CI)

**Objective:** All 8 CI quality gates succeed on `ubuntu-latest` on every push to `main`, aggregated by the summary job.

**Environment:** GitHub Actions `ubuntu-latest` (cloud). Gates 6-8 are conditional on GPU/TensorRT availability; when unavailable the gate completes (skip) but must not fail.

| # | Exact acceptance criterion | Verification method | Pass threshold |
|---|----------------------------|---------------------|----------------|
| T-01.1 | Gate 1 Lint & Format: `ruff check`, `black --check`, `isort --check-only`, `mypy bridge/ voice/` all clean | CI job `lint` result; `ruff check --output-format=github .` | `success` (0 findings) |
| T-01.2 | Gate 2 Unit Tests (CPU): `bridge/test_bridge.py` and `voice/` tests pass | CI job `test-unit` matrix py3.10 + py3.11 | `success` on both matrix entries |
| T-01.3 | Gate 3 MAVLink Generation: `mavgen` Python + C++ succeeds, `verify_mavlink.py` passes, `voice_control.hpp` + `mavlink_msg_voice_command.hpp` exist | CI job `mavlink-gen` | `success` |
| T-01.4 | Gate 4 Build Docker Image: image builds and pushes to `ghcr.io` on push to `main` | CI job `docker-build` (trigger: push to main) | `success`; image digest present |
| T-01.5 | Gate 5 Docker Compose Validate: `docker compose config -q` passes; required services (`q250-dev`, `px4-sitl`, `mavros2`, `jupyter`, `tensorboard`) present | CI job `docker-compose` | `success` |
| T-01.6 | Gate 6 CUDA Build & Kernel Tests: `nvcc` builds `libtrajectory_kernels.so` (sm_86 cloud); `ctest` runs if GPU present, else compile-only build verified | CI job `cuda-build` | `success` (skip allowed when no GPU) |
| T-01.7 | Gate 7 TensorRT FP16 Export: FP16 `.engine` built when TensorRT available | CI job `tensorrt-fp16` | `success` (skip allowed when no TensorRT) |
| T-01.8 | Gate 8 TensorRT INT8 Calibration Comparison: entropy + percentile both run, `gate_results.json` generated | CI job `tensorrt-int8` + `scripts/generate_gate_results.py` | `success` (skip allowed when no TensorRT) |
| T-01.9 | Summary job: all 8 gates report `success`; no `failure`/`cancelled` | CI job `CI Summary (8 Phase 1 Quality Gates)` | All 8 = `success` |

**Required evidence:** CI run URL/link, `gate_results.json` artifact, summary job log line `All 8 Phase 1 quality gates PASSED`.

---

### T-02 — INT8 Calibration Algorithm Comparison + Native Calibration Cache (rtol < 1e-2)

**Objective:** On Jetson Orin (native ARM64 sm_87), both INT8 calibration methods run, the native `.calib` cache is produced and reused on a second run (cache hit), and TensorRT engine output matches ONNX Runtime within relative tolerance rtol < 1e-2.

**Environment:** Jetson Orin target (Tier 2), TensorRT + pycuda available, calibration dataset present.

| # | Exact acceptance criterion | Verification method | Pass threshold |
|---|----------------------------|---------------------|----------------|
| T-02.1 | Entropy calibration (`--calib_method entropy`, `IInt8EntropyCalibrator2`) runs end-to-end and produces `audio_classifier_entropy.engine` | `export_tensorrt.py --int8 --calib_method entropy --calib_batches 32 --calib_batch_size 32 --benchmark --model_name audio_classifier_entropy` | Engine file exists; exit code 0 |
| T-02.2 | Percentile calibration (`--calib_method percentile --calib_percentile 99.9`, `IInt8MinMaxCalibrator`) runs end-to-end and produces `audio_classifier_percentile.engine` | `export_tensorrt.py --int8 --calib_method percentile --calib_percentile 99.9 --calib_batches 32 --calib_batch_size 32 --benchmark --model_name audio_classifier_percentile` | Engine file exists; exit code 0 |
| T-02.3 | Native calibration cache written: `*.calib` file created on target during first run | `ls -la tensorrt_models/*.calib` after first run | `.calib` file present, non-zero size |
| T-02.4 | Cache hit on second run: re-running same calibration reads `read_calibration_cache()` and skips recomputation | Second `export_tensorrt.py` run with same `--model_name`; log shows "Loaded calibration cache from" | Log confirms cache loaded; no recomputation error |
| T-02.5 | Algorithm comparison documented: entropy vs percentile compared (max relative difference / SNR / MSE recorded for both) | `verify_tensorrt_engine(engine_path, onnx_path, test_input, rtol=1e-2, atol=1e-5)` for both engines | Comparison table present in evidence |
| T-02.6 | rtol < 1e-2: TensorRT engine output vs ONNX Runtime reference — max relative difference < 1e-2 (1%) for **both** entropy and percentile engines | `verify_tensorrt_engine` with `rtol=1e-2` | `rel_diff < 1e-2` for both engines (PASS printed) |

**Required evidence:** Both `.engine` files, both `.calib` files, verification logs showing `rel_diff < 1e-2` for both methods, cache-hit log on second run.

---

### T-03 — DLA cores > 0 + Forced DLA Mode Benchmark

**Objective:** On Jetson Orin, the Deep Learning Accelerator is detected (`builder.num_DLA_cores > 0`), an engine is deserialized and executed on DLA (forced mode), and a benchmark records latency/FPS.

**Environment:** Jetson Orin target, TensorRT available, DLA-capable engine present.

| # | Exact acceptance criterion | Verification method | Pass threshold |
|---|----------------------------|---------------------|----------------|
| T-03.1 | DLA hardware detected: `builder.num_DLA_cores > 0` | `python3 -c "import tensorrt as trt; b=trt.Builder(trt.Logger(trt.Logger.WARNING)); print(b.num_DLA_cores)"` | Integer > 0 printed |
| T-03.2 | DLA capabilities reported: FP16 and INT8 platform support printed | Same command; `platform_has_fast_fp16`, `platform_has_fast_int8` | Both booleans printed |
| T-03.3 | Forced DLA mode: TensorRT engine (`audio_classifier_percentile.engine` or `audio_classifier.engine`) deserialized and execution context created | `runtime.deserialize_cuda_engine(...)` + `engine.create_execution_context()` | Engine loads; context created without error |
| T-03.4 | DLA benchmark executed: latency (ms) and FPS recorded for DLA INT8 inference | Benchmark loop (warmup + timed iterations) using the DLA execution context | Numeric `mean_ms` and `fps` recorded |
| T-03.5 | (Recommended) DLA vs GPU comparison documented | Side-by-side benchmark numbers | Comparison table present |

**Required evidence:** `num_DLA_cores` output (>0), engine deserialization + context creation log, benchmark numbers (mean_ms, fps), optional DLA-vs-GPU comparison.

---

### T-04 — MAXN Power Mode + tegrastats No Throttle

**Objective:** Jetson Orin is set to MAXN power mode and sustained benchmark/validation load shows no thermal or power throttling (tegrastats clean).

**Environment:** Jetson Orin target, `nvpmodel`, `tegrastats`, root/sudo access.

| # | Exact acceptance criterion | Verification method | Pass threshold |
|---|----------------------------|---------------------|----------------|
| T-04.1 | MAXN power mode applied: `sudo nvpmodel -m 0` (MAXN) set and confirmed | `nvpmodel -q` | Reports MAXN / mode 0 |
| T-04.2 | tegrastats monitoring active during load window: `--interval 1000`, log captured to `profiling/tegrastats_power_thermal.log` | `sudo tegrastats --interval 1000 --logfile ... --strlen 0 &` run during benchmark; process alive | `tegrastats` PID running; log file grows |
| T-04.3 | No thermal throttling during sustained load: GR3D/GPU frequency held at max, no `THROTTLE` events, temperature within safe range | Parse `tegrastats_power_thermal.log` for throttle flags and GR3D_FREQ | No throttle events; freq stable at max |
| T-04.4 | Power/thermal log retained as evidence | `profiling/tegrastats_power_thermal.log` present after run | Log file present, non-empty |

**Required evidence:** `nvpmodel -q` output (MAXN), `tegrastats_power_thermal.log`, statement that no throttle events observed during the load window.

---

### T-05 — SHA256/MANIFEST Integrity + Instant Run

**Objective:** Deploy package artifacts are covered by a MANIFEST.txt with per-artifact SHA256, `sha256sum -c MANIFEST.txt` passes, the package tarball + `.sha256` verify, and the package runs instantly on target without rebuild/recalibration.

**Environment:** Jetson Orin target, deploy package present.

| # | Exact acceptance criterion | Verification method | Pass threshold |
|---|----------------------------|---------------------|----------------|
| T-05.1 | MANIFEST.txt generated with per-artifact SHA256 for all deploy artifacts (`libtrajectory_kernels.so`, `*.engine`, `trajectory_bindings.py`, `trajectory_kernels.cuh`, `*.calib`) | `deploy_package/MANIFEST.txt` contains `SHA256:` for each artifact | Every artifact listed with a 64-hex SHA256 |
| T-05.2 | Manifest verification passes: every checksum verifies | `cd deploy_package && sha256sum -c MANIFEST.txt` | All lines `OK`; exit code 0 |
| T-05.3 | Package tarball + `.sha256` created and verified | `sha256sum -c q250-v3-opti-gpu-<date>.tar.gz.sha256` | `OK`; exit code 0 |
| T-05.4 | Instant run: after extracting the deploy package on target (no `build_cuda.sh`, no `export_tensorrt.py` recalibration), CUDA backend is active (`backend == "cuda"`), TensorRT engine deserializes, and inference runs | `tar -xzf package.tar.gz; export LD_LIBRARY_PATH=.; python3 -c "from trajectory_bindings import get_trajectory_backend; ...; backend.geometric_dive(...)"` + engine deserialize + one inference | Backend prints `cuda`; engine deserializes; inference completes without rebuild |

**Required evidence:** `MANIFEST.txt`, `sha256sum -c MANIFEST.txt` output (all OK), package `.sha256` verification, instant-run log (backend `cuda` + successful inference without rebuild).

---

## 4. Reviewer Sign-Off Checklist

The reviewer signs off on T-01~T-05 only when:

- [ ] T-01: All 8 gates = `success` in CI summary; `gate_results.json` attached
- [ ] T-02: entropy + percentile engines + `.calib` files present; cache-hit confirmed; `rel_diff < 1e-2` for both methods
- [ ] T-03: `num_DLA_cores > 0`; DLA engine deserialized + context created; benchmark numbers recorded
- [ ] T-04: MAXN confirmed; tegrastats log captured during load; no throttle events
- [ ] T-05: `sha256sum -c MANIFEST.txt` all OK; package `.sha256` OK; instant run verified (backend `cuda`, inference without rebuild)

**DoD completion rule:** All five tasks PASS with evidence attached → reviewer calls `kanban_complete` on this task and the project stop condition (all T-01~T-05 verified on Jetson Orin target) is met.

---

## 5. Evidence Storage

Evidence artifacts (CI run URLs, `gate_results.json`, `.engine`, `.calib`, `tegrastats_power_thermal.log`, `MANIFEST.txt`, verification logs) are attached to this task via `kanban_attach`/`kanban_attach_url` or recorded in the task comments before sign-off.
