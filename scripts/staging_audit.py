"""Collect scoped staging configuration and evaluate it with pinned Prowler checks."""

from __future__ import annotations

import argparse
import json
import re
# The AWS CLI is invoked with fixed operations and no shell.
import subprocess  # nosec B404
import sys
from importlib import import_module
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

REGION = "eu-central-1"
STACK = "CleverTrade-Staging"
FUNCTIONS = {f"clever-trade-staging-{name}": f"Staging {name} function" for name in ("brief", "alert")}
BUCKET_CHECKS = (
    "s3_bucket_level_public_access_block",
    "s3_bucket_default_encryption",
)
FUNCTION_CHECKS = ("awslambda_function_not_publicly_accessible", "awslambda_function_url_public")
BLOCK_FIELDS = {
    "BlockPublicAcls": "block_public_acls",
    "IgnorePublicAcls": "ignore_public_acls",
    "BlockPublicPolicy": "block_public_policy",
    "RestrictPublicBuckets": "restrict_public_buckets",
}
AWS_FAILURE_REASONS = {
    "AccessDenied": "access denied",
    "AccessDeniedException": "access denied",
    "Forbidden": "access denied",
    "UnauthorizedOperation": "access denied",
    "ExpiredToken": "credentials unavailable or expired",
    "ExpiredTokenException": "credentials unavailable or expired",
    "InvalidClientTokenId": "credentials unavailable or expired",
    "UnrecognizedClientException": "credentials unavailable or expired",
    "Throttling": "request throttled",
    "ThrottlingException": "request throttled",
    "TooManyRequestsException": "request throttled",
}


class IncompleteAudit(RuntimeError):
    """The expected resources or check results could not be verified."""


def aws(service, operation, *args, absent_code=None):
    command = ["aws", "--region", REGION, "--output", "json", "--no-cli-pager", service, operation, *args]
    operation_name = f"AWS {service} {operation}"
    # Call a fixed executable and operation with structured, scoped arguments.
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)  # nosec B603
    except subprocess.TimeoutExpired:
        raise IncompleteAudit(f"{operation_name} timed out") from None
    except OSError:
        raise IncompleteAudit(f"{operation_name} could not start the AWS CLI") from None
    if result.returncode:
        # AWS CLI enhanced errors add a prefix. Keep raw responses out of public logs.
        match = re.search(
            r"^(?:aws: +\[ERROR\]:[ \t]*)?An error occurred \(([A-Za-z0-9]+)\)",
            result.stderr,
            re.MULTILINE,
        )
        code = match[1] if match else None
        if absent_code and code == absent_code:
            return None
        reason = AWS_FAILURE_REASONS.get(code, "request could not be verified")
        raise IncompleteAudit(f"{operation_name}: {reason}")
    try:
        return json.loads(result.stdout) if result.stdout.strip() else {}
    except ValueError:
        raise IncompleteAudit(f"{operation_name} returned invalid JSON") from None


def collect(expected_account, fetch=aws):
    if not re.fullmatch(r"[0-9]{12}", expected_account):
        raise IncompleteAudit("The expected AWS account was not configured")
    identity = fetch("sts", "get-caller-identity")
    if identity.get("Account") != expected_account:
        raise IncompleteAudit("Unexpected AWS account")
    stack = fetch("cloudformation", "list-stack-resources", "--stack-name", STACK)
    resources = stack["StackResourceSummaries"]
    buckets = [item["PhysicalResourceId"] for item in resources if item["ResourceType"] == "AWS::S3::Bucket"]
    functions = [item["PhysicalResourceId"] for item in resources if item["ResourceType"] == "AWS::Lambda::Function"]
    if (len(buckets) != 1 or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", buckets[0])
            or sorted(functions) != sorted(FUNCTIONS)):
        raise IncompleteAudit("The expected staging bucket and functions were not found")

    bucket_name = buckets[0]
    bucket_args = ("--bucket", bucket_name, "--expected-bucket-owner", expected_account)
    block = fetch("s3api", "get-public-access-block", *bucket_args,
                  absent_code="NoSuchPublicAccessBlockConfiguration")
    block_config = block["PublicAccessBlockConfiguration"] if block is not None else dict.fromkeys(BLOCK_FIELDS, False)
    encryption = fetch("s3api", "get-bucket-encryption", *bucket_args,
                       absent_code="ServerSideEncryptionConfigurationNotFoundError")
    algorithm = None
    if encryption is not None:
        rules = encryption["ServerSideEncryptionConfiguration"]["Rules"]
        algorithm = rules[0]["ApplyServerSideEncryptionByDefault"]["SSEAlgorithm"]
        if algorithm not in {"AES256", "aws:kms", "aws:kms:dsse"}:
            raise IncompleteAudit("S3 default encryption configuration could not be interpreted")
    data = {"account": expected_account, "bucket": {"name": bucket_name, "block": block_config, "encryption": algorithm},
            "functions": {}}
    for name in FUNCTIONS:
        function_args = ("--function-name", name)
        fetch("lambda", "get-function-concurrency", *function_args)
        policy = fetch("lambda", "get-policy", *function_args, absent_code="ResourceNotFoundException")
        url_config = fetch("lambda", "get-function-url-config", *function_args, absent_code="ResourceNotFoundException")
        data["functions"][name] = {
            "policy": json.loads(policy["Policy"]) if policy is not None else {"Statement": []},
            "url_auth": url_config["AuthType"] if url_config is not None else None,
        }
    return data


def pinned_findings(snapshot):
    """Feed explicit staging resources to unmodified Prowler rules without discovery."""
    from prowler.providers.aws.services.awslambda.awslambda_service import Function, URLConfig, URLConfigCORS
    from prowler.providers.aws.services.s3.s3_service import Bucket, PublicAccessBlock

    account = snapshot["account"]
    bucket_data = snapshot["bucket"]
    block = bucket_data["block"]
    if any(type(block.get(field)) is not bool for field in BLOCK_FIELDS):
        raise IncompleteAudit("The staging bucket public-access settings are incomplete")
    if set(snapshot["functions"]) != set(FUNCTIONS):
        raise IncompleteAudit("The staging function snapshot is incomplete")
    bucket = Bucket(
        name=bucket_data["name"], arn=f"arn:aws:s3:::{bucket_data['name']}", region=REGION,
        encryption=bucket_data["encryption"], public_access_block=PublicAccessBlock(
            **{name: block[key] for key, name in BLOCK_FIELDS.items()},
        ),
    )
    functions = {}
    no_url = set()
    for name, config in snapshot["functions"].items():
        policy = config["policy"]
        if not isinstance(policy, dict) or not isinstance(policy.get("Statement"), (dict, list)):
            raise IncompleteAudit("A staging function policy was malformed")
        if isinstance(policy["Statement"], dict):
            policy = {**policy, "Statement": [policy["Statement"]]}
        auth = config["url_auth"]
        if auth not in {None, "AWS_IAM", "NONE"}:
            raise IncompleteAudit("A staging function URL configuration was malformed")
        if auth is None:
            no_url.add(name)
        # Only the auth type is relevant to the selected Prowler URL check.
        url_config = URLConfig(auth_type=auth, url="", cors_config=URLConfigCORS(allow_origins=[])) if auth else None
        functions[name] = Function(
            name=name, arn=f"arn:aws:lambda:{REGION}:{account}:function:{name}", region=REGION,
            security_groups=[], policy=policy, url_config=url_config,
        )

    base = "prowler.providers.aws.services"
    clients = {
        f"{base}.s3.s3_client": ("s3_client", SimpleNamespace(buckets={bucket.name: bucket}, audited_account=account)),
        f"{base}.s3.s3control_client": ("s3control_client", SimpleNamespace(account_public_access_block=None)),
        f"{base}.awslambda.awslambda_client": ("awslambda_client", SimpleNamespace(functions=functions, audited_account=account)),
    }
    modules = {}
    for module_name, (client_name, client_data) in clients.items():
        module = ModuleType(module_name)
        setattr(module, client_name, client_data)
        modules[module_name] = module

    results = {}
    with patch.dict(sys.modules, modules):
        for service, checks in (("s3", BUCKET_CHECKS), ("awslambda", FUNCTION_CHECKS)):
            for name in checks:
                check = getattr(import_module(f"{base}.{service}.{name}.{name}"), name)
                findings = check().execute()
                expected = {bucket.name} if service == "s3" else set(FUNCTIONS)
                if name == "awslambda_function_url_public":
                    expected -= no_url
                by_resource = {finding.resource_id: finding.status for finding in findings}
                if (set(by_resource) != expected or len(by_resource) != len(findings)
                        or any(status not in {"PASS", "FAIL"} for status in by_resource.values())):
                    raise IncompleteAudit(f"Missing, duplicate or invalid results for {name}")
                if name == "awslambda_function_url_public":
                    by_resource.update(dict.fromkeys(sorted(no_url), "NOT CONFIGURED"))
                results[name] = by_resource
    return results, bucket.name


def public_summary(snapshot):
    findings, bucket_name = pinned_findings(snapshot)
    findings["staging_s3_block_all_public_access"] = {
        bucket_name: "PASS" if all(snapshot["bucket"]["block"][key] for key in BLOCK_FIELDS) else "FAIL",
    }
    labels = {bucket_name: "Staging data bucket", **FUNCTIONS}
    rows = ["## Staging configuration audit", "", "| Resource | Check | Result |", "| --- | --- | --- |"]
    for check, resources in findings.items():
        rows.extend(f"| {labels[resource]} | `{check}` | {status} |" for resource, status in resources.items())
    failures = sum(status == "FAIL" for resources in findings.values() for status in resources.values())
    rows.extend(("", f"**Findings: {failures}**. Coverage: one staging bucket and two unqualified staging functions."))
    return "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("collect", "evaluate"))
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--account")
    parser.add_argument("--summary", type=Path, help="write the sanitized report separately from diagnostic output")
    args = parser.parse_args()
    status = 0
    try:
        if args.command == "collect":
            data = collect(args.account or "")
            with args.snapshot.open("x", encoding="utf-8") as target:
                json.dump(data, target)
            return 0
        else:
            summary = public_summary(json.loads(args.snapshot.read_text(encoding="utf-8")))
    except IncompleteAudit as exc:
        summary = f"## Staging configuration audit\n\n**Incomplete.** {exc}"
        status = 2
    except Exception:
        # Unexpected third-party errors can contain resource identifiers or policies.
        stage = "AWS configuration collection" if args.command == "collect" else "Prowler rule evaluation"
        summary = f"## Staging configuration audit\n\n**Incomplete.** {stage} returned unexpected data."
        status = 2
    if args.summary:
        args.summary.write_text(summary + "\n", encoding="utf-8")
    else:
        print(summary)
    return status


if __name__ == "__main__":
    sys.exit(main())
