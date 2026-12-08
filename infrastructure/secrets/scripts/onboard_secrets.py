#!/usr/bin/env python3
"""
Secure Credential Onboarding Script for Q250-V3-Opti

This script accepts credentials from the user, validates format,
and writes them to AWS Secrets Manager — never logging or persisting plaintext.

Usage:
    python3 onboard_secrets.py --aws-access-key-id AKIA... --aws-secret-access-key ... --region us-east-1
    python3 onboard_secrets.py --github-pat ghp_...
    python3 onboard_secrets.py --interactive
"""

import argparse
import getpass
import json
import re
import sys
import boto3
from botocore.exceptions import ClientError, NoCredentialsError
from typing import Dict, Optional, Tuple


class CredentialValidator:
    """Validates credential formats without storing them."""

    # AWS Access Key ID pattern: AKIA, AROA, ARQA, ASIA, etc. followed by 16 chars
    AWS_ACCESS_KEY_PATTERN = re.compile(r'^(AKIA|AROA|ARQA|ASIA)[A-Z0-9]{16}$')

    # AWS Secret Access Key: 40 chars, base64-like
    AWS_SECRET_KEY_PATTERN = re.compile(r'^[A-Za-z0-9/+=]{40}$')

    # AWS Region pattern
    AWS_REGION_PATTERN = re.compile(r'^[a-z]{2}-[a-z]+-\d+$')

    # GitHub PAT patterns
    GITHUB_PAT_CLASSIC_PATTERN = re.compile(r'^ghp_[A-Za-z0-9]{36}$')
    GITHUB_PAT_FINE_GRAINED_PATTERN = re.compile(r'^github_pat_[A-Za-z0-9_]{82}$')

    @classmethod
    def validate_aws_access_key(cls, key: str) -> Tuple[bool, str]:
        if not key:
            return False, "AWS Access Key ID cannot be empty"
        if not cls.AWS_ACCESS_KEY_PATTERN.match(key):
            return False, "Invalid AWS Access Key ID format (expected AKIA/AROA/ARQA/ASIA + 16 chars)"
        return True, ""

    @classmethod
    def validate_aws_secret_key(cls, key: str) -> Tuple[bool, str]:
        if not key:
            return False, "AWS Secret Access Key cannot be empty"
        if not cls.AWS_SECRET_KEY_PATTERN.match(key):
            return False, "Invalid AWS Secret Access Key format (expected 40 chars)"
        return True, ""

    @classmethod
    def validate_aws_region(cls, region: str) -> Tuple[bool, str]:
        if not region:
            return False, "AWS Region cannot be empty"
        if not cls.AWS_REGION_PATTERN.match(region):
            return False, f"Invalid AWS Region format: {region} (expected format like us-east-1)"
        return True, ""

    @classmethod
    def validate_github_pat(cls, pat: str) -> Tuple[bool, str]:
        if not pat:
            return False, "GitHub PAT cannot be empty"
        if not (cls.GITHUB_PAT_CLASSIC_PATTERN.match(pat) or cls.GITHUB_PAT_FINE_GRAINED_PATTERN.match(pat)):
            return False, "Invalid GitHub PAT format (expected ghp_... or github_pat_...)"
        return True, ""


class SecretsManagerClient:
    """Handles Secrets Manager operations with secure practices."""

    def __init__(self, region: str = 'us-east-1', profile: Optional[str] = None):
        session = boto3.Session(profile_name=profile, region_name=region) if profile else boto3.Session(region_name=region)
        self.client = session.client('secretsmanager')
        self.region = region

    def put_secret(self, name: str, secret_value: Dict, description: str, tags: Optional[Dict] = None) -> str:
        """Create or update a secret. Returns the secret ARN."""
        secret_string = json.dumps(secret_value)

        try:
            # Try to update existing secret
            response = self.client.put_secret_value(
                SecretId=name,
                SecretString=secret_string,
                VersionStages=['AWSCURRENT']
            )
            print(f"✓ Updated secret: {name}")
            return response['ARN']
        except ClientError as e:
            if e.response['Error']['Code'] == 'ResourceNotFoundException':
                # Create new secret
                create_tags = [
                    {'Key': 'Project', 'Value': 'Q250-V3-Opti'},
                    {'Key': 'ManagedBy', 'Value': 'onboard_secrets.py'}
                ]
                if tags:
                    create_tags.extend([{'Key': k, 'Value': v} for k, v in tags.items()])

                response = self.client.create_secret(
                    Name=name,
                    Description=description,
                    SecretString=secret_string,
                    Tags=create_tags
                )
                print(f"✓ Created secret: {name}")
                return response['ARN']
            else:
                raise

    def get_secret(self, name: str) -> Optional[Dict]:
        """Retrieve a secret value (for verification only)."""
        try:
            response = self.client.get_secret_value(SecretId=name)
            return json.loads(response['SecretString'])
        except ClientError as e:
            if e.response['Error']['Code'] == 'ResourceNotFoundException':
                return None
            raise

    def describe_secret(self, name: str) -> Optional[Dict]:
        """Get secret metadata without the value."""
        try:
            return self.client.describe_secret(SecretId=name)
        except ClientError as e:
            if e.response['Error']['Code'] == 'ResourceNotFoundException':
                return None
            raise


def secure_input(prompt: str, validator, hidden: bool = True) -> str:
    """Get input from user with validation, optionally hidden."""
    while True:
        if hidden:
            value = getpass.getpass(prompt)
        else:
            value = input(prompt).strip()

        valid, error = validator(value)
        if valid:
            return value
        print(f"✗ Validation failed: {error}")
        print("  Please try again.")


def onboard_aws_credentials(client: SecretsManagerClient, secret_name: str,
                           access_key_id: Optional[str] = None,
                           secret_access_key: Optional[str] = None,
                           region: Optional[str] = None,
                           interactive: bool = False) -> bool:
    """Onboard AWS credentials to Secrets Manager."""

    if interactive:
        print("\n=== AWS Credentials Onboarding ===")
        print("Enter your AWS credentials (input is hidden):\n")

        access_key_id = secure_input(
            "AWS Access Key ID: ",
            CredentialValidator.validate_aws_access_key
        )
        secret_access_key = secure_input(
            "AWS Secret Access Key: ",
            CredentialValidator.validate_aws_secret_key
        )
        region = secure_input(
            "AWS Region (e.g., us-east-1): ",
            CredentialValidator.validate_aws_region,
            hidden=False
        )
    else:
        # Validate provided arguments
        for name, value, validator in [
            ("AWS Access Key ID", access_key_id, CredentialValidator.validate_aws_access_key),
            ("AWS Secret Access Key", secret_access_key, CredentialValidator.validate_aws_secret_key),
            ("AWS Region", region, CredentialValidator.validate_aws_region)
        ]:
            if value is None:
                print(f"✗ {name} is required")
                return False
            valid, error = validator(value)
            if not valid:
                print(f"✗ {name}: {error}")
                return False

    # Build secret value
    secret_value = {
        'access_key_id': access_key_id,
        'secret_access_key': secret_access_key,
        'region': region
    }

    # Clear variables immediately after use
    try:
        client.put_secret(
            name=secret_name,
            secret_value=secret_value,
            description='AWS credentials for g5.xlarge provisioning',
            tags={'Type': 'aws-credentials', 'RotationEnabled': 'true'}
        )
        print(f"\n✓ AWS credentials stored successfully in {secret_name}")
        return True
    finally:
        # Explicitly clear sensitive data
        del secret_value
        if 'access_key_id' in locals():
            del access_key_id
        if 'secret_access_key' in locals():
            del secret_access_key


def onboard_github_pat(client: SecretsManagerClient, secret_name: str,
                       pat: Optional[str] = None,
                       interactive: bool = False) -> bool:
    """Onboard GitHub PAT to Secrets Manager."""

    if interactive:
        print("\n=== GitHub PAT Onboarding ===")
        print("Enter your GitHub Personal Access Token (input is hidden):\n")
        print("  Required scopes: repo, workflow")
        print("  Generate at: https://github.com/settings/tokens\n")

        pat = secure_input(
            "GitHub PAT: ",
            CredentialValidator.validate_github_pat
        )
    else:
        if pat is None:
            print("✗ GitHub PAT is required")
            return False
        valid, error = CredentialValidator.validate_github_pat(pat)
        if not valid:
            print(f"✗ GitHub PAT: {error}")
            return False

    secret_value = {
        'pat': pat,
        'scope': 'repo,workflow'
    }

    try:
        client.put_secret(
            name=secret_name,
            secret_value=secret_value,
            description='GitHub Personal Access Token with repo and workflow scopes',
            tags={'Type': 'github-pat', 'RotationEnabled': 'true'}
        )
        print(f"\n✓ GitHub PAT stored successfully in {secret_name}")
        return True
    finally:
        del secret_value
        if 'pat' in locals():
            del pat


def verify_secrets(client: SecretsManagerClient, secret_names: list) -> bool:
    """Verify secrets exist and have correct structure (without printing values)."""
    print("\n=== Verification ===")
    all_ok = True

    for name in secret_names:
        metadata = client.describe_secret(name)
        if metadata:
            print(f"✓ {name}: exists (ARN: {metadata['ARN']})")
            print(f"  Created: {metadata['CreatedDate']}")
            print(f"  Version: {metadata.get('VersionIdsToStages', {})}")
        else:
            print(f"✗ {name}: NOT FOUND")
            all_ok = False

    return all_ok


def main():
    parser = argparse.ArgumentParser(
        description='Secure credential onboarding for Q250-V3-Opti',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Interactive mode (prompts for all credentials)
  python3 onboard_secrets.py --interactive

  # Non-interactive AWS credentials
  python3 onboard_secrets.py --aws-access-key-id AKIA... --aws-secret-access-key ... --region us-east-1

  # Non-interactive GitHub PAT
  python3 onboard_secrets.py --github-pat ghp_...

  # Specify custom secret names/prefix
  python3 onboard_secrets.py --interactive --prefix hermes/g5xlarge

  # Verify existing secrets
  python3 onboard_secrets.py --verify
        """
    )

    # Mode selection
    parser.add_argument('--interactive', '-i', action='store_true',
                        help='Run in interactive mode (prompts for credentials)')
    parser.add_argument('--verify', '-v', action='store_true',
                        help='Verify existing secrets without modifying')

    # AWS credentials
    parser.add_argument('--aws-access-key-id', help='AWS Access Key ID')
    parser.add_argument('--aws-secret-access-key', help='AWS Secret Access Key')
    parser.add_argument('--region', default='us-east-1', help='AWS Region (default: us-east-1)')

    # GitHub PAT
    parser.add_argument('--github-pat', help='GitHub Personal Access Token')

    # Configuration
    parser.add_argument('--prefix', default='hermes/g5xlarge',
                        help='Secret name prefix (default: hermes/g5xlarge)')
    parser.add_argument('--aws-profile', help='AWS CLI profile to use')
    parser.add_argument('--aws-region', default='us-east-1',
                        help='AWS Region for Secrets Manager (default: us-east-1)')

    args = parser.parse_args()

    # Validate mode
    if not any([args.interactive, args.aws_access_key_id, args.github_pat, args.verify]):
        parser.error("One of --interactive, --aws-access-key-id, --github-pat, or --verify is required")

    # Initialize client
    try:
        client = SecretsManagerClient(region=args.aws_region, profile=args.aws_profile)
    except NoCredentialsError:
        print("✗ AWS credentials not configured. Run 'aws configure' or set AWS_PROFILE.")
        sys.exit(1)
    except Exception as e:
        print(f"✗ Failed to initialize AWS client: {e}")
        sys.exit(1)

    # Secret names
    aws_secret_name = f"{args.prefix}/aws-credentials"
    github_secret_name = f"{args.prefix}/github-pat"

    # Verify mode
    if args.verify:
        success = verify_secrets(client, [aws_secret_name, github_secret_name])
        sys.exit(0 if success else 1)

    # Onboard credentials
    success = True

    if args.interactive or args.aws_access_key_id is not None:
        if not onboard_aws_credentials(
            client, aws_secret_name,
            access_key_id=args.aws_access_key_id,
            secret_access_key=args.aws_secret_access_key,
            region=args.region,
            interactive=args.interactive
        ):
            success = False

    if args.interactive or args.github_pat is not None:
        if not onboard_github_pat(
            client, github_secret_name,
            pat=args.github_pat,
            interactive=args.interactive
        ):
            success = False

    # Verify
    if success:
        verify_secrets(client, [aws_secret_name, github_secret_name])
        print("\n✓ All credentials onboarded successfully!")
    else:
        print("\n✗ Some credentials failed to onboard")
        sys.exit(1)


if __name__ == '__main__':
    main()