# Q250-V3-Opti Credential Rotation Runbook

**Document Version**: 1.0
**Last Updated**: 2026-12-07
**Classification**: Internal - Security Sensitive
**Owners**: DevOps Lead, Security Lead

---

## Overview

This runbook covers emergency and routine credential rotation procedures for the Q250-V3-Opti project's secret management infrastructure.

**Secrets Managed**:
- `hermes/g5xlarge/aws-credentials` - AWS Access Key ID, Secret Access Key, Region
- `hermes/g5xlarge/github-pat` - GitHub Personal Access Token (repo, workflow scopes)

**Rotation Schedule**: Automated every 90 days via EventBridge → Lambda
**Notification**: SNS topic `q250-v3-opti-prod-rotation-notifications`

---

## 1. Routine Rotation (Automated)

### 1.1 Normal Operation
- EventBridge triggers Lambda `q250-v3-opti-prod-secrets-rotation` every 90 days
- Lambda rotates AWS credentials automatically (creates new IAM access key, updates secret)
- GitHub PAT rotation requires manual intervention (notification sent)
- Success/failure notifications sent via SNS

### 1.2 Verification
```bash
# Check last rotation time
aws secretsmanager describe-secret --secret-id hermes/g5xlarge/aws-credentials --region us-east-1

# Check Lambda execution logs
aws logs tail /aws/lambda/q250-v3-opti-prod-secrets-rotation --since 24h --region us-east-1

# Manual rotation test
./trigger_rotation.sh hermes/g5xlarge/aws-credentials prod us-east-1
```

---

## 2. Emergency Rotation (Break-Glass)

### 2.1 Suspected Key Compromise

**Authorization Required**: Security Lead + DevOps Lead (dual approval via Slack `/q250-rotate` command or documented approval)

**Procedure**:
```bash
# 1. IMMEDIATELY revoke compromised access key
aws iam delete-access-key \
    --user-name q250-v3-opti-prod-provisioning \
    --access-key-id <COMPROMISED_KEY_ID> \
    --region us-east-1

# 2. Trigger emergency rotation
aws lambda invoke \
    --function-name q250-v3-opti-prod-secrets-rotation \
    --payload '{"SecretId": "hermes/g5xlarge/aws-credentials"}' \
    --region us-east-1 \
    /tmp/emergency-rotation.json

# 3. Verify new version is active
aws secretsmanager describe-secret --secret-id hermes/g5xlarge/aws-credentials --region us-east-1

# 4. Update GitHub Actions secrets (if GitHub PAT also compromised)
#    Go to GitHub repo Settings → Secrets → Actions → Update Q250_AWS_* secrets
```

**Post-Incident**:
- Document incident in tracker with timeline
- Review CloudTrail for unauthorized access (`GetSecretValue`, `AssumeRole` events)
- Rotate any downstream credentials that used the compromised key
- Update incident response playbook if gaps found

### 2.2 Secrets Manager Region Outage

**Authorization**: DevOps Lead

**Procedure**:
```bash
# 1. Failover to replica secret in us-west-2
#    (Replica is automatically created during rotation if enabled)

# 2. Update application configuration via SSM Parameter Store override
aws ssm put-parameter \
    --name /q250/prod/secrets-failover/region \
    --value "us-west-2" \
    --type String \
    --overwrite \
    --region us-east-1

# 3. Restart affected applications to pick up new region
# 4. Document in incident tracker
# 5. Monitor AWS Health Dashboard for region recovery
```

### 2.3 GitHub Actions OIDC Trust Failure

**Authorization**: DevOps Lead

**Procedure**:
```bash
# 1. Fallback to static AWS credentials in GitHub Actions Secrets
#    (Pre-provisioned: Q250_AWS_ACCESS_KEY_ID, Q250_AWS_SECRET_ACCESS_KEY, Q250_AWS_DEFAULT_REGION)

# 2. Rotate static credentials within 4 hours
./trigger_rotation.sh hermes/g5xlarge/aws-credentials prod us-east-1

# 3. Update GitHub Actions secrets with new values
# 4. Restore OIDC trust configuration
# 5. Document in incident tracker
```

---

## 3. Manual Rotation Procedures

### 3.1 AWS Credentials (Manual Trigger)
```bash
# Option 1: Trigger Lambda for specific secret
./trigger_rotation.sh hermes/g5xlarge/aws-credentials prod us-east-1

# Option 2: Manual key rotation (if Lambda fails)
# 2a. Create new access key
NEW_KEY=$(aws iam create-access-key --user-name q250-v3-opti-prod-provisioning --region us-east-1)

# 2b. Extract values
ACCESS_KEY_ID=$(echo "$NEW_KEY" | jq -r '.AccessKey.AccessKeyId')
SECRET_ACCESS_KEY=$(echo "$NEW_KEY" | jq -r '.AccessKey.SecretAccessKey')

# 2c. Update secret
aws secretsmanager put-secret-value \
    --secret-id hermes/g5xlarge/aws-credentials \
    --secret-string "{\"access_key_id\":\"$ACCESS_KEY_ID\",\"secret_access_key\":\"$SECRET_ACCESS_KEY\",\"region\":\"us-east-1\",\"rotated_at\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\"}" \
    --version-stages AWSCURRENT \
    --region us-east-1

# 2d. Validate new key
aws sts get-caller-identity --access-key "$ACCESS_KEY_ID" --secret-key "$SECRET_ACCESS_KEY" --region us-east-1

# 2e. Delete old key (keep 1 previous)
aws iam list-access-keys --user-name q250-v3-opti-prod-provisioning --region us-east-1
aws iam delete-access-key --user-name q250-v3-opti-prod-provisioning --access-key-id <OLD_KEY_ID> --region us-east-1
```

### 3.2 GitHub PAT (Manual)
```bash
# 1. Generate new PAT at https://github.com/settings/tokens
#    Scopes: repo, workflow

# 2. Update secret
aws secretsmanager put-secret-value \
    --secret-id hermes/g5xlarge/github-pat \
    --secret-string '{"pat":"NEW_PAT_HERE","scope":"repo,workflow"}' \
    --version-stages AWSCURRENT \
    --region us-east-1

# 3. Update GitHub Actions secrets
#    Go to: Repo Settings → Secrets → Actions
#    Update: Q250_GITHUB_PAT (or equivalent)

# 4. Verify CI/CD pipeline works
#    Trigger a test workflow run
```

---

## 4. Monitoring & Alerting

### 4.1 CloudWatch Alarms
| Alarm | Threshold | Action |
|-------|-----------|--------|
| `q250-v3-opti-prod-rotation-failure` | Lambda Errors >= 1 | SNS → PagerDuty |
| `q250-v3-opti-prod-secrets-access-denied` | AccessDenied >= 5/min | SNS → Security |

### 4.2 Key Metrics to Watch
- `AWS/SecretsManager.GetSecretValue` latency
- `AWS/SecretsManager.AccessDenied` count
- `AWS/Lambda.Errors` for rotation function
- `AWS/Lambda.Duration` for rotation function

### 4.3 CloudTrail Queries (Athena)
```sql
-- Access denied events
SELECT eventTime, userIdentity.arn, eventName, errorCode, requestParameters
FROM q250_audit_logs
WHERE errorCode = 'AccessDenied'
  AND eventName IN ('GetSecretValue', 'PutSecretValue', 'AssumeRole')
  AND eventTime > now() - interval '24' hour
ORDER BY eventTime DESC;

-- Non-rotation PutSecretValue
SELECT eventTime, userIdentity.arn, requestParameters.secretId
FROM q250_audit_logs
WHERE eventName = 'PutSecretValue'
  AND userIdentity.arn NOT LIKE '%rotation-lambda%'
  AND eventTime > now() - interval '7' day;
```

---

## 5. Disaster Recovery

### 5.1 Recovery Point Objective (RPO)
- **0** - Secrets are versioned; rotation creates new versions, never overwrites

### 5.2 Recovery Time Objective (RTO)
- **<15 minutes** - Manual rotation Lambda invocation + application restart

### 5.3 Backup Procedure (Weekly)
```bash
# Export secret metadata (NEVER secret values) to encrypted S3
aws secretsmanager list-secrets \
    --filters Key=tag:Project,Values=Q250-V3-Opti \
    --region us-east-1 \
    --query 'SecretList[*].[Name,ARN,Description,CreatedDate,LastChangedDate,VersionIdsToStages,Tags]' \
    --output json > /tmp/secrets-metadata-$(date +%Y%m%d).json

aws s3 cp /tmp/secrets-metadata-$(date +%Y%m%d).json \
    s3://q250-v3-opti-prod-audit-logs/backups/secrets-metadata/ \
    --sse AES256 \
    --region us-east-1
```

---

## 6. Contact Information

| Role | Contact | Escalation |
|------|---------|------------|
| DevOps Lead | [Slack: @devops-lead] | Primary |
| Security Lead | [Slack: @security-lead] | Secondary |
| Team Lead | [Slack: @team-lead] | Tertiary |
| AWS Support | Enterprise Support Case | If AWS-side issue |

---

## 7. Revision History

| Version | Date | Author | Changes |
|---------|------|--------|---------|
| 1.0 | 2026-12-07 | DevOps | Initial version |

---

**END OF RUNBOOK**