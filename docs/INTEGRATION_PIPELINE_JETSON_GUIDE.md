# Jetson Orin Integration Pipeline Execution Guide

## Prerequisites
- Jetson AGX Orin 64GB (sm_87)
- JetPack 6.x
- MAXN power mode: `sudo nvpmodel -m 0`
- TensorRT 8.6+, CUDA 12.x, cuDNN 8.x
- pycuda, tensorrt Python packages
- DLA cores available (verify: `trtexec --help | grep DLA`)

## Pipeline Components

### 1. Camera/Input
- 4x 1080p30 streams via V4L2/Argus/MIPI CSI
- Or simulated input for testing

### 2. Preprocess (CUDA)
- Located in: `src/cuda/trajectory_kernels.cu`
- Python bindings: `src/cuda/trajectory_bindings.py`
- Build: `./build_cuda.sh Release`
- Verify: `cd build && python3 ../src/cuda/trajectory_bindings.py`

### 3. DLA/INT8 Inference
- TensorRT engines: `tensorrt_models/audio_classifier.engine` (INT8 entropy)
- `tensorrt_models/audio_classifier_percentile.engine` (INT8 percentile)
- Calibration caches: `tensorrt_models/*.calib`
- DLA mode validation: `src/jetson/dla_mode_validator.py`
- INT8 cache manager: `src/jetson/int8_cache_manager.py`

### 4. Postprocess (NMS, Tracking)
- Custom implementation for drone detection/tracking
- Confidence threshold: 0.5
- NMS threshold: 0.4

### 5. Output
- Telemetry streaming via MAVLink/ROS2
- Local logging to flight database

## Execution Commands

### Full Pipeline on Jetson Orin (1-hour sustained test)

```bash
# 1. Set MAXN mode
sudo nvpmodel -m 0
sudo jetson_clocks

# 2. Build CUDA kernels
./build_cuda.sh Release

# 3. Verify CUDA backend
cd build && python3 ../src/cuda/trajectory_bindings.py

# 4. Run TensorRT calibration (if engines not present)
python3 src/deployment/export_tensorrt.py \
    --model_path ~/checkpoints/multiclass/best_model.pth \
    --int8 --calib_data ~/data/drone_datasets/processed/drone_audio \
    --output_dir tensorrt_models \
    --calib_method entropy \
    --benchmark

python3 src/deployment/export_tensorrt.py \
    --model_path ~/checkpoints/multiclass/best_model.pth \
    --int8 --calib_data ~/data/drone_datasets/processed/drone_audio \
    --output_dir tensorrt_models \
    --calib_method percentile \
    --calib_percentile 99.9 \
    --benchmark

# 5. Run DLA validation
python3 -m src.jetson.dla_mode_validator \
    --engine tensorrt_models/audio_classifier_percentile.engine \
    --output reports/dla_mode_validation.json

# 6. Run INT8 cache validation
python3 -m src.jetson.int8_cache_manager \
    --output_dir tensorrt_models \
    --model_name audio_classifier

# 7. Run Power/Thermal profiling (30 min)
python3 -m src.jetson.power_thermal_profiler \
    --output_dir profiling \
    --interval_ms 1000

# 8. Run Integration Pipeline Test (1 hour)
python3 tests/test_integration_pipeline.py --duration 3600 --streams 4

# 9. System verification
./scripts/jetson_verify.sh --full
```

## Acceptance Criteria

| Metric | Target | Measurement |
|--------|--------|-------------|
| Sustained FPS | ≥ 30 FPS | 1-hour average |
| p99 Latency | < 33ms | End-to-end |
| Frame Drop Rate | 0% | Zero dropped frames |
| Memory Leaks | None | Stable memory over 1 hour |
| DLA Errors | 0 | No DLA execution errors |
| Thermal Throttling | 0 events | Max temp < 85°C |
| Power | ≤ 50W avg | tegrastats monitoring |

## Monitoring During Execution

```bash
# Terminal 1: Run pipeline
python3 tests/test_integration_pipeline.py --duration 3600 --streams 4

# Terminal 2: Monitor tegrastats
tegrastats --interval 1000

# Terminal 3: Monitor GPU/DLA
watch -n 1 'nvidia-smi dmon -s pucvmet'

# Terminal 4: Monitor thermal
watch -n 1 'cat /sys/class/thermal/thermal_zone*/temp'
```

## Artifacts to Collect

After 1-hour run, collect:
- `integration_pipeline_report.json` - Full metrics
- `integration_pipeline_latencies.csv` - Per-frame latencies
- `profiling/tegrastats_power_thermal.log` - Power/thermal log
- `reports/dla_mode_validation.json` - DLA validation
- `reports/int8_cache_validation.json` - INT8 cache validation
- `deploy_package/MANIFEST.txt` - Deployment manifest

## Troubleshooting

### Low FPS
- Check CPU affinity: `taskset -c 0-7 python3 ...`
- Verify MAXN mode: `nvpmodel -q`
- Check for thermal throttling: `tegrastats` shows `THROTTLE`

### High Latency
- Profile each stage: enable `--profile` flag
- Check DLA assignment: FORCE mode may be faster
- Verify INT8 engine: percentile calibration typically better

### Memory Leaks
- Check Python object retention: `objgraph` or `tracemalloc`
- Verify CUDA context cleanup in bindings
- Monitor with `tegrastats` RAM column

### DLA Errors
- Verify engine supports DLA: `trtexec --engine=... --dumpProfile`
- Check layer compatibility: DLA supports subset of TensorRT layers
- Fallback to GPU if DLA fails: ALLOW mode

## CI/CD Integration

This test runs in GitHub Actions with mocked hardware:
```yaml
- name: Run Integration Tests
  run: |
    cd Q250-V3-Opti
    python3 -m pytest tests/test_integration_pipeline.py -v
```

The mocked version validates pipeline structure and component interfaces
without requiring Jetson Orin hardware.
