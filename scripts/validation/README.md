# Q250-V3-Opti Validation Workspace

This directory contains scripts and tools for setting up and verifying the Jetson Orin validation environment.

## Scripts

### `setup_jetson_validation_workspace.sh`
Main setup script that creates a complete validation environment on Jetson Orin.

**Usage**:
```bash
# Run all stages (default)
./setup_jetson_validation_workspace.sh --stage all

# Run specific stages
./setup_jetson_validation_workspace.sh --stage verify     # Verify hardware/software
./setup_jetson_validation_workspace.sh --stage tools      # Install monitoring tools
./setup_jetson_validation_workspace.sh --stage models     # Build TensorRT engines
./setup_jetson_validation_workspace.sh --stage validation # Run acceptance criteria
```

**Stages**:
1. **verify** - Checks ARM64 arch, Jetson Orin model, GPU (sm_87), CUDA, TensorRT, DLA, JetPack 6.x, thermal zones, INA3221
2. **tools** - Verifies/installs tegrastats, jetson-stats, nvpmodel, jetson_clocks; creates monitoring wrappers
3. **models** - Builds FP16, INT8 Entropy, INT8 Percentile TensorRT engines
4. **validation** - Runs the three acceptance criteria tests

### `verify_acceptance_criteria.py`
Standalone verification script for the three acceptance criteria.

**Usage**:
```bash
python3 verify_acceptance_criteria.py [--engine-dir PATH]
```

**Exit codes**:
- `0` - All criteria passed
- `1` - One or more criteria failed
- `2` - Missing prerequisites

## Acceptance Criteria

All three must pass:

1. **tegrastats shows all cores, DLA, GPU freq**
   - CPU cores with frequencies
   - GPU frequency
   - DLA/GR3D frequency
   - Power rails (VDD_*)

2. **nvidia-smi equivalent works**
   - GPU name shows Orin/T234
   - Compute capability 8.7
   - Driver version
   - Memory info

3. **Sample TensorRT INT8 inference runs without error**
   - Loads INT8 engine
   - Creates execution context
   - Runs inference with benchmark
   - Produces valid output

## Provisioning

Before running validation, provision a Jetson Orin:

### CloudJetson (Recommended)
```bash
export CLOUDJETSON_API_KEY=<your_key>
./scripts/cloud/jetson-orin/provision_cloudjetson.sh
```

### Physical Device
1. Flash JetPack 6.x via SDK Manager
2. Configure SSH access
3. Deploy SSH key

See [JETSON_ORIN_PROVISIONING_VALIDATION_GUIDE.md](../JETSON_ORIN_PROVISIONING_VALIDATION_GUIDE.md) for complete details.

## Output Structure

After running setup:
```
validation_workspace/
├── tensorrt_models/
│   ├── audio_classifier_fp16.engine
│   ├── audio_classifier_int8_entropy.engine
│   ├── audio_classifier_int8_percentile.engine
│   └── *.calib
├── checkpoints/
├── calibration_data/
├── monitor_power.sh
├── parse_tegrastats.py
├── *.log
└── validation_results/
```

## Integration with Track B Validation

This workspace prepares the environment for the full Track B validation pipeline:

1. `scripts/cloud/jetson-orin/validate_target_characteristic_dod.sh` - 12-check validation
2. `scripts/validate_dla_execution.py` - DLA-specific validation (T-06)
3. `scripts/validate_int8_calibration_gate.py` - INT8 calibration gate
4. `scripts/deploy_profiling.sh` - Power/thermal profiling
5. `scripts/ssh_jetson_setup.sh` - Full SSH automation pipeline

## Troubleshooting

| Issue | Solution |
|-------|----------|
| tegrastats not found | Ensure JetPack 6.x is installed |
| nvidia-smi fails | Reboot after cloud-init, check drivers |
| TensorRT import fails | `pip install --force-reinstall tensorrt` |
| DLA cores = 0 | Orin NX 8GB has 0 DLA cores; AGX Orin 64GB has 2 |
| CUDA build fails | Check `CMAKE_CUDA_ARCHITECTURES=87` for sm_87 |

## Rollback

If validation environment setup fails:
1. Re-provision Jetson Orin instance
2. Re-run setup script with `--stage all`
3. Check logs in `validation_workspace/*.log`