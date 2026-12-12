import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import staging_audit
from staging_audit import BLOCK_FIELDS, FUNCTIONS, IncompleteAudit, aws, collect, pinned_findings


ACCOUNT = "123456789012"
BUCKET = "example-sensitive-staging-bucket"


def fixture_fetch(service, operation, *args, **kwargs):
    if (service, operation) == ("sts", "get-caller-identity"):
        return {"Account": ACCOUNT}
    if (service, operation) == ("cloudformation", "list-stack-resources"):
        assert args == ("--stack-name", "CleverTrade-Staging")
        return {"StackResourceSummaries": [
            {"ResourceType": "AWS::S3::Bucket", "PhysicalResourceId": BUCKET},
            *({"ResourceType": "AWS::Lambda::Function", "PhysicalResourceId": name} for name in FUNCTIONS),
        ]}
    if service == "s3api":
        assert args == ("--bucket", BUCKET, "--expected-bucket-owner", ACCOUNT)
        if operation == "get-public-access-block":
            return {"PublicAccessBlockConfiguration": dict.fromkeys(BLOCK_FIELDS, True)}
        if operation == "get-bucket-encryption":
            return {"ServerSideEncryptionConfiguration": {"Rules": [
                {"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}},
            ]}}
    if service == "lambda":
        assert args[0] == "--function-name" and args[1] in FUNCTIONS
        if operation == "get-function-concurrency":
            return {}
        if operation in {"get-policy", "get-function-url-config"}:
            assert kwargs["absent_code"] == "ResourceNotFoundException"
            return None
    raise AssertionError(f"Unexpected operation {service} {operation}")


def run_evaluator(data):
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "snapshot.json"
        source.write_text(json.dumps(data), encoding="utf-8")
        summary = Path(folder) / "public.md"
        runner = Path(staging_audit.__file__)
        result = subprocess.run([sys.executable, str(runner), "evaluate", str(source), "--summary", str(summary)],
                                capture_output=True, text=True, check=False)
        return result, summary.read_text(encoding="utf-8")


class CollectionTests(unittest.TestCase):
    def test_collection_uses_only_expected_staging_resources(self):
        data = collect(ACCOUNT, fixture_fetch)
        self.assertEqual(set(data["functions"]), set(FUNCTIONS))
        self.assertTrue(all(item["policy"] == {"Statement": []} and item["url_auth"] is None
                            for item in data["functions"].values()))

    def test_missing_staging_resource_stops_before_reading_service_configuration(self):
        def missing(service, operation, *args, **kwargs):
            if service in {"lambda", "s3api"}:
                self.fail("Unexpected direct resource call with incomplete stack inventory")
            result = fixture_fetch(service, operation, *args, **kwargs)
            if operation == "list-stack-resources":
                result["StackResourceSummaries"].pop()
            return result
        with self.assertRaisesRegex(IncompleteAudit, "expected staging"):
            collect(ACCOUNT, missing)

    def test_access_denied_is_not_treated_as_an_absent_policy(self):
        stderr = "aws: [ERROR]: An error occurred (AccessDeniedException) when calling GetPolicy: private details"
        with patch("staging_audit.subprocess.run", return_value=subprocess.CompletedProcess([], 254, "", stderr)):
            with self.assertRaises(IncompleteAudit) as caught:
                aws("lambda", "get-policy", absent_code="ResourceNotFoundException")
        self.assertEqual(str(caught.exception), "AWS lambda get-policy: access denied")

    def test_optional_lambda_configuration_can_be_absent_in_both_cli_formats(self):
        for operation in ("get-policy", "get-function-url-config"):
            for prefix in ("", "aws: [ERROR]: "):
                with self.subTest(operation=operation, prefix=prefix):
                    stderr = f"\n{prefix}An error occurred (ResourceNotFoundException): private details"
                    result = subprocess.CompletedProcess([], 254, "", stderr)
                    with patch("staging_audit.subprocess.run", return_value=result):
                        self.assertIsNone(aws("lambda", operation, absent_code="ResourceNotFoundException"))

    def test_only_known_failure_reasons_are_reported(self):
        for code, reason in (
            ("ExpiredToken", "credentials unavailable or expired"),
            ("ThrottlingException", "request throttled"),
            ("SensitiveCustomError", "request could not be verified"),
        ):
            with self.subTest(code=code):
                stderr = f"private warning\nAn error occurred ({code}): private details"
                result = subprocess.CompletedProcess([], 254, "", stderr)
                with patch("staging_audit.subprocess.run", return_value=result):
                    with self.assertRaises(IncompleteAudit) as caught:
                        aws("s3api", "get-public-access-block")
                self.assertEqual(str(caught.exception), f"AWS s3api get-public-access-block: {reason}")

    def test_timeout_identifies_operation_without_command_arguments(self):
        timeout = subprocess.TimeoutExpired(["aws", "--bucket", BUCKET], 30)
        with patch("staging_audit.subprocess.run", side_effect=timeout):
            with self.assertRaises(IncompleteAudit) as caught:
                aws("s3api", "get-public-access-block", "--bucket", BUCKET)
        self.assertEqual(str(caught.exception), "AWS s3api get-public-access-block timed out")

    def test_wrong_account_stops_before_resource_discovery(self):
        with self.assertRaisesRegex(IncompleteAudit, "Unexpected AWS account"):
            collect("098765432101", fixture_fetch)


class ProwlerRulesTests(unittest.TestCase):
    def test_scope_and_absent_function_urls_are_visible_without_ids(self):
        result, summary = run_evaluator(collect(ACCOUNT, fixture_fetch))
        self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
        self.assertIn("**Findings: 0**", summary)
        self.assertEqual(summary.count("| PASS |"), 5)
        self.assertEqual(summary.count("| NOT CONFIGURED |"), 2)
        self.assertEqual(result.stdout, "")
        for private in (ACCOUNT, BUCKET, *FUNCTIONS):
            self.assertNotIn(private, summary)

    def test_real_rules_flag_public_configuration_without_failing_the_job(self):
        data = collect(ACCOUNT, fixture_fetch)
        data["bucket"]["block"] = dict.fromkeys(BLOCK_FIELDS, False)
        data["bucket"]["encryption"] = None
        function = data["functions"]["clever-trade-staging-brief"]
        function.update(url_auth="NONE", policy={"Statement": [
            {"Effect": "Allow", "Principal": "*", "Action": "lambda:InvokeFunction", "Resource": "*"},
        ]})
        result, summary = run_evaluator(data)
        self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
        self.assertIn("**Findings: 5**", summary)
        self.assertIn("| Staging brief function | `awslambda_function_url_public` | FAIL |", summary)

    def test_function_url_using_iam_auth_is_not_public(self):
        data = collect(ACCOUNT, fixture_fetch)
        data["functions"]["clever-trade-staging-brief"]["url_auth"] = "AWS_IAM"
        result, summary = run_evaluator(data)
        self.assertEqual(result.returncode, 0, (result.stdout, result.stderr))
        self.assertIn("| Staging brief function | `awslambda_function_url_public` | PASS |", summary)
        self.assertIn("**Findings: 0**", summary)

    def test_missing_resource_data_fails_as_incomplete(self):
        data = collect(ACCOUNT, fixture_fetch)
        data["functions"] = {}
        result, summary = run_evaluator(data)
        self.assertEqual(result.returncode, 2)
        self.assertIn("Incomplete", summary)
        self.assertNotIn("Findings: 0", summary)

    def test_empty_check_output_is_incomplete_even_with_valid_input(self):
        data = collect(ACCOUNT, fixture_fetch)
        with patch("staging_audit.import_module") as loader:
            loader.return_value.s3_bucket_level_public_access_block.return_value.execute.return_value = []
            with self.assertRaisesRegex(IncompleteAudit, "Missing, duplicate or invalid results"):
                pinned_findings(data)
