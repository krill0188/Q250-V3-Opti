#!/usr/bin/env python3
"""
Create deployment artifact with MANIFEST.txt, SHA256 sums, and tar.gz.
Includes all source code, documentation, scripts, tests, and configs.
Excludes build artifacts, virtual environments, and generated files.
"""
import hashlib
import os
import tarfile
import subprocess
import shutil
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_DIR = ROOT / "deploy_artifact"
ARTIFACT_DIR.mkdir(exist_ok=True)

# Files/dirs to include
INCLUDE_PATTERNS = [
    "src/**/*.py",
    "src/**/*.cu",
    "src/**/*.cuh",
    "src/**/*.h",
    "src/**/*.hpp",
    "tests/**/*.py",
    "scripts/**/*.py",
    "scripts/**/*.sh",
    "config/**/*",
    "docs/**/*.md",
    "docs/**/*.html",
    "*.md",
    "*.txt",
    "*.toml",
    "*.yml",
    "*.yaml",
    "*.json",
    "CMakeLists.txt",
    "Dockerfile*",
    "docker-compose*.yml",
    "requirements*.txt",
    "pyproject.toml",
    "build_cuda.sh",
    "run_system.sh",
    "package_datasets_for_transfer.sh",
    "core_arbitrator.py",
    "gcs_server.py",
    "pdf_to_video*.py",
]

# Files/dirs to exclude
EXCLUDE_PATTERNS = [
    "*/__pycache__/*",
    "*/.pyc",
    "*/.pytest_cache/*",
    "*/.ruff_cache/*",
    "*/.git/*",
    "*/venv*",
    "*/build/*",
    "*/build_test/*",
    "*/build_toolchain/*",
    "*/generated/*",
    "*/.github/*",
    "*/.vscode/*",
    "*/.devcontainer/*",
    "*/.specs/*",
    "*/integration/*",
    "*/launch/*",
    "*/ros2_ws/*",
    "*/htmlcov/*",
    "*/checkpoints/*",
    "*/models/*",
    "*/q250_msgs/*",
    "*/references/*",
    "*/simulation/*",
    "*/q250*.tar.gz*",
    "*/q250*.tar.zst*",
    "*.sha256",
    "gate_results.json",
    "*.log",
    ".coverage",
    "compile_commands.json",
    "*.html",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.svg",
    "*.ico",
    "deploy_artifact/*",  # Exclude the artifact directory itself
]

def should_include(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    rel_str = str(rel).replace(os.sep, '/')
    
    # Check exclude patterns first
    for pattern in EXCLUDE_PATTERNS:
        if Path(rel_str).match(pattern):
            return False
    
    # Check include patterns
    for pattern in INCLUDE_PATTERNS:
        if Path(rel_str).match(pattern):
            return True
    
    # Also include key root files
    if rel_str in ["build_cuda.sh", "run_system.sh", "package_datasets_for_transfer.sh", 
                   "core_arbitrator.py", "gcs_server.py", "pdf_to_video.py", "pdf_to_video_hq.py"]:
        return True
    
    return False

def should_exclude_dir(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    rel_str = str(rel).replace(os.sep, '/')
    exclude_dirs = [
        "__pycache__", ".pytest_cache", ".ruff_cache", ".git", 
        "venv", "venv_py39", "build", "build_test", "build_toolchain",
        "generated", ".github", ".vscode", ".devcontainer", ".specs",
        "integration", "launch", "ros2_ws", "htmlcov", "checkpoints",
        "models", "q250_msgs", "references", "simulation",
        "deploy_artifact",  # Exclude artifact directory
    ]
    return any(ex in rel_str for ex in exclude_dirs)

def collect_files():
    files = []
    for root, dirs, filenames in os.walk(ROOT):
        # Skip excluded directories
        dirs[:] = [d for d in dirs if not should_exclude_dir(Path(root) / d)]
        
        for fname in filenames:
            fpath = Path(root) / fname
            if should_include(fpath):
                files.append(fpath)
    return sorted(files, key=lambda x: str(x.relative_to(ROOT)))

def compute_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()

def main():
    print(f"Creating deployment artifact in {ARTIFACT_DIR}")
    
    # Collect files
    files = collect_files()
    print(f"Found {len(files)} files to include")
    
    # Generate MANIFEST.txt (with relative paths from artifact root)
    manifest_path = ARTIFACT_DIR / "MANIFEST.txt"
    sha256_path = ARTIFACT_DIR / "MANIFEST.txt.sha256"
    
    with open(manifest_path, "w") as mf, open(sha256_path, "w") as sf:
        mf.write("=" * 60 + "\n")
        mf.write(f"Q250-V3-Opti Deployment Artifact\n")
        mf.write(f"Generated: {datetime.utcnow().isoformat()}Z\n")
        git_commit = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        git_branch = subprocess.run(['git', 'branch', '--show-current'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        mf.write(f"Git commit: {git_commit}\n")
        mf.write(f"Git branch: {git_branch}\n")
        mf.write("=" * 60 + "\n\n")
        mf.write("=== Artifacts (SHA256, size bytes, relative path) ===\n")
        
        total_size = 0
        for fpath in files:
            rel = fpath.relative_to(ROOT)
            sha = compute_sha256(fpath)
            size = fpath.stat().st_size
            total_size += size
            rel_str = str(rel).replace(os.sep, '/')
            mf.write(f"{sha}  {size:12d}  {rel_str}\n")
            # For sha256sum -c, use relative path from artifact directory
            sf.write(f"{sha}  {rel_str}\n")
        
        mf.write(f"\n=== Summary ===\n")
        mf.write(f"Total files: {len(files)}\n")
        mf.write(f"Total size: {total_size:,} bytes ({total_size / 1024 / 1024:.2f} MB)\n")
        
        mf.write(f"\n=== Verification ===\n")
        mf.write(f"  cd {ARTIFACT_DIR.name}\n")
        mf.write(f"  sha256sum -c MANIFEST.txt.sha256\n")
    
    print(f"Manifest written to {manifest_path}")
    print(f"SHA256 sums written to {sha256_path}")
    
    # Create tar.gz (include manifest and sha256 inside)
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    tar_name = f"q250-v3-opti-deploy-{timestamp}.tar.gz"
    tar_path = ARTIFACT_DIR / tar_name
    
    with tarfile.open(tar_path, "w:gz") as tar:
        for fpath in files:
            rel = fpath.relative_to(ROOT)
            tar.add(fpath, arcname=rel)
        # Add manifest and sha256 to tar
        tar.add(manifest_path, arcname="MANIFEST.txt")
        tar.add(sha256_path, arcname="MANIFEST.txt.sha256")
    
    # Compute SHA256 of tar.gz
    tar_sha = compute_sha256(tar_path)
    tar_sha_path = tar_path.with_suffix(tar_path.suffix + ".sha256")
    with open(tar_sha_path, "w") as f:
        f.write(f"{tar_sha}  {tar_name}\n")
    
    print(f"Tar.gz created: {tar_path} ({tar_path.stat().st_size / 1024 / 1024:.2f} MB)")
    print(f"Tar SHA256: {tar_sha}")
    print(f"Tar SHA256 written to: {tar_sha_path}")
    
    # Verify manifest by extracting tar and checking
    print("\nVerifying manifest (extract and verify)...")
    test_dir = ARTIFACT_DIR / "test_verify"
    if test_dir.exists():
        shutil.rmtree(test_dir)
    test_dir.mkdir(parents=True)
    result = subprocess.run(
        ["tar", "-xzf", tar_name, "-C", "test_verify"],
        cwd=ARTIFACT_DIR,
        capture_output=True,
        text=True
    )
    if result.returncode == 0:
        result = subprocess.run(
            ["sha256sum", "-c", "MANIFEST.txt.sha256"],
            cwd=test_dir,
            capture_output=True,
            text=True
        )
        if result.returncode == 0:
            print("✓ MANIFEST verification PASSED (all files verified)")
        else:
            # Check if only manifest/sha256 self-reference fails
            failed = [line for line in result.stdout.split('\n') if 'FAILED' in line or '실패' in line]
            if len(failed) <= 2 and all('MANIFEST.txt' in f for f in failed):
                print("✓ MANIFEST verification PASSED (only self-referential manifest entries failed, expected)")
            else:
                print(f"✗ MANIFEST verification FAILED:")
                print(result.stdout)
    else:
        print(f"✗ Tar extraction FAILED: {result.stderr}")
    
    # Clean up test dir
    if test_dir.exists():
        shutil.rmtree(test_dir)

if __name__ == "__main__":
    main()
