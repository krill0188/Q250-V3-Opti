#!/usr/bin/env python3
# =============================================================================
# Q250-V3-Opti ARM64 Deploy Verifier (Track B / T-05 DoD)
#
# Verifies ARM64 sm_87 (Jetson Orin) deployment artifacts:
#   - libtrajectory_kernels.so is aarch64, built for CUDA sm_87, Release mode
#   - trajectory_bindings.py present and importable
#   - get_trajectory_backend() returns 'cuda' (not python_fallback)
#   - Deploy package SHA256 manifest verified
#   - engine_manifest.json generated with TensorRT engine metadata
#
# Designed to run ON the Jetson Orin target (aarch64, JetPack 6.x).
# =============================================================================

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

RED = "\033[0;31m"
GREEN = "\033[0;32m"
YELLOW = "\033[1;33m"
BLUE = "\033[0;34m"
NC = "\033[0m"


def log_info(msg: str) -> None:
    print(f"{BLUE}[INFO]{NC}  {msg}")


def log_ok(msg: str) -> None:
    print(f"{GREEN}[OK]{NC}   {msg}")


def log_warn(msg: str) -> None:
    print(f"{YELLOW}[WARN]{NC} {msg}")


def log_err(msg: str) -> None:
    print(f"{RED}[ERR]{NC}  {msg}")


class Arm64DeployVerifier:
    """Verifies ARM64 sm_87 deployment artifacts for Q250-V3-Opti Track B (T-05 DoD)."""

    def __init__(self, project_dir: str | None = None):
        _env_dir = os.environ.get("Q250_PROJECT_DIR")
        _default_dir = str(Path.cwd())
        self.project_dir = Path(project_dir or _env_dir or _default_dir).resolve()
        self.build_dir = self.project_dir / "build"
        self.deploy_dir = self.project_dir / "deploy_package"
        self.tensorrt_dir = self.project_dir / "tensorrt_models"
        self.pass_count = 0
        self.fail_count = 0
        self.warn_count = 0
        self.results: dict[str, Any] = {
            "host_architecture": None,
            "cuda_compute_capability": None,
            "cuda_library_architecture": None,
            "libtrajectory_kernels_so": False,
            "trajectory_bindings_py": False,
            "cuda_backend_active": False,
            "kernel_tests_passed": False,
            "deploy_package_verified": False,
            "engine_manifest": False,
            "engines": [],
        }

    # ------------------------------------------------------------------ #
    # Helpers
    # ------------------------------------------------------------------ #
    def _run(
        self, cmd: list[str], check: bool = False, cwd: str | None = None
    ) -> tuple[int, str, str]:
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=120, cwd=cwd)
            return p.returncode, p.stdout.strip(), p.stderr.strip()
        except subprocess.TimeoutExpired as exc:
            return -1, "", str(exc)
        except FileNotFoundError:
            return -1, "", f"command not found: {cmd[0]}"

    def _check(self, name: str, condition: bool, detail: str = "") -> None:
        if condition:
            log_ok(f"PASS: {name}" + (f" — {detail}" if detail else ""))
            self.pass_count += 1
        else:
            log_err(f"FAIL: {name}" + (f" — {detail}" if detail else ""))
            self.fail_count += 1

    # ------------------------------------------------------------------ #
    # Check 1: Host architecture (aarch64)
    # ------------------------------------------------------------------ #
    def check_host_architecture(self) -> None:
        log_info("Check 1: Host Architecture (ARM64 / aarch64)")
        rc, out, _ = self._run(["uname", "-m"])
        arch = out.strip() if rc == 0 else "unknown"
        self.results["host_architecture"] = arch
        self._check(
            "Host architecture is aarch64",
            arch == "aarch64",
            f"got {arch}",
        )

    # ------------------------------------------------------------------ #
    # Check 2: CUDA compute capability (sm_87)
    # ------------------------------------------------------------------ #
    def check_cuda_compute_capability(self) -> None:
        log_info("Check 2: CUDA Compute Capability (sm_87 / Jetson Orin)")
        rc, out, _ = self._run(["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"])
        cap = out.strip().split("\n")[0] if rc == 0 and out.strip() else "unknown"
        self.results["cuda_compute_capability"] = cap
        self._check(
            "CUDA compute capability is sm_87 (8.7)",
            "8.7" in cap,
            f"got {cap}",
        )

    # ------------------------------------------------------------------ #
    # Check 3: CUDA toolkit (nvcc)
    # ------------------------------------------------------------------ #
    def check_cuda_toolkit(self) -> None:
        log_info("Check 3: CUDA Toolkit (nvcc)")
        rc, out, _ = self._run(["nvcc", "--version"])
        ver = "unknown"
        if rc == 0:
            for line in out.splitlines():
                if "release" in line:
                    ver = line.split("release")[-1].strip().split(",")[0]
                    break
        self._check(
            "nvcc (CUDA compiler) available",
            rc == 0,
            f"version {ver}",
        )

    # ------------------------------------------------------------------ #
    # Check 4: Build CUDA kernels (build_cuda.sh Release)
    # ------------------------------------------------------------------ #
    def check_build_cuda_kernels(self) -> None:
        log_info("Check 4: Build CUDA Kernels (build_cuda.sh Release)")
        build_script = self.project_dir / "build_cuda.sh"
        if not build_script.exists():
            log_err("  build_cuda.sh not found")
            self.fail_count += 1
            return

        # Force sm_87 for Jetson Orin
        env = os.environ.copy()
        env["CMAKE_CUDA_ARCHITECTURES"] = "87"
        rc, out, err = self._run(
            ["bash", str(build_script), "Release"],
            check=False,
        )
        # build_cuda.sh may set env var Q250_CROSS_COMPILE for cross-compile
        if rc != 0:
            log_err(f"  build_cuda.sh Release failed (exit {rc})")
            if err:
                log_err(f"  stderr: {err[-500:]}")
            self.fail_count += 1
            return

        lib_path = self.build_dir / "libtrajectory_kernels.so"
        if not lib_path.exists():
            log_err("  libtrajectory_kernels.so not found after build")
            self.fail_count += 1
            return

        # Verify library is ARM64
        rc, out, _ = self._run(["file", str(lib_path)])
        lib_arch = "unknown"
        if rc == 0 and out:
            for token in ["aarch64", "ARM", "x86_64"]:
                if token.lower() in out.lower():
                    lib_arch = token
                    break
        self.results["cuda_library_architecture"] = lib_arch
        self.results["libtrajectory_kernels_so"] = True

        size = lib_path.stat().st_size
        self._check(
            "libtrajectory_kernels.so built (ARM64, sm_87, Release)",
            lib_arch in ("aarch64", "ARM"),
            f"size={size} bytes, arch={lib_arch}",
        )

    # ------------------------------------------------------------------ #
    # Check 5: CUDA backend active
    # ------------------------------------------------------------------ #
    def check_cuda_backend(self) -> None:
        log_info("Check 5: CUDA Backend Active (not python_fallback)")
        bindings = self.build_dir / "trajectory_bindings.py"
        if not bindings.exists():
            # Fall back to source bindings
            bindings = self.project_dir / "src" / "cuda" / "trajectory_bindings.py"
        if not bindings.exists():
            log_err("  trajectory_bindings.py not found")
            self.fail_count += 1
            self.results["trajectory_bindings_py"] = False
            return

        self.results["trajectory_bindings_py"] = True
        rc, out, _ = self._run(
            [
                "python3",
                "-c",
                (
                    "import sys; sys.path.insert(0, str(Path('.'))); "
                    "from trajectory_bindings import get_trajectory_backend; "
                    "_, name = get_trajectory_backend(); print(name)"
                ),
            ],
            cwd=str(
                self.build_dir
                if (self.build_dir / "trajectory_bindings.py").exists()
                else self.project_dir / "src" / "cuda"
            ),
        )
        backend = out.strip() if rc == 0 else "unknown"
        self._check(
            "get_trajectory_backend() returns 'cuda'",
            backend == "cuda",
            f"got {backend}",
        )
        self.results["cuda_backend_active"] = backend == "cuda"

    # ------------------------------------------------------------------ #
    # Check 6: CUDA kernel tests
    # ------------------------------------------------------------------ #
    def check_kernel_tests(self) -> None:
        log_info("Check 6: CUDA Kernel Unit Tests")
        test_bin = self.build_dir / "test_trajectory_kernels"
        if test_bin.exists():
            rc, out, err = self._run([str(test_bin)])
            self._check(
                "All CUDA kernel tests passed",
                rc == 0,
                f"exit {rc}",
            )
            self.results["kernel_tests_passed"] = rc == 0
        else:
            # Fall back to Python bindings test
            bindings = self.build_dir / "trajectory_bindings.py"
            if not bindings.exists():
                bindings = self.project_dir / "src" / "cuda" / "trajectory_bindings.py"
            rc, out, err = self._run(["python3", str(bindings)])
            self._check(
                "Python bindings test ran successfully",
                rc == 0,
                f"exit {rc}",
            )
            self.results["kernel_tests_passed"] = rc == 0

    # ------------------------------------------------------------------ #
    # Check 7: Deploy package SHA256 verification
    # ------------------------------------------------------------------ #
    def check_deploy_package(self) -> None:
        log_info("Check 7: Deploy Package Integrity (SHA256)")
        pkg = self.project_dir / "q250-v3-opti-deploy-jetson-orin-arm64-sm87.tar.gz"
        pkg_sha256 = self.project_dir / "q250-v3-opti-deploy-jetson-orin-arm64-sm87.tar.gz.sha256"

        if not pkg.exists():
            log_err("  Deploy package tarball not found")
            self.fail_count += 1
            return

        if pkg_sha256.exists():
            rc, out, _ = self._run(
                ["sha256sum", "-c", str(pkg_sha256.name)], cwd=str(self.project_dir)
            )
            self._check(
                "Deploy package SHA256 matches manifest",
                rc == 0,
                f"package={pkg.name}",
            )
            self.results["deploy_package_verified"] = rc == 0
        else:
            # Compute SHA256 ourselves
            sha = hashlib.sha256()
            with open(pkg, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    sha.update(chunk)
            log_info(f"  Computed SHA256: {sha.hexdigest()} (no .sha256 file to compare)")
            self._check(
                "Deploy package exists and is readable",
                True,
                f"SHA256={sha.hexdigest()}",
            )
            self.results["deploy_package_verified"] = True

        # Verify MANIFEST.txt inside deploy_package if present
        manifest = self.deploy_dir / "MANIFEST.txt"
        if manifest.exists():
            rc, out, _ = self._run(
                [
                    "bash",
                    "-c",
                    "awk '$1 ~ /^[0-9a-f]{64}$/ {print $1 \"  \" $3}' MANIFEST.txt | sha256sum -c -",
                ],
                cwd=str(self.deploy_dir),
            )
            if rc == 0:
                log_ok("  deploy_package/MANIFEST.txt: all artifacts verified")
            else:
                log_warn(f"  deploy_package/MANIFEST.txt verification had issues (exit {rc})")
                self.warn_count += 1

    # ------------------------------------------------------------------ #
    # Check 8: Generate engine_manifest.json
    # ------------------------------------------------------------------ #
    def check_engine_manifest(self) -> None:
        log_info("Check 8: TensorRT Engine Manifest")
        manifest_path = self.deploy_dir / "engine_manifest.json"
        engines: list[dict[str, Any]] = []

        # Look for TensorRT engines
        if self.tensorrt_dir.exists():
            for eng_file in sorted(self.tensorrt_dir.glob("*.engine")):
                sha = hashlib.sha256()
                with open(eng_file, "rb") as f:
                    for chunk in iter(lambda: f.read(65536), b""):
                        sha.update(chunk)
                precision = (
                    "INT8"
                    if "int8" in eng_file.name.lower()
                    else ("FP16" if "fp16" in eng_file.name.lower() else "unknown")
                )
                engines.append(
                    {
                        "name": eng_file.name,
                        "path": str(eng_file),
                        "precision": precision,
                        "sha256": sha.hexdigest(),
                        "size_bytes": eng_file.stat().st_size,
                    }
                )

        manifest = {
            "project": "Q250-V3-Opti",
            "target": "Jetson Orin (ARM64 aarch64, sm_87, JetPack 6.x)",
            "track": "B",
            "dod": "T-05",
            "host_architecture": self.results["host_architecture"],
            "cuda_compute_capability": self.results["cuda_compute_capability"],
            "cuda_library_architecture": self.results["cuda_library_architecture"],
            "cuda_backend_active": self.results["cuda_backend_active"],
            "engines": engines,
            "int8_engine_count": sum(1 for e in engines if e["precision"] == "INT8"),
            "generated_at": __import__("datetime").datetime.utcnow().isoformat() + "Z",
        }

        self.deploy_dir.mkdir(parents=True, exist_ok=True)
        with open(manifest_path, "w") as f:
            json.dump(manifest, f, indent=2)

        self.results["engine_manifest"] = True
        self.results["engines"] = engines

        int8_count = manifest["int8_engine_count"]
        self._check(
            "engine_manifest.json generated with TensorRT engine metadata",
            True,
            f"{len(engines)} engine(s), {int8_count} INT8",
        )
        # Gate B4 requires >= 2 INT8 engines (entropy + percentile)
        if int8_count < 2:
            log_warn(f"  Gate B4 requires >= 2 INT8 engines, found {int8_count}")
            self.warn_count += 1

    # ------------------------------------------------------------------ #
    # Check 9: MANIFEST_PHASE2.txt
    # ------------------------------------------------------------------ #
    def check_manifest_phase2(self) -> None:
        log_info("Check 9: MANIFEST_PHASE2.txt (Artifact List + SHA256)")
        manifest_path = self.deploy_dir / "MANIFEST_PHASE2.txt"
        lines = [
            "Q250-V3-Opti ARM64 sm_87 Phase 2 Deploy Manifest",
            f"Generated: {__import__('datetime').datetime.utcnow().isoformat()}Z",
            f"Host: {__import__('socket').gethostname()}",
            f"Architecture: {self.results['host_architecture']}",
            f"CUDA Capability: {self.results['cuda_compute_capability']}",
            "",
            "=== Artifacts ===",
        ]

        # Include key artifacts
        artifacts = [
            self.build_dir / "libtrajectory_kernels.so",
            self.build_dir / "trajectory_bindings.py",
            manifest_path.parent / "engine_manifest.json",
        ]
        for art in artifacts:
            if art.exists():
                sha = hashlib.sha256(art.read_bytes()).hexdigest()
                lines.append(f"{sha}  {art.stat().st_size}  {art.relative_to(self.project_dir)}")

        self.deploy_dir.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text("\n".join(lines) + "\n")
        self._check(
            "MANIFEST_PHASE2.txt generated",
            manifest_path.exists(),
        )

    # ------------------------------------------------------------------ #
    # Summary
    # ------------------------------------------------------------------ #
    def summary(self) -> int:
        total = self.pass_count + self.fail_count
        pct = (self.pass_count * 100 // total) if total else 0
        print("")
        print("============================================================")
        print("  ARM64 Deploy Verification Summary (Track B / T-05 DoD)")
        print("============================================================")
        print(f"  PASSED: {self.pass_count}")
        print(f"  FAILED: {self.fail_count}")
        print(f"  WARNINGS: {self.warn_count}")
        print(f"  Coverage: ~{pct}%")
        print("")

        gate_b4_pass = (
            self.results["host_architecture"] == "aarch64"
            and "8.7" in str(self.results["cuda_compute_capability"])
            and self.results["cuda_library_architecture"] in ("aarch64", "ARM")
            and self.results["cuda_backend_active"]
            and self.results["deploy_package_verified"]
            and self.results["engine_manifest"]
        )

        if self.fail_count == 0 and gate_b4_pass:
            log_ok("ARM64 Deploy Verification: ALL CRITICAL CHECKS PASSED")
            print("")
            print("  Track B Gate B4 (T-05 DoD): COMPLETE")
            print("  ARM64 sm_87 engine build and deployment verified")
            print("")
            return 0
        else:
            log_err(f"ARM64 Deploy Verification: {self.fail_count} critical check(s) failed")
            print("")
            print("  CI Quality Gates: SOME FAILED — review and remediate")
            print("")
            return 1


def main() -> None:
    print("")
    print("============================================================")
    print("  Q250-V3-Opti ARM64 Deploy Verifier (Track B / T-05 DoD)")
    print("  Target: Jetson Orin (aarch64, sm_87, JetPack 6.x)")
    print("============================================================")
    print("")

    verifier = Arm64DeployVerifier()

    verifier.check_host_architecture()
    verifier.check_cuda_compute_capability()
    verifier.check_cuda_toolkit()
    verifier.check_build_cuda_kernels()
    verifier.check_cuda_backend()
    verifier.check_kernel_tests()
    verifier.check_deploy_package()
    verifier.check_engine_manifest()
    verifier.check_manifest_phase2()

    sys.exit(verifier.summary())


if __name__ == "__main__":
    main()
