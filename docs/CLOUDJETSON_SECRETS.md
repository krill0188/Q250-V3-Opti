# GitHub Secrets — CloudJetson Access Configuration

Repository: `krill0188/Q250-V3-Opti`
Task: `t_d00dcece` — Configure GitHub Secrets for CloudJetson access

## Overview

This document describes the GitHub repository secrets required for CloudJetson AGX Orin 64GB access and CI/CD integration with the Jetson Orin validation pipeline.

## Required Secrets

| Secret | Description | Source / Default | Status |
|--------|-------------|------------------|--------|
| `JETSON_HOST` | Jetson Orin public IP or hostname | CloudJetson provision output | ✅ Configured |
| `JETSON_USER` | SSH username on Jetson Orin | Default: `ubuntu` | ✅ Configured |
| `JETSON_PORT` | SSH port on Jetson Orin | Default: `22` | ✅ Configured |
| `JETSON_KEY_BASE64` | base64-encoded SSH private key | `base64 -w 0 < ~/.ssh/q250_jetson_orin_cloudjetson_key` | ✅ Configured |
| `JETSON_CALIB_DIR` | Remote calibration data directory | Default: `/home/ubuntu/data/drone_datasets/processed/drone_audio` | ✅ Configured |
| `JETSON_CHECKPOINT_DIR` | Remote checkpoint directory | Default: `/home/ubuntu/checkpoints` | ✅ Configured |
| `CLOUDJETSON_API_KEY` | CloudJetson API key (gpu:create, gpu:read, gpu:destroy) | CloudJetson dashboard | ⚠️ Needs configuration |

## Usage

### Configure all secrets (interactive)

```bash
cd /Users/amaster/projectm/Q250-V3-Opti
./scripts/configure_github_secrets.sh
```

### Set CLOUDJETSON_API_KEY manually

```bash
gh secret set CLOUDJETSON_API_KEY --repo krill0188/Q250-V3-Opti
```

### Set JETSON_KEY_BASE64 manually

```bash
# Linux (GNU coreutils)
base64 -w 0 < ~/.ssh/q250_jetson_orin_cloudjetson_key \| gh secret set JETSON_KEY_BASE64 --repo krill0188/Q250-V3-Opti

# macOS (BSD base64)
base64 -b 0 < ~/.ssh/q250_jetson_orin_cloudjetson_key \| gh secret set JETSON_KEY_BASE64 --repo krill0188/Q250-V3-Opti
```

### List all secrets

```bash
gh secret list --repo krill0188/Q250-V3-Opti
```

## Verification

### Check secrets exist

```bash
./scripts/configure_github_secrets.sh
# The script verifies all required secrets are present
```

### Verify SSH key validity

```bash
ssh-keygen -l -f ~/.ssh/q250_jetson_orin_cloudjetson_key.pub
# Should output: 256 SHA256:... q250-jetson-orin-cloudjetson (ED25519)
```

### Test CloudJetson API connectivity

```bash
export CLOUDJETSON_API_KEY="your-api-key"
./scripts/provision_cloudjetson.sh --dry-run
```

## Infrastructure Registry

The infrastructure registry entry is maintained at:
`infra/registry/cloudjetson-orin.yaml`

This file tracks instance details, SSH key paths, GitHub secret mappings, and rollback procedures.

## Rollback Plan

### Remove all CloudJetson-related GitHub secrets

```bash
gh secret delete CLOUDJETSON_API_KEY --repo krill0188/Q250-V3-Opti
gh secret delete JETSON_HOST --repo krill0188/Q250-V3-Opti
gh secret delete JETSON_USER --repo krill0188/Q250-V3-Opti
gh secret delete JETSON_PORT --repo krill0188/Q250-V3-Opti
gh secret delete JETSON_KEY_BASE64 --repo krill0188/Q250-V3-Opti
gh secret delete JETSON_CALIB_DIR --repo krill0188/Q250-V3-Opti
gh secret delete JETSON_CHECKPOINT_DIR --repo krill0188/Q250-V3-Opti
```

### Destroy CloudJetson instance

```bash
./scripts/provision_cloudjetson.sh --destroy --instance <instance-id>
```

### Remove local SSH keys

```bash
rm ~/.ssh/q250_jetson_orin_cloudjetson_key
rm ~/.ssh/q250_jetson_orin_cloudjetson_key.pub
```

### Remove infrastructure registry

```bash
rm infra/registry/cloudjetson-orin.yaml
```

## Security Notes

- **Do NOT store secret values in plain text or in version control.**
- SSH private keys are stored locally only (`~/.ssh/`), never in GitHub secrets as raw values — only base64-encoded for CI use.
- `CLOUDJETSON_API_KEY` should have minimal scopes: `gpu:create`, `gpu:read`, `gpu:destroy`.
- Rotate API keys periodically via the CloudJetson dashboard.

## Related Files

- `.github/workflows/jetson-validation.yml` — CI workflow using JETSON_* secrets
- `scripts/provision_cloudjetson.sh` — CloudJetson instance provisioning (uses CLOUDJETSON_API_KEY)
- `scripts/ssh_jetson_setup.sh` — SSH automation for Jetson validation pipeline
- `infra/registry/cloudjetson-orin.yaml` — Infrastructure registry entry
- `config/jetson.env.example` — Local environment configuration template
