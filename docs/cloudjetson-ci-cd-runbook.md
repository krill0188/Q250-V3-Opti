# CloudJetson CI/CD Runbook

Q250-V3-Opti Track B — CloudJetson AGX Orin Provisioning & Pipeline Execution

## Overview

This runbook documents the complete procedure for provisioning a CloudJetson AGX Orin 64GB instance and configuring it for CI/CD pipeline execution as part of Track B Target Characteristic DoD validation.

CloudJetson is the CI/CD backup execution path. The physical Jetson Orin is the primary path. CloudJetson provides sm_87 hardware with 2 DLA cores at ~$1.70/hour, enabling Track B gates that cannot run on AWS g5.xlarge (sm_86).

## Prerequisites

### 1. CLOUDJETSON_API_KEY (Required)
Obtain your API key from: https://cloudjetson.com/settings/api-keys

Required scopes: `gpu:create`, `gpu:read`, `gpu:destroy`

Configure as GitHub repository secret `CLOUDJETSON_API_KEY` or export locally:
```bash
export CLOUDJETSON_API_KEY=<your-api-key>
```

### 2. Required Tools (local terminal)
```bash
curl, jq, ssh-keygen, ssh, scp, rsync, base64
```

### 3. SSH Key
The provisioning scripts generate/use an ed25519 SSH key at:
```
~/.ssh/q250_jetson_orin_cloudjetson_key
```

## Procedure A: Provision via GitHub Actions (CI/CD)

### Step 1: Configure GitHub Secret
In your GitHub repository Settings → Secrets and variables → Actions:
- Add repository secret: `CLOUDJETSON_API_KEY` = your CloudJetson API key

### Step 2: Trigger Provisioning Workflow
Go to: Actions → "Q250-V3-Opti CloudJetson Jetson Orin Provisioning (Track B)"
Click "Run workflow" and configure:

| Input | Value | Description |
|-------|-------|-------------|
| action | `provision-and-validate` | Provision + run validation |
| instance_type | `jetson-agx-orin-64gb` | AGX Orin 64GB (sm_87, 2 DLA) |
| region | `us-west-2` | CloudJetson region |
| instance_name | `q250-jetson-orin-track-b` | Instance name tag |
| disk_size_gb | `200` | Disk size in GB |
| validation_stage | `all` | Full pipeline |
| dry_run | `false` | Actually provision |

### Step 3: Monitor Provisioning
The workflow will:
1. Verify `CLOUDJETSON_API_KEY` secret
2. Generate ed25519 SSH key pair
3. Upload public key to CloudJetson `/ssh-keys`
4. POST `/instances` with user_data (cloud-init: JetPack 6.x, CUDA 12.x, TensorRT 10.x, build sm_87)
5. Poll instance until `active` status (3-5 min)
6. Wait for SSH readiness (3-5 min for cloud-init)
7. Verify hardware: ARM64, sm_87, DLA cores via TensorRT
8. Save `.cloudjetson_instance_info` artifact

### Step 4: Monitor Validation
The validation job (`jetson-validation.yml` or same workflow) will:
1. Download instance info artifact
2. SSH into the instance
3. Run `ssh_jetson_setup.sh --stage all` (7 stages)
4. Upload deploy package + checksum as artifacts
5. Publish to GitHub Release (on tag push)

### Step 5: Deprovision (When Done)
To stop billing, run the workflow with `action: deprovision` or:
```bash
curl -s -X DELETE "https://api.cloudjetson.com/v1/instances/${INSTANCE_ID}" \
  -H "Authorization: Bearer ${CLOUDJETSON_API_KEY}"
```

## Procedure B: Provision via CLI Script

### Dry Run (Validate Config Only)
```bash
./scripts/cloud/jetson-orin/provision_cloudjetson.sh --dry-run
```

### Full Provision
```bash
export CLOUDJETSON_API_KEY=<your-api-key>
./scripts/cloud/jetson-orin/provision_cloudjetson.sh \
  --instance-type jetson-agx-orin-64gb \
  --region us-west-2 \
  --disk-size 200 \
  --instance-name q250-jetson-orin-track-b
```

### Output
```
============================================================
  CloudJetson Jetson Orin Instance Provisioned (Track B)
============================================================
  Instance ID:   cj-instance-12345
  Instance Type: jetson-agx-orin-64gb
  Region:        us-west-2
  Public IP:     54.123.45.67
  SSH:           ssh -i ~/.ssh/q250_jetson_orin_cloudjetson_key ubuntu@54.123.45.67
  Est. Cost:     ~$1.70/hour (AGX Orin 64GB)
============================================================
```

Instance info saved to:
- `/tmp/q250_jetson_orin_cloudjetson_info.sh`
- `scripts/cloud/jetson-orin/../../../.cloudjetson_instance_info`

## Procedure C: Run Validation Pipeline on Provisioned Instance

Once provisioned, run the full Track B pipeline:

```bash
INSTANCE_IP=<public-ip-from-provisioning>
KEY_FILE=~/.ssh/q250_jetson_orin_cloudjetson_key

# Full pipeline (all 7 stages)
./scripts/ssh_jetson_setup.sh \
  --host "${INSTANCE_IP}" \
  --user ubuntu \
  --key "${KEY_FILE}" \
  --stage all

# Or run individual stages:
./scripts/ssh_jetson_setup.sh --host "${INSTANCE_IP}" --user ubuntu --key "${KEY_FILE}" --stage deploy
./scripts/ssh_jetson_setup.sh --host "${INSTANCE_IP}" --user ubuntu --key "${KEY_FILE}" --stage build
./scripts/ssh_jetson_setup.sh --host "${INSTANCE_IP}" --user ubuntu --key "${KEY_FILE}" --stage calibrate
./scripts/ssh_jetson_setup.sh --host "${INSTANCE_IP}" --user ubuntu --key "${KEY_FILE}" --stage dla
./scripts/ssh_jetson_setup.sh --host "${INSTANCE_IP}" --user ubuntu --key "${KEY_FILE}" --stage power_thermal
./scripts/ssh_jetson_setup.sh --host "${INSTANCE_IP}" --user ubuntu --key "${KEY_FILE}" --stage benchmark
./scripts/ssh_jetson_setup.sh --host "${INSTANCE_IP}" --user ubuntu --key "${KEY_FILE}" --stage package
```

## Track B 6 Critical Gates

| Gate | Area | Acceptance Criteria | Script |
|------|------|--------------------|--------|
| Gate 1 | DLA Execution | `builder.num_DLA_cores > 0` AND engine deserialization + context creation succeeds | `jetson_phase2_validate.sh` lines 40-94 |
| Gate 2 | Native INT8 Cache | `.calib` created, hash match, rtol < 1e-2 via inference comparison | `jetson_phase2_validate.sh` lines 111-186 |
| Gate 3 | ARM64 sm_87 Engine | Native build with `CMAKE_CUDA_ARCHITECTURES=87`, `file` shows aarch64/ARM | `jetson_phase2_validate.sh` lines 241-263 |
| Gate 4 | Power/Thermal MAXN | `nvpmodel -m 0`, tegrastats 60s, 0 throttle, max temp ≤85°C | `jetson_phase2_validate.sh` lines 329-457 |
| Gate 5 | ARM64 Deploy Package | SHA256 MANIFEST verification, instant-run backend=cuda | `jetson_phase2_validate.sh` lines 469-565 |
| Gate 6 | Integration | Sequential gates 1-5 PASS + full test suite (195 tests) + final package | `jetson_phase2_validate.sh` lines 575-597 |

## Evidence Artifacts

All artifacts are automatically uploaded as GitHub Actions artifacts (30-day retention):

| Artifact | Description | Location |
|----------|-------------|----------|
| `.cloudjetson_instance_info` | Instance ID, IP, key, region, type | Workspace root |
| `q250-v3-opti-gpu-*.tar.gz` | Deploy package (engines, calibs, bindings, headers) | Project root |
| `q250-v3-opti-gpu-*.tar.gz.sha256` | SHA256 checksum of deploy package | Project root |
| `tegrastats_*.log` | Power/thermal profiling (60s MAXN) | `profiling/` on instance |
| `reports/dla_mode_validation.json` | DLA execution mode validation report | `reports/` on instance |
| `gate_results.json` | Aggregated gate results | Project root |

## Cost Management

| Instance Type | Hourly Cost | DLA Cores | Memory | Use Case |
|--------------|-------------|-----------|--------|----------|
| jetson-agx-orin-64gb | ~$1.70/hr | 2 | 64GB | Primary Track B validation |
| jetson-orin-nx-16gb | ~$1.20/hr | 1 | 16GB | Fallback (1 DLA core) |
| jetson-orin-nx-8gb | ~$0.90/hr | 0-1 | 8GB | Limited validation |

**Billing stops when instance is deprovisioned.** Always deprovision after validation completes.

## Troubleshooting

### Issue: CLOUDJETSON_API_KEY not configured
```
Error: CLOUDJETSON_API_KEY environment variable not set.
```
**Fix:** Export the API key or configure as GitHub secret.

### Issue: Instance not active after 30 attempts
```
Error: Instance not active after 30 attempts (status: provisioning)
```
**Fix:** CloudJetson instances typically take 3-5 minutes. Check instance status via CloudJetson dashboard or API GET /instances/{id}.

### Issue: SSH not ready
```
Error: SSH not ready after 30 attempts
```
**Fix:** cloud-init may still be running. Wait additional 5 minutes and retry SSH connection.

### Issue: ARM64 not confirmed
```
Warning: ARM64 not confirmed - check instance type
```
**Fix:** Verify instance type is `jetson-agx-orin-64gb` (ARM64). Orin NX variants are also ARM64 but may have fewer resources.

### Issue: sm_87 not confirmed
```
Warning: sm_87 not confirmed - check GPU
```
**Fix:** Verify the instance is actually a Jetson Orin (sm_87), not a different NVIDIA GPU.

### Issue: DLA cores = 0
```
Warning: No DLA cores available
```
**Fix:** AGX Orin 64GB has 2 DLA cores. Orin NX 16GB has 1. Orin NX 8GB may have 0-1. Gate 1 will warn but continue with GPU fallback.

### Issue: High cost from running instance
Always deprovision when not in use:
```bash
# Via GitHub Actions: workflow_dispatch action=deprovision
# Via API: DELETE /instances/{instance_id}
```

## Multi-Vendor Fallback

If CloudJetson is unavailable, alternative providers:

| Provider | Script | Status |
|----------|--------|--------|
| CloudJetson | `scripts/cloud/jetson-orin/provision_cloudjetson.sh` | Primary (verified) |
| Lambda Labs | `scripts/cloud/jetson-orin/provision_lambda_labs.sh` | Script ready, API unvalidated |
| RunPod | `scripts/cloud/jetson-orin/provision_runpod.sh` | Script ready, API unvalidated |
| Seeed Studio | `scripts/cloud/jetson-orin/provision_seeed.sh` | Script ready, Orin NX 16GB only |

## File Reference

| File | Purpose |
|------|---------|
| `.github/workflows/cloudjetson-provision.yml` | GitHub Actions provisioning workflow |
| `.github/workflows/jetson-validation.yml` | GitHub Actions validation workflow |
| `scripts/cloud/jetson-orin/provision_cloudjetson.sh` | CLI provisioning script |
| `scripts/cloud/jetson-orin/user_data_jetson_orin.sh` | cloud-init user data (JetPack, CUDA, TensorRT, build) |
| `scripts/provision_cloudjetson.sh` | Alternative provisioning (app.cloudj.net API) |
| `scripts/ssh_jetson_setup.sh` | 7-stage SSH validation pipeline |
| `scripts/jetson_pipeline.sh` | Complementary validation script |
| `scripts/jetson_phase2_validate.sh` | 6-gate Track B validation script |
| `docs/cloudjetson-ci-cd-architecture.md` | System architecture with Mermaid diagrams |
| `docs/cloudjetson-ci-cd-openapi.yaml` | CloudJetson API OpenAPI 3.0 spec |
| `docs/adr/2026-12-15-cloudjetson-ci-cd-provisioning.md` | ADR for CloudJetson CI/CD decisions |

## Approval

- Architect (김명진): ✅ Approved 2026-12-15
- Track B Consensus: Motion t_07a679ec Action item 2/4