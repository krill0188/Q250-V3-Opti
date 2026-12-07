# sm_87 Validation Quick Reference Card

**Q250-V3-Opti Track B — Jetson Orin Target Characteristic DoD**

---

## 🎯 DLA Core Count (Gate 1 / T-03)

| Variant | DLA Cores | Status |
|---------|-----------|--------|
| AGX Orin 64GB | **2** | ✅ Preferred |
| AGX Orin 32GB | **2** | ✅ Acceptable |
| Orin NX 16GB | **1** | ⚠️ Acceptable (document) |
| Orin NX 8GB | **0** | ❌ **Invalid for Gate 1** |

**Verify:**
```bash
python3 -c "import tensorrt as trt; b=trt.Builder(trt.Logger(trt.Logger.WARNING)); print(b.num_DLA_cores)"
# Must print > 0
```

---

## 💾 Native INT8 Calibration Cache (Gate 2 / T-02)

**Cache Format:**
```
{engine}.calib          # Binary cache
{engine}.calib.version  # Version sidecar
```

**Version String:**
```
trt_calib_v1|{method}|{batch_size}|{num_samples}|{network_hash}
```

**Methods:**
| Method | Interface | Use Case |
|--------|-----------|----------|
| Entropy | `IInt8EntropyCalibrator2` | Default |
| **Percentile 99.9%** | `IInt8MinMaxCalibrator` | **Production (audio)** |

**Must Pass (rtol < 1e-2):**
- Both entropy + percentile engines
- Cache hit on 2nd run ("Loaded calibration cache from...")
- Verification vs ONNX Runtime: `rel_diff < 0.01`

---

## 🏗️ ARM64 sm_87 Engine Compatibility (Gate 3 / T-05)

| Artifact | Portable? | Build Location |
|----------|-----------|----------------|
| `libtrajectory_kernels.so` | ❌ No | **Native on Orin** |
| `.engine` (FP16/INT8) | ❌ No | **Native on Orin** |
| `.calib` | ❌ No | **Native on Orin** |
| `.onnx` | ✅ Yes | Anywhere |

**Verify:**
```bash
uname -m                    # aarch64
nvidia-smi compute_cap      # 8.7
file libtrajectory_kernels.so  # ARM aarch64
python3 -c "from trajectory_bindings import get_trajectory_backend; print(get_trajectory_backend()[1])"  # cuda
```

---

## 🌡️ Power/Thermal MAXN (Gate 4 / T-04)

**Mandatory:**
```bash
sudo nvpmodel -m 0          # Set MAXN
nvpmodel -q                 # Must report MAXN/mode 0
```

**Thermal Thresholds:**
| Metric | Limit | Measurement |
|--------|-------|-------------|
| Peak Temp | **≤ 85°C** | `/sys/class/thermal/thermal_zone*/temp` |
| Throttle Events | **0** | `tegrastats` log (THROTTLE flag) |
| GPU Freq | Stable at max | `tegrastats` GR3D_FREQ |

**Monitoring (60s sustained load):**
```bash
sudo tegrastats --interval 1000 --logfile profiling/tegrastats_power_thermal.log --strlen 0 &
# ... run benchmarks ...
sudo pkill -f tegrastats
```

**BARE METAL REQUIRED** — containers lack `/sys/class/thermal`

---

## 📦 Deploy Package (Gate 5 / T-05)

**Instant Run Test:**
```bash
tar -xzf package.tar.gz
export LD_LIBRARY_PATH=.
python3 -c "
from trajectory_bindings import get_trajectory_backend
backend, name = get_trajectory_backend()
assert name == 'cuda', f'Expected cuda, got {name}'
# ... engine deserialize + inference ...
"
# Must complete WITHOUT rebuild/recalibration
```

**MANIFEST.txt:** SHA256 for every artifact

---

## ⚡ Quick Commands

```bash
# Full validation on Jetson Orin
./scripts/cloud/jetson-orin/validate_target_characteristic_dod.sh

# Individual gates
# Gate 1: DLA
python3 -c "import tensorrt as trt; b=trt.Builder(trt.Logger(trt.Logger.WARNING)); print(f'DLA: {b.num_DLA_cores}')"

# Gate 2: INT8 Cache (both methods)
python3 src/deployment/export_tensorrt.py --int8 --calib_method entropy --calib_batches 32 --calib_batch_size 32 --benchmark --model_name audio_classifier_entropy
python3 src/deployment/export_tensorrt.py --int8 --calib_method percentile --calib_percentile 99.9 --calib_batches 32 --calib_batch_size 32 --benchmark --model_name audio_classifier_percentile

# Gate 3: Native Build
./build_cuda.sh Release

# Gate 4: Thermal
sudo nvpmodel -m 0 && nvpmodel -q
sudo tegrastats --interval 1000 --logfile profiling/tegrastats_power_thermal.log --strlen 0

# Gate 5: Package
cd deploy_package && sha256sum -c MANIFEST.txt
```

---

## 🚨 Red Flags (Immediate Blockers)

| Symptom | Cause | Action |
|---------|-------|--------|
| `num_DLA_cores == 0` | Orin NX 8GB / no DLA | Switch to AGX Orin |
| Backend = `python_fallback` | CUDA lib not loaded / arch mismatch | Verify native build, `file .so` |
| `sha256sum -c MANIFEST.txt` FAIL | Corrupt/missing artifact | Rebuild on target |
| `THROTTLE` events in tegrastats | Inadequate cooling / not MAXN | Verify `nvpmodel -m 0`, check heatsink |
| Engine deserialize fails | Cross-arch / version mismatch | Regenerate on target Orin |

---

*Reference: `docs/architectural-oversight-sm87-validation.md` for full details*