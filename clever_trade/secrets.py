"""Cloud secrets: fill environment variables from SSM Parameter Store.

Parameters live under one prefix per environment, e.g. /clever-trade/prod/SMTP_APP_PASSWORD,
stored as SecureString. Only the names known from .env.example are accepted, existing
environment values win (as with the local .env), and values are never logged.
"""

from __future__ import annotations

import os
import re
from collections.abc import MutableMapping


ALLOWED_NAMES = frozenset({
    "SEC_USER_AGENT", "TWELVE_DATA_API_KEY", "SMTP_USER", "SMTP_APP_PASSWORD",
    "MAIL_TO", "MAIL_FROM", "SMTP_HOST", "SMTP_PORT",
})
_PREFIX = re.compile(r"^/[A-Za-z0-9_.\-/]+/$")


class SecretsError(Exception):
    """Parameters could not be read; the message never contains values."""


def load_ssm_parameters(
    prefix: str, environ: MutableMapping[str, str] = os.environ, client=None
) -> tuple[str, ...]:
    """Set unset allowed variables from SSM parameters under prefix. Returns the names set."""
    if not _PREFIX.match(prefix):
        raise SecretsError("SSM prefix must look like /clever-trade/<env>/")
    if client is None:
        import boto3  # available in the Lambda image

        client = boto3.client("ssm")
    loaded = []
    request = {"Path": prefix, "WithDecryption": True, "Recursive": False}
    try:
        while True:
            response = client.get_parameters_by_path(**request)
            for parameter in response.get("Parameters", []):
                name = parameter["Name"][len(prefix):]
                value = parameter.get("Value", "")
                if name in ALLOWED_NAMES and value and name not in environ:
                    environ[name] = value
                    loaded.append(name)
            if not response.get("NextToken"):
                break
            request["NextToken"] = response["NextToken"]
    except Exception as exc:
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
        raise SecretsError(f"cannot read SSM parameters under {prefix} ({code})") from None
    return tuple(sorted(loaded))
