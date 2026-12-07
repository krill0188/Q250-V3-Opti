# AWS g5.xlarge CI Runner Provisioning Setup Guide

This document explains how to configure AWS credentials and GitHub PAT for provisioning g5.xlarge self-hosted CI runners for Q250-V3-Opti.

## Prerequisites

1. **AWS Account** with permissions to:
   - EC2: RunInstances, DescribeInstances, CreateKeyPair, CreateSecurityGroup, etc.
   - IAM: GetCallerIdentity (for credential validation)

2. **GitHub Account** with:
   - Admin access to the Q250-V3-Opti repository
   - Ability to create Personal Access Tokens

---

## Step 1: Configure AWS Credentials

### Option A: Using AWS CLI (Recommended)

```bash
aws configure
# Enter your AWS Access Key ID, Secret Access Key, region (us-east-1), output format (json)
```

This creates/updates:
- `~/.aws/credentials` - Access keys
- `~/.aws/config` - Region and profile settings

### Option B: Manual File Creation

Create `/Users/amaster/.aws/credentials`:
```ini
[default]
aws_access_key_id = YOUR_AWS_ACCESS_KEY_ID
aws_secret_access_key = YOUR_AWS_SECRET_ACCESS_KEY
```

Create `/Users/amaster/.aws/config`:
```ini
[default]
region = us-east-1
output = json
```

**Set permissions:**
```bash
chmod 600 ~/.aws/credentials ~/.aws/config
```

### Verify AWS Credentials

```bash
aws sts get-caller-identity --region us-east-1
```

---

## Step 2: Create GitHub Personal Access Token

1. Go to: https://github.com/settings/tokens/new
2. Configure:
   - **Name**: `Q250-V3-Opti CI Runner`
   - **Expiration**: 90 days (or custom)
   - **Scopes**: `repo` (full control of private repositories)
     - This includes: `repo:status`, `repo_deployment`, `public_repo`, `repo:invite`, `security_events`
3. Click **Generate token**
4. **Copy the token immediately** (starts with `ghp_`)

---

## Step 3: Configure Local Environment

Copy the template and fill in your values:

```bash
cp /Users/amaster/Q250-V3-Opti/.env.aws-runner.template /Users/amaster/Q250-V3-Opti/.env.aws-runner
```

Edit `.env.aws-runner` with your values:
```bash
export GITHUB_PAT="ghp_YOUR_ACTUAL_TOKEN_HERE"
export GITHUB_REPO_OWNER="your-github-username-or-org"
export GITHUB_REPO_NAME="Q250-V3-Opti"
```

**Important**: The `.env.aws-runner` file is in `.gitignore` and will NOT be committed.

---

## Step 4: Verify Configuration

Source the environment and test:

```bash
source /Users/amaster/Q250-V3-Opti/.env.aws-runner

# Test GitHub PAT
curl -H "Authorization: token $GITHUB_PAT" \
  https://api.github.com/repos/$GITHUB_REPO_OWNER/$GITHUB_REPO_NAME

# Test AWS credentials
aws sts get-caller-identity --region us-east-1
```

---

## Step 5: Provision g5.xlarge Instance

```bash
cd /Users/amaster/Q250-V3-Opti
source .env.aws-runner
./scripts/aws/provision_g5_instance.sh
```

This will:
1. Validate AWS credentials
2. Create/find key pair (`q250-g5-key`)
3. Create/find security group (`q250-g5-sg`)
4. Request g5.xlarge spot instance (A10G, sm_86)
5. Wait for instance to be running
6. Wait for SSH to be ready
7. Output connection details

---

## Step 6: Set Up CI Runner on the Instance

SSH into the provisioned instance:
```bash
ssh -i ~/.ssh/q250_g5_key.pem ubuntu@<PUBLIC_IP>
```

On the instance, run:
```bash
# Source the environment (copy .env.aws-runner to instance first, or export manually)
export GITHUB_PAT="ghp_YOUR_TOKEN"
export GITHUB_REPO_OWNER="your-username"
export GITHUB_REPO_NAME="Q250-V3-Opti"

# Run the setup script
./scripts/aws/setup_ci_runner.sh
```

This will:
1. Download GitHub Actions runner
2. Register runner with labels: `self-hosted,cuda,g5`
3. Create systemd service for persistence
4. Start the runner

---

## Step 7: Verify Runner on GitHub

Go to: `https://github.com/<OWNER>/Q250-V3-Opti/settings/actions/runners`

You should see `q250-g5-runner` with labels: `self-hosted`, `cuda`, `g5`

---

## Triggering CI Jobs

The CI workflows in `.github/workflows/ci.yml` and `.github/workflows/aws-quality-gates.yml` use:
```yaml
runs-on: [self-hosted, cuda, g5]
```

These will now run on your g5.xlarge self-hosted runner.

To manually trigger the AWS quality gates:
1. Go to Actions tab in GitHub
2. Select "Q250-V3-Opti AWS g5.xlarge Quality Gates"
3. Click "Run workflow"
4. Check "Run AWS g5.xlarge quality gates"
5. Click "Run workflow"

---

## Cleanup

To terminate the instance and clean up resources:
```bash
aws ec2 terminate-instances --instance-ids <INSTANCE_ID> --region us-east-1
aws ec2 delete-key-pair --key-name q250-g5-key --region us-east-1
aws ec2 delete-security-group --group-name q250-g5-sg --region us-east-1
```

---

## Security Notes

- **Never commit** `.env.aws-runner`, `.aws/credentials`, or `.pem` files
- Rotate GitHub PAT every 90 days
- Use AWS IAM roles with least privilege for production
- Spot instances can be interrupted; the runner service will auto-restart on new instances
- For production, restrict security group ingress to your IP only

---

## Troubleshooting

### AWS Credentials Not Working
```bash
# Check credential file
cat ~/.aws/credentials
# Verify with AWS CLI
aws sts get-caller-identity
```

### GitHub PAT Invalid
```bash
# Test PAT
curl -H "Authorization: token $GITHUB_PAT" https://api.github.com/user
# Should return your user info
```

### Runner Not Appearing on GitHub
```bash
# Check runner logs on instance
journalctl -u q250-ci-runner.service -f
# Verify runner registration
cd /home/ubuntu/actions-runner && ./config.sh --help
```

### CUDA/TensorRT Not Available
The `user_data_g5.sh` script installs CUDA and TensorRT on first boot. Wait 5-10 minutes after instance starts, then verify:
```bash
nvidia-smi
nvcc --version
python3 -c "import tensorrt; print(tensorrt.__version__)"
```