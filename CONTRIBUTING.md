# Q250-V3-Opti Contributing Guide

## Branch Protection & PR Requirements

### Protected Branches
- **main** - Primary branch, protected with required status checks
- **develop** - Development branch (if created), will have same protections

### Required Status Checks for PR Merge

All PRs targeting `main` must pass the following status checks before merging:

| Check Name | Description | Runner |
|------------|-------------|--------|
| **CI Summary (8 Phase 1 Quality Gates)** | Aggregate gate summarizing all Phase 1 quality gates (Lint, Unit Tests, MAVLink Gen, Docker Build/Compose, CUDA Build, TensorRT FP16/INT8) | ubuntu-latest (summary), self-hosted g5 (CUDA/TensorRT) |
| **Gate 6: CUDA Build & Kernel Tests (sm_86)** | Full CUDA kernel compilation, CMake configuration for sm_86 (A10G), ctest execution on GPU | Self-hosted AWS g5.xlarge (A10G, CUDA 12.2) |

### PR Gate Enforcement

- **Require status checks to pass before merging**: ✅ Enabled
- **Require branches to be up to date before merging**: ✅ Enabled (strict mode)
- **Required checks**: Both checks listed above must pass
- **Admin enforcement**: ❌ Disabled (admins can bypass if needed)

### Workflow Triggers

The CI workflow runs on:
- Push to `main` or `develop`
- Pull requests targeting `main` or `develop`
- Manual workflow dispatch

### Self-Hosted Runner Requirements

The **cuda-build** job requires a self-hosted runner with labels:
- `self-hosted`
- `cuda`
- `g5`

This runner must be an AWS g5.xlarge instance (NVIDIA A10G, 24GB VRAM) with:
- CUDA 12.2+
- CMake 3.20+
- cuDNN 8.x
- TensorRT 8.6+

### Testing the PR Gate

1. Create a feature branch from `main`
2. Make changes that trigger the CI workflow (e.g., modify CUDA kernels, CMakeLists, or any source file)
3. Open a PR targeting `main`
4. Verify both required checks appear in the PR checks section
5. The **Merge** button remains disabled until both checks report success (green)
6. If `cuda-build` fails, fix the issue and push new commits - the check will re-run

### Local Validation Before Push

```bash
# Run lint and format checks locally
black . && isort . && ruff check --output-format=github .

# Run unit tests
python -m pytest bridge/tests/ -v
python -m pytest voice/tests/ -v -k "not asr" --ignore=voice/realtime_asr_pipeline.py

# Validate CUDA build (requires g5 runner or local sm_86 environment)
cd build && cmake .. -DCMAKE_BUILD_TYPE=Release -DCMAKE_CUDA_ARCHITECTURES=86 -DBUILD_TESTING=ON -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
cmake --build . -j$(nproc)
ctest --output-on-failure -V
```

### Rollback Procedure

If branch protection needs to be temporarily disabled:

1. Go to Repository Settings → Branches → Branch protection rules
2. Edit the `main` branch rule
3. Uncheck "Require status checks to pass before merging" (or remove specific contexts)
4. Save changes
5. **Re-enable immediately after emergency merge**

### Related Documentation

- [CI Workflow Configuration](.github/workflows/ci.yml)
- [CUDA Build Environment Setup](docs/SM86_TRACK_A_ENV_PREP.md)
- [Software Versions Manifest](docs/SOFTWARE_VERSIONS.md)
- [GitHub Actions Self-Hosted Runner Setup](deployment/github-self-hosted-runner-g5.md)

---

*Last updated: 2026-12-08 | Branch protection configured with cuda-build gate*