# ADR-2026-12-15-001: CloudJetson AGX Orin CI/CD Provisioning & Pipeline Configuration

## 상태
승인됨

## 배경
Agora Motion t_07a679ec Action item 2/4: Provision CloudJetson AGX Orin instance and configure for CI/CD pipeline execution.

Track B consensus (ADR-2026-12-06-001): Physical Jetson Orin (sm_87) is primary execution path; CloudJetson is provisioned in parallel as CI/CD backup for Target Characteristic DoD validation.

CloudJetson is the sole verified provider of Jetson AGX Orin 64GB (sm_87, 2 DLA cores) at ~$1.70/hour. All 5 hardware-dependent Track B gates (DLA execution, native INT8 cache, ARM64 TensorRT engine, MAXN power/thermal profiling, ARM64 deploy package) require sm_87 hardware not available on AWS g5.xlarge (sm_86).

Existing provisioning infrastructure:
- `scripts/cloud/jetson-orin/provision_cloudjetson.sh` — Bash provisioning script (API v1, api.cloudjetson.com)
- `scripts/provision_cloudjetson.sh` — Alternative provisioning script (app.cloudj.net API)
- `scripts/cloud/jetson-orin/user_data_jetson_orin.sh` — cloud-init user data (JetPack 6.x, CUDA 12.x, TensorRT, build sm_87)
- `.github/workflows/cloudjetson-provision.yml` — GitHub Actions: provision/validate/deprovision + hardware verification
- `.github/workflows/jetson-validation.yml` — SSH orchestration: 6-stage validation pipeline via ssh_jetson_setup.sh
- `scripts/ssh_jetson_setup.sh` — 7-stage pipeline: deploy → build → calibrate → dla → power_thermal → benchmark → package

Missing: No CLOUDJETSON_API_KEY configured (operational user action required). No architecture document or OpenAPI spec exists for the CloudJetson integration.

## 결정

### 1. CloudJetson as designated CI/CD provider for Track B
CloudJetson AGX Orin 64GB (sm_87) is the designated cloud provider for Track B CI/CD pipeline execution. Rationale:
- Sole verified provider of Jetson AGX Orin (sm_87) with DLA cores
- ~$1.70/hour (cost-effective vs physical procurement with 10+ week lead time)
- Instance ready in 3-5 minutes after provisioning
- ARM64 + sm_87 + DLA + JetPack 6.x + CUDA 12.x + TensorRT 10.x pre-installed via user_data

### 2. Provisioning flow (two paths)
**Path A: GitHub Actions (CI/CD)** — `cloudjetson-provision.yml`
- workflow_dispatch with action: provision | validate | provision-and-validate | deprovision
- Verifies CLOUDJETSON_API_KEY secret, uploads SSH key, provisions instance, waits for active + SSH ready
- Verifies ARM64 architecture, sm_87 compute capability, DLA cores via TensorRT
- Saves instance info artifact for downstream validation job

**Path B: CLI script** — `scripts/cloud/jetson-orin/provision_cloudjetson.sh`
- Same provisioning logic as GitHub Actions but executable from local terminal
- Supports --dry-run for config validation without API calls
- Saves instance info to `/tmp/q250_jetson_orin_cloudjetson_info.sh` and project `.cloudjetson_instance_info`

### 3. CI/CD pipeline execution on provisioned instance
After provisioning, `ssh_jetson_setup.sh` runs the 7-stage validation pipeline over SSH:
1. **deploy** — rsync source code, checkpoints, calibration data to Jetson
2. **build** — `CMAKE_CUDA_ARCHITECTURES=87 ./build_cuda.sh Release` + verify CUDA backend
3. **calibrate** — TensorRT INT8 entropy + percentile 99.9 calibration, comparison
4. **dla** — DLA core detection + DLA mode validation (DEFAULT/ALLOW/FORCE/FORBID)
5. **power_thermal** — MAXN mode, tegrastats monitoring, thermal threshold (≤85°C, 0 throttle)
6. **benchmark** — CUDA kernel + TensorRT inference benchmarks, system validation
7. **package** — deploy package with SHA256 manifest, download to local

### 4. Technology stack versions (pinned)
| Component | Version | Source |
|-----------|---------|--------|
| JetPack | 6.x | User data script (pre-installed on image) |
| CUDA | 12.x | JetPack 6.x |
| TensorRT | 10.x | JetPack 6.x |
| CUDA Arch | sm_87 | CMAKE_CUDA_ARCHITECTURES=87 |
| OS | Ubuntu 22.04 ARM64 | JetPack 6.x base |
| Python | 3.11+ | venv /opt/q250-venv |
| SSH | ed25519 | Generated per-run or existing |
| Instance type | jetson-agx-orin-64gb | CloudJetson catalog |
| Region | us-west-2 | Configurable via env/flag |
| Disk size | 200 GB | Configurable |

### 5. Secrets required (operational)
- `CLOUDJETSON_API_KEY` — CloudJetson API key with gpu:create, gpu:read, gpu:destroy scopes. Get from https://cloudjetson.com/settings/api-keys
- No AWS credentials needed for Track B (deferred until regression testing)

## 대안

| 옵션 | 장점 | 단점 | 결정 |
|------|------|------|------|
| CloudJetson AGX Orin 64GB | sm_87, 2 DLA cores, $1.70/hr, verified | External API dependency, API key required | **채택 (primary)** |
| CloudJetson Orin NX 16GB | sm_87, 1 DLA core, $1.20/r, cheaper | 1 DLA core (vs 2), 16GB memory | 대안 (fallback) |
| Physical Jetson Orin (procurement) | Zero recurring cost, full control | 10+ week lead, procurement blocked | 보류 (ADR-2026-11-28-001) |
| AWS g5.xlarge (A10G, sm_86) | Immediate, no cost | No DLA, no ARM64 native, no thermal | Track A only |
| Lambda Labs / RunPod / Seeed | Multi-vendor SPOF mitigation | Scripts ready but API access unvalidated | 보조 vendors |

## 결과

### 긍정적
- Track B 6 Critical Gates executable on sm_87 hardware without physical procurement
- CI/CD integration via GitHub Actions workflows (provision → validate → artifact upload)
- Hardware verification built into provisioning (ARM64, sm_87, DLA cores confirmed)
- Deploy package (SHA256 + instant-run verification) produced as release artifact
- Multi-vendor fallback scripts available (Lambda Labs, RunPod, Seeed Studio)

### 부정적/리스크
- CLOUDJETSON_API_KEY not yet configured (operational blocker — user must provide)
- ~$1.70/hour recurring cost while instance is running
- Network latency affects SSH/SCP transfer times (not benchmark timing — runs locally on Orin)
- CloudJetson API availability/rate limits (mitigated by 4-vendor fallback strategy)
- Instance must be deprovisioned after use to stop billing

### 완화 방안
- Dry-run mode validates all configuration before API calls (--dry-run flag)
- 30-minute timeout on provisioning job; 30 SSH retry attempts (5 min total)
- Hardware verification gates fail fast if ARM64/sm_87/DLA not confirmed
- Deploy package artifacts retained 30 days as GitHub Actions artifacts
- Multi-vendor provisioning scripts (cloudjetson, lambda_labs, runpod, seeed) for SPOF elimination

## 관련 문서
- `docs/adr/ADR-2026-12-06-001.md` — Two-Track validation strategy (sm_86 vs sm_87 gap analysis)
- `docs/adr/ADR-2026-12-06-002.md` — Track B hardware-dependent gap follow-up work items
- `docs/adr/ADR-2026-11-28-001.md` — Jetson Orin hardware procurement (physical, deferred)
- `docs/ARCHITECTURAL_CONSISTENCY_OVERSIGHT_SM86_SM87_RISK_VALIDATION.md` — Final architectural verdict
- `.github/workflows/cloudjetson-provision.yml` — CI/CD provisioning workflow
- `.github/workflows/jetson-validation.yml` — CI/CD validation workflow
- `scripts/cloud/jetson-orin/provision_cloudjetson.sh` — CLI provisioning script
- `scripts/cloud/jetson-orin/user_data_jetson_orin.sh` — cloud-init user data
- `scripts/ssh_jetson_setup.sh` — 7-stage SSH validation pipeline
- `scripts/jetson_pipeline.sh` — Complementary validation script
- `docs/cloudjetson-ci-cd-architecture.md` — System architecture (this ADR's companion)
- `docs/cloudjetson-ci-cd-openapi.yaml` — CloudJetson API OpenAPI specification
- `docs/cloudjetson-ci-cd-runbook.md` — CI/CD runbook

## 승인자
- Architect (김명진) — 2026-12-15
- Agora Consensus — Motion t_07a679ec (Action item 2/4)

--- End of ADR ---