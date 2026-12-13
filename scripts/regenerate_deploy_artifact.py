#!/usr/bin/env python3
"""
Regenerate deploy_artifact MANIFEST.txt and deployment tar.gz
"""
import hashlib
import os
import tarfile
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path("/Users/amaster/Q250-V3-Opti")
DEPLOY_ARTIFACT_DIR = PROJECT_ROOT / "deploy_artifact"

# Files to include in the deployment artifact (matching the existing manifest pattern)
# Include root-level files and key directories
INCLUDE_PATTERNS = [
    # Root level docs and configs
    "AGENTS.md",
    "ARTIFACT_README.md",
    "AWS_CI_RUNNER_SETUP.md",
    "AWS_G5_PROVISIONING_GUIDE.md",
    "BENCHMARK_README.md",
    "CLAUDE.md",
    "CMakeLists.txt",
    "CUDA_BUILD_GUIDE.md",
    "DEPLOYMENT_ARM64_SM87.md",
    "DEPLOYMENT_GUIDE.md",
    "Dockerfile",
    "Dockerfile.dev",
    "E2E_INTEGRATION_TEST_GUIDE.md",
    "EVIDENCE_QUICK_REFERENCE.md",
    "EXECUTION_GUIDE.md",
    "GATE1_FUNCTIONAL_VALIDATION_REPORT.md",
    "GITHUB_SECRETS_SETUP.md",
    "HANDOFF_GUIDE.md",
    "JETSON_ORIN_CI_CD_GUIDE.md",
    "JETSON_ORIN_PROVISIONING_VALIDATION_GUIDE.md",
    "JETSON_ORIN_VALIDATION_PIPELINE_EXECUTION_REPORT.md",
    "PROJECT_COMPLETION_SUMMARY.md",
    "README.md",
    "README_JETSON_SSH.md",
    "SPECKIT_CHEATSHEET.md",
    "SPECKIT_GUIDE.md",
    "STAGE4_VERIFICATION_REPORT.md",
    "STATIC_ANALYSIS_REPORT.md",
    "TARGET_PC_실행가이드.md",
    "TRACK_A_FUNCTIONAL_DOD_CONFIRMATION.md",
    "TRACK_B_CLOUDJETSON_GUIDE.md",
    "TRACK_B_MINIMUM_ACCEPTANCE_EVIDENCE.md",
    "TRACK_B_PROVISIONING_COMPLETION_SUMMARY.md",
    "VALIDATION_REPORT_AND_DOD_CHECKLIST.md",
    "bridge/requirements.txt",
    "build_cuda.sh",
    "calibration_data/calibration_metadata.json",
    "config/hardware_profiles.yaml",
    "config/jetson/fastdds_config.xml",
    "config/jetson/fastdds_silvus_config.xml",
    "config/jetson/uxrce-dds-agent.service",
    "config/mavlink-router/main.conf",
    "config/mavlink-router/main_silvus.conf",
    "config/network/01-netcfg-ap.yaml",
    "config/network/01-netcfg-router.yaml",
    "config/network/setup_ufw.sh",
    "config/px4/q250-v3-opti_v1.15_baseline.params",
    "config/ros_gz_bridge.yaml",
    "config/silvus_checklist.md",
    "config/tactical_parser_prompt.md",
    "core_arbitrator.py",
    "deploy_package/CMakeLists.txt",
    "deploy_package/MANIFEST.txt",
    "deploy_package/README_DEPLOY.md",
    "deploy_package/build_cuda.sh",
    "deploy_package/src/cuda/test_trajectory_kernels.cu",
    "deploy_package/src/cuda/trajectory_bindings.py",
    "deploy_package/src/cuda/trajectory_kernels.cu",
    "deploy_package/src/cuda/trajectory_kernels.cuh",
    "deploy_package/src/deployment/export_tensorrt.py",
    "docker-compose.dev.yml",
    "docker-compose.yml",
    "docs/07-vio-ekf2-integration.md",
    "docs/12-obstacle-avoidance-pipeline.md",
    "docs/13-fake-gps-implementation.md",
    "docs/ARCHITECTURAL_CONSISTENCY_OVERSIGHT_SM86_SM87_RISK_VALIDATION.md",
    "docs/AWS_CI_RUNNER_SETUP.md",
    "docs/CRITICAL_GATES_TRACK_B_5_GATES_ACCEPTANCE_CRITERIA.md",
    "docs/CRITICAL_GATES_TRACK_B_ACCEPTANCE_CRITERIA.md",
    "docs/DATASET_DOWNLOAD_STATUS.md",
    "docs/GLOSSARY.md",
    "docs/PHASE2_JETSON_ORIN_VALIDATION_PLAN.md",
    "docs/PR_BLOCKING_GATE_CRITERIA_TRACK_A.md",
    "docs/QUICK_REFERENCE.md",
    "docs/SAFETY_CHECKLIST.md",
    "docs/SM86_vs_SM87_GAP_ANALYSIS_AND_TWO_TRACK_STRATEGY.md",
    "docs/SM86_vs_SM87_PROXY_DECISION_FRAMEWORK.md",
    "docs/T-01_TO_T-05_DOD_ACCEPTANCE_CRITERIA.md",
    "docs/TRACK_A_B_REVIEW_AND_THRESHOLDS.md",
    "docs/TRACK_B_HARDWARE_GAPS_FOLLOWUP_WORK_ITEMS.md",
    "docs/VERSION_COMPATIBILITY.md",
    "docs/adr/ADR-2026-11-28-001.md",
    "docs/adr/ADR-2026-12-06-001.md",
    "docs/adr/ADR-2026-12-06-002.md",
    "docs/architectural-oversight-sm87-validation.md",
    "docs/architecture.md",
    "docs/dev-environment.md",
    "docs/guides/01_vio_ekf2_integration_guide.md",
    "docs/guides/02_obstacle_avoidance_guide.md",
    "docs/guides/03_fake_gps_guide.md",
    "docs/guides/04_flight_log_analysis_guide.md",
    "docs/guides/05_dev_environment_setup_guide.md",
    "docs/guides/06_llm_mission_planner_guide.md",
    "docs/guides/07_swarm_communication_guide.md",
    "docs/guides/README.md",
    "docs/hardware_microphone_array.md",
    "docs/learning-roadmap.md",
    "docs/manual-draft.md",
    "docs/sm87-validation-quickref.md",
    "gate1_validation_summary.json",
    "gate2_benchmark_report.md",
    "gate2_results.json",
    "gcs_server.py",
    "handoff_package/HANDOFF_GUIDE.md",
    "handoff_package/JETSON_ORIN_VALIDATION_PIPELINE_EXECUTION_REPORT.md",
    "handoff_package/MANIFEST_HANDOFF.txt",
    "handoff_package/build_cuda.sh",
    "handoff_package/deploy_package/CMakeLists.txt",
    "handoff_package/deploy_package/MANIFEST.txt",
    "handoff_package/deploy_package/README_DEPLOY.md",
    "handoff_package/deploy_package/build_cuda.sh",
    "handoff_package/deploy_package/src/cuda/test_trajectory_kernels.cu",
    "handoff_package/deploy_package/src/cuda/trajectory_bindings.py",
    "handoff_package/deploy_package/src/cuda/trajectory_kernels.cu",
    "handoff_package/deploy_package/src/cuda/trajectory_kernels.cuh",
    "handoff_package/deploy_package/src/deployment/export_tensorrt.py",
    "infrastructure/secrets/README.md",
    "infrastructure/secrets/docs/credential-rotation-runbook.md",
    "infrastructure/secrets/templates/secrets-infrastructure.yaml",
    "integration_test_report.json",
    "package_datasets_for_transfer.sh",
    "pdf_to_video.py",
    "pdf_to_video_hq.py",
    "profiling/README.md",
    "profiling/requirements_profiling.txt",
    "profiling_report/profiling_report.md",
    "pyproject.toml",
    "requirements-finetune.txt",
    "requirements.txt",
    "run_system.sh",
    "scripts/aws/provision_g5_instance.sh",
    "scripts/aws/run_aws_quality_gates.sh",
    "scripts/aws/setup_ci_runner.sh",
    "scripts/aws/user_data_g5.sh",
    "scripts/aws/validate_functional_dod.sh",
    "scripts/aws/verify_aws_github_config.sh",
    "scripts/ci/apply_branch_protection.sh",
    "scripts/ci/benchmark_trt_inference.py",
    "scripts/ci/check_dla_layer_support.py",
    "scripts/ci/check_pr_gates.py",
    "scripts/ci/check_symbol_integrity.sh",
    "scripts/ci/check_tensorrt_version.sh",
    "scripts/ci/compare_int8_calibration.py",
    "scripts/ci/measure_e2e_latency.py",
    "scripts/ci/tegrastats_to_csv.py",
    "scripts/ci/validate_gate_results.py",
    "scripts/ci/validate_rtol.py",
    "scripts/inflight/monitor.sh",
    "scripts/postflight/analyze_log.py",
    "scripts/postflight/archive_logs.sh",
    "scripts/preflight/check_all.sh",
    "scripts/preflight/check_speckit_readiness.sh",
    "scripts/setup/00_wsl2_dev_pc.sh",
    "scripts/setup/01_jetson_base.sh",
    "scripts/setup/02_ros2_humble.sh",
    "scripts/setup/03_px4_firmware.sh",
    "scripts/setup/04_mavlink_router.sh",
    "scripts/setup/05_uxrce_dds_agent.sh",
    "scripts/setup/apply_configs.sh",
    "scripts/validation/README.md",
    "scripts/validation/setup_jetson_validation_workspace.sh",
    "scripts/validation/verify_acceptance_criteria.py",
    "scripts/validation/verify_power_thermal_criteria.py",
    "src/cuda/benchmark_kernels.cu",
    "src/cuda/test_trajectory_kernels.cu",
    "src/cuda/trajectory_bindings.py",
    "src/cuda/trajectory_kernels.cu",
    "src/cuda/trajectory_kernels.cuh",
    "src/deployment/export_tensorrt.py",
    "src/preprocessing/__init__.py",
    "src/preprocessing/config.py",
    "src/preprocessing/drone_audio_pipeline.py",
    "src/preprocessing/main.py",
    "src/training/augmentation.py",
    "src/training/ensemble.py",
    "src/training/train_audio_classifier.py",
    "src/training/vio_model.py",
    "tests/regression/__init__.py",
    "tests/regression/baselines.json",
    "tests/regression/conftest.py",
    "tests/regression/runner.py",
    "tests/regression/test_cuda_regression.py",
    "tests/regression/test_fp32_int8_numerical_regression.py",
    "tests/regression/test_memory_leak_regression.py",
    "tests/regression/test_multithreaded_stress_regression.py",
    "tests/regression/test_tensorrt_regression.py",
    "training_pipeline/config/falcon.yaml",
    "training_pipeline/config/fanghets.yaml",
    "training_pipeline/outputs/falcon/results.json",
    "training_pipeline/requirements.txt",
    "validation_results/INT8_CALIBRATION_GATE_VALIDATION_REPORT.md",
    "validation_results/gate4_sensor_fusion_validation.json",
]

EXCLUDE_DIRS = {'.git', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', 'venv_py39', 'build', 'build_test', 'build_toolchain', 'generated', 'htmlcov', 'deploy_artifact', 'handoff_package', 'node_modules', '.specs', '.devcontainer', '.vscode', '.cache', '.github'}

def should_include(path: Path) -> bool:
    """Check if a file should be included."""
    parts = set(path.parts)
    if parts & EXCLUDE_DIRS:
        return False
    if path.suffix in {'.pyc', '.pyo', '.so', '.o', '.a', '.lib', '.dll', '.dylib'}:
        return False
    if path.name in {'.DS_Store', 'Thumbs.db'}:
        return False
    return True

def compute_sha256(filepath: Path) -> str:
    """Compute SHA256 hash of a file."""
    with open(filepath, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()

def main():
    print("=" * 60)
    print("Regenerating deploy_artifact MANIFEST.txt and tar.gz")
    print("=" * 60)
    
    # Collect all files
    all_files = []
    
    # Add explicitly listed files
    for pattern in INCLUDE_PATTERNS:
        filepath = PROJECT_ROOT / pattern
        if filepath.exists() and filepath.is_file():
            all_files.append(filepath)
    
    # Also walk the project for any missing files (but respect exclusions)
    for root, dirs, files in os.walk(PROJECT_ROOT):
        # Skip excluded directories
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        
        for f in files:
            filepath = Path(root) / f
            if should_include(filepath):
                all_files.append(filepath)
    
    # Deduplicate
    all_files = list(set(all_files))
    all_files.sort(key=lambda p: str(p.relative_to(PROJECT_ROOT)))
    
    print(f"Found {len(all_files)} files to include")
    
    # Generate manifest
    manifest_lines = []
    manifest_lines.append("=" * 60)
    manifest_lines.append("Q250-V3-Opti Deployment Artifact")
    manifest_lines.append(f"Generated: {datetime.utcnow().isoformat()}Z")
    
    # Get git commit
    try:
        import subprocess
        result = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=PROJECT_ROOT, capture_output=True, text=True)
        git_commit = result.stdout.strip() if result.returncode == 0 else "unknown"
        result = subprocess.run(['git', 'rev-parse', '--abbrev-ref', 'HEAD'], cwd=PROJECT_ROOT, capture_output=True, text=True)
        git_branch = result.stdout.strip() if result.returncode == 0 else "unknown"
    except Exception:
        git_commit = "unknown"
        git_branch = "unknown"
    
    manifest_lines.append(f"Git commit: {git_commit}")
    manifest_lines.append(f"Git branch: {git_branch}")
    manifest_lines.append("=" * 60)
    manifest_lines.append("")
    manifest_lines.append("=== Artifacts (SHA256, size bytes, relative path) ===")
    
    total_size = 0
    sha256_lines = []
    
    for filepath in all_files:
        rel_path = filepath.relative_to(PROJECT_ROOT)
        sha256 = compute_sha256(filepath)
        size = filepath.stat().st_size
        total_size += size
        manifest_lines.append(f"{sha256}  {size:>10}  {rel_path}")
        sha256_lines.append(f"{sha256}  {rel_path}")
    
    manifest_lines.append("")
    manifest_lines.append("=== Summary ===")
    manifest_lines.append(f"Total files: {len(all_files)}")
    manifest_lines.append(f"Total size: {total_size:,} bytes ({total_size/1024/1024:.2f} MB)")
    manifest_lines.append("")
    manifest_lines.append("=== Verification ===")
    manifest_lines.append("  cd /Users/amaster/Q250-V3-Opti")
    manifest_lines.append("  sha256sum -c deploy_artifact/MANIFEST.txt.sha256")
    
    manifest_content = "\n".join(manifest_lines)
    sha256_content = "\n".join(sha256_lines)
    
    # Write MANIFEST.txt
    manifest_path = DEPLOY_ARTIFACT_DIR / "MANIFEST.txt"
    manifest_path.write_text(manifest_content)
    print(f"Written: {manifest_path}")
    
    # Write MANIFEST.txt.sha256
    sha256_path = DEPLOY_ARTIFACT_DIR / "MANIFEST.txt.sha256"
    sha256_path.write_text(sha256_content)
    print(f"Written: {sha256_path}")
    
    # Create tar.gz
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    tar_name = f"q250-v3-opti-deploy-{timestamp}.tar.gz"
    tar_path = DEPLOY_ARTIFACT_DIR / tar_name
    
    print(f"Creating tar.gz: {tar_path}")
    with tarfile.open(tar_path, "w:gz") as tar:
        for filepath in all_files:
            rel_path = filepath.relative_to(PROJECT_ROOT)
            tar.add(filepath, arcname=str(rel_path))
    
    # Compute tar.gz SHA256
    tar_sha256 = compute_sha256(tar_path)
    tar_sha256_path = DEPLOY_ARTIFACT_DIR / f"{tar_name}.sha256"
    tar_sha256_path.write_text(f"{tar_sha256}  {tar_name}")
    print(f"Written: {tar_sha256_path}")
    print(f"Tar SHA256: {tar_sha256}")
    print(f"Tar size: {tar_path.stat().st_size:,} bytes ({tar_path.stat().st_size/1024/1024:.2f} MB)")
    
    print("=" * 60)
    print("Done!")
    print("=" * 60)

if __name__ == "__main__":
    main()
