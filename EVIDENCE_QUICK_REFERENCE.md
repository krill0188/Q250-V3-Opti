# Track B Evidence Schema Quick Reference

## File Checklist (All Required)

| # | Evidence Category | Required Files | Location |
|---|-------------------|----------------|----------|
| 1 | **DLA Core Count + Benchmark** | `dla_core_count.txt`, `dla_benchmark.csv` | `profiling/` |
| 2 | **`.calib` Cache Verification** | `calibration_cache_manifest.json` | `tensorrt_models/` |
| 3 | **tegrastats Logs** | `tegrastats_gate4_60s.log`, `tegrastats_gate4_60s.csv`, `power_mode_verification.txt` | `profiling/` |
| 4 | **ARM64 sm_87 Engine** | `engine_manifest.json`, `architecture_verification.txt` | `deploy_package/`, `build/` |
| 5 | **Full Pipeline** | `phase2_validation_results.json`, `phase2_validation_summary.csv`, `MANIFEST_PHASE2.txt` | `PROJECT_DIR/`, `deploy_package/` |

---

## Pass Criteria Summary

| Evidence | Key Thresholds |
|----------|----------------|
| **DLA** | cores ≥ 1, execution_context=true, latency < 10ms |
| **Calibration** | Both caches present, hash_match OR rtol < 1e-2 |
| **Thermal** | MAXN mode, 60+ samples, 0 throttling, max ≤ 85°C |
| **Engine** | aarch64 arch, sm_87, ≥2 INT8 engines, CUDA backend active |
| **Pipeline** | All 6 gates PASS, 100% DoD, package with SHA256 |

---

## Validation Command

```bash
python3 scripts/validate_evidence.py \
  --results phase2_validation_results.json \
  --summary phase2_validation_summary.csv \
  --dla profiling/dla_benchmark.csv \
  --dla-core profiling/dla_core_count.txt \
  --thermal profiling/tegrastats_gate4_60s.csv \
  --thermal-log profiling/tegrastats_gate4_60s.log \
  --power-mode profiling/power_mode_verification.txt \
  --calibration tensorrt_models/calibration_cache_manifest.json \
  --engine deploy_package/engine_manifest.json \
  --architecture build/architecture_verification.txt \
  --manifest deploy_package/MANIFEST_PHASE2.txt
```

Exit code 0 = Track B PASS, 1 = Track B FAIL

---

## GitHub Actions Artifact Upload

All evidence files should be uploaded as workflow artifacts:

```yaml
- uses: actions/upload-artifact@v4
  with:
    name: track-b-evidence
    path: |
      phase2_validation_results.json
      phase2_validation_summary.csv
      profiling/dla_benchmark.csv
      profiling/dla_core_count.txt
      profiling/tegrastats_gate4_60s.csv
      profiling/tegrastats_gate4_60s.log
      profiling/power_mode_verification.txt
      tensorrt_models/calibration_cache_manifest.json
      deploy_package/engine_manifest.json
      build/architecture_verification.txt
      deploy_package/MANIFEST_PHASE2.txt
      q250-v3-opti-phase2-jetson-orin-*.tar.gz
```

---

## Stop Condition

Track B completes when:
1. CloudJetson AGX Orin 64GB provisioned (requires API key)
2. `ssh_jetson_setup.sh --stage all` completes successfully
3. All 5 evidence categories produced with valid schemas
4. `validate_evidence.py` exits with code 0
5. Artifacts uploaded to GitHub Actions

---

*Reference: TRACK_B_MINIMUM_ACCEPTANCE_EVIDENCE.md (full specification)*