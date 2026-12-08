#!/usr/bin/env python3
"""
Q250-V3-Opti Secret Rotation Lambda Function

Automated 90-day secret rotation for AWS credentials and GitHub PAT.
Triggered by EventBridge schedule.
"""

from datetime import datetime, timezone
import json
import logging
import os
from typing import Dict, List, Optional

import boto3
from botocore.exceptions import ClientError

# Configure logging
logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Environment variables
SECRETS_PREFIX = os.environ.get("SECRETS_PREFIX", "hermes/g5xlarge")
PRIMARY_REGION = os.environ.get("PRIMARY_REGION", "us-east-1")
DR_REGION = os.environ.get("DR_REGION", "us-west-2")
NOTIFICATION_TOPIC_ARN = os.environ.get("NOTIFICATION_TOPIC_ARN", "")
PROJECT_NAME = os.environ.get("PROJECT_NAME", "q250-v3-opti")
ENABLE_REPLICATION = os.environ.get("ENABLE_CROSS_ACCOUNT_REPLICATION", "true").lower() == "true"

# AWS clients
secrets_client = boto3.client("secretsmanager", region_name=PRIMARY_REGION)
iam_client = boto3.client("iam")
sns_client = boto3.client("sns", region_name=PRIMARY_REGION) if NOTIFICATION_TOPIC_ARN else None


def send_notification(subject: str, message: str, severity: str = "INFO") -> bool:
    """Send notification via SNS."""
    if not sns_client or not NOTIFICATION_TOPIC_ARN:
        logger.warning(f"SNS not configured, skipping notification: {subject}")
        return False

    try:
        sns_client.publish(
            TopicArn=NOTIFICATION_TOPIC_ARN, Subject=f"[{severity}] {subject}", Message=message
        )
        logger.info(f"Notification sent: {subject}")
        return True
    except Exception as e:
        logger.error(f"Failed to send notification: {e}")
        return False


def get_secrets_to_rotate() -> List[Dict]:
    """Discover all secrets with RotationEnabled tag under the prefix."""
    secrets_to_rotate = []
    paginator = secrets_client.get_paginator("list_secrets")

    for page in paginator.paginate(
        Filters=[
            {"Key": "tag:RotationEnabled", "Values": ["true"]},
            {"Key": "name", "Values": [SECRETS_PREFIX]},
        ]
    ):
        for secret in page["SecretList"]:
            if secret["Name"].startswith(SECRETS_PREFIX):
                secrets_to_rotate.append({"arn": secret["ARN"], "name": secret["Name"]})

    return secrets_to_rotate


def rotate_aws_credentials(secret_arn: str, secret_name: str) -> Dict:
    """Rotate AWS access keys for the provisioning IAM user."""
    logger.info(f"Rotating AWS credentials for {secret_name}")

    try:
        # Get secret metadata to find associated IAM user
        metadata = secrets_client.describe_secret(SecretId=secret_arn)
        tags = {tag["Key"]: tag["Value"] for tag in metadata.get("Tags", [])}
        user_name = tags.get("IAMUser", f"{PROJECT_NAME}-provisioning")

        # Create new access key
        new_key = iam_client.create_access_key(UserName=user_name)["AccessKey"]

        # Build new secret value
        new_secret = json.dumps(
            {
                "access_key_id": new_key["AccessKeyId"],
                "secret_access_key": new_key["SecretAccessKey"],
                "region": "us-east-1",
                "rotated_at": datetime.now(timezone.utc).isoformat() + "Z",
            }
        )

        # Put new version staged as AWSPENDING
        put_response = secrets_client.put_secret_value(
            SecretId=secret_arn, SecretString=new_secret, VersionStages=["AWSPENDING"]
        )
        pending_version = put_response["VersionId"]

        # Validate new key works
        test_session = boto3.Session(
            aws_access_key_id=new_key["AccessKeyId"],
            aws_secret_access_key=new_key["SecretAccessKey"],
            region_name="us-east-1",
        )
        test_session.client("sts").get_caller_identity()

        # Promote to AWSCURRENT
        secrets_client.update_secret_version_stage(
            SecretId=secret_arn, VersionStage="AWSCURRENT", MoveToVersionId=pending_version
        )

        # Delete old access keys (keep 1 previous for rollback)
        old_keys = iam_client.list_access_keys(UserName=user_name)["AccessKeyMetadata"]
        for key in sorted(old_keys, key=lambda k: k["CreateDate"])[:-1]:
            if key["AccessKeyId"] != new_key["AccessKeyId"]:
                iam_client.delete_access_key(UserName=user_name, AccessKeyId=key["AccessKeyId"])

        # Replicate to DR region if enabled
        if ENABLE_REPLICATION:
            try:
                secrets_client.replicate_secret_to_regions(
                    SecretId=secret_arn, ReplicationRegions=[{"Region": DR_REGION}]
                )
                logger.info(f"Replicated {secret_name} to {DR_REGION}")
            except ClientError as e:
                if e.response["Error"]["Code"] != "InvalidRequestException":
                    raise
                logger.info(f"Replication already exists for {secret_name}")

        logger.info(f"Successfully rotated AWS credentials for {secret_name}")
        return {
            "secret": secret_name,
            "success": True,
            "rotated_at": datetime.now(timezone.utc).isoformat() + "Z",
            "version": pending_version,
        }

    except Exception as e:
        logger.error(f"Failed to rotate AWS credentials for {secret_name}: {e}", exc_info=True)
        raise


def rotate_github_pat(secret_arn: str, secret_name: str) -> Dict:
    """GitHub PAT rotation requires manual intervention - send notification."""
    logger.info(f"GitHub PAT rotation for {secret_name} - manual intervention required")

    send_notification(
        "GitHub PAT Rotation Required",
        f"Secret {secret_name} requires manual GitHub PAT rotation.\n\n"
        f"Please:\n"
        f"1. Generate a new PAT at https://github.com/settings/tokens\n"
        f"2. Ensure scopes: repo, workflow\n"
        f"3. Update the secret in AWS Secrets Manager:\n"
        f"   aws secretsmanager put-secret-value --secret-id {secret_arn} "
        f'--secret-string \'{{"pat": "NEW_PAT", "scope": "repo,workflow"}}\'\n\n'
        f"Triggered at: {datetime.now(timezone.utc).isoformat()}Z",
        "WARNING",
    )

    return {
        "secret": secret_name,
        "success": False,
        "rotated_at": datetime.now(timezone.utc).isoformat() + "Z",
        "reason": "Manual rotation required for GitHub PAT",
    }


def handler(event: Dict, context) -> Dict:
    """Main Lambda handler triggered by EventBridge."""
    logger.info(f"Rotation Lambda triggered: {json.dumps(event, default=str)}")

    # Determine which secrets to rotate
    secret_arn = event.get("SecretId")
    if secret_arn:
        # Single secret rotation (manual trigger)
        metadata = secrets_client.describe_secret(SecretId=secret_arn)
        secrets_to_rotate = [{"arn": secret_arn, "name": metadata["Name"]}]
    else:
        # Scheduled rotation - discover all
        secrets_to_rotate = get_secrets_to_rotate()

    if not secrets_to_rotate:
        logger.info("No secrets found for rotation")
        return {
            "statusCode": 200,
            "body": json.dumps({"message": "No secrets to rotate", "results": []}),
        }

    results = []
    for secret in secrets_to_rotate:
        secret_arn = secret["arn"]
        secret_name = secret["name"]

        try:
            if "aws-credentials" in secret_name:
                result = rotate_aws_credentials(secret_arn, secret_name)
            elif "github-pat" in secret_name:
                result = rotate_github_pat(secret_arn, secret_name)
            else:
                logger.warning(f"Unknown secret type for {secret_name}, skipping")
                result = {
                    "secret": secret_name,
                    "success": False,
                    "error": "Unknown secret type",
                    "rotated_at": datetime.now(timezone.utc).isoformat() + "Z",
                }

            results.append(result)

            if result["success"]:
                send_notification(
                    f"Secret Rotated: {secret_name}",
                    f'Successfully rotated secret {secret_name} at {result["rotated_at"]}',
                    "SUCCESS",
                )
            else:
                send_notification(
                    f"Secret Rotation Needs Attention: {secret_name}",
                    f"Secret {secret_name} requires manual rotation intervention.\n"
                    f'Reason: {result.get("reason", "Unknown")}',
                    "WARNING",
                )

        except Exception as e:
            logger.error(f"Failed to rotate {secret_name}: {e}", exc_info=True)
            error_result = {
                "secret": secret_name,
                "success": False,
                "error": str(e),
                "rotated_at": datetime.now(timezone.utc).isoformat() + "Z",
            }
            results.append(error_result)

            send_notification(
                f"Secret Rotation FAILED: {secret_name}",
                f"Failed to rotate secret {secret_name}: {str(e)}",
                "CRITICAL",
            )

    # Summary
    success_count = sum(1 for r in results if r["success"])
    total_count = len(results)

    logger.info(f"Rotation complete: {success_count}/{total_count} successful")

    return {
        "statusCode": 200 if success_count == total_count else 207,
        "body": json.dumps(
            {
                "summary": f"{success_count}/{total_count} secrets rotated successfully",
                "results": results,
            }
        ),
    }


if __name__ == "__main__":
    # For local testing
    import sys

    test_event = {}
    if len(sys.argv) > 1:
        test_event = {"SecretId": sys.argv[1]}
    result = handler(test_event, None)
    print(json.dumps(result, indent=2))
