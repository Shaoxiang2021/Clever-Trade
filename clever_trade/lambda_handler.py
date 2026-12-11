"""AWS Lambda entry points. Same code path as the local CLI; nothing here places orders.

Environment (set by the CDK stack):
  STATE_URI    s3://bucket/state/seen.json  memory of items already sent
  ARCHIVE_URI  s3://bucket/reports/         where briefs and evidence are kept (optional)
  SSM_PREFIX   /clever-trade/<env>/         secrets, see clever_trade.secrets (optional)
"""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from clever_trade.secrets import load_ssm_parameters


_secrets_loaded = False


class RunFailed(RuntimeError):
    """Raised so Lambda records an error and the CloudWatch alarm fires."""


def _prepare() -> None:
    global _secrets_loaded
    prefix = os.environ.get("SSM_PREFIX")
    if prefix and not _secrets_loaded:
        names = load_ssm_parameters(prefix)
        print(f"Secrets: {len(names)} parameter(s) loaded from SSM")
        _secrets_loaded = True


def _s3_client():
    import boto3

    return boto3.client("s3")


def archive(folder: Path, uri: str | None, now: datetime, client=None) -> list[str]:
    """Copy run output to S3 under <prefix>/YYYY/MM/DD/. Failures are logged, never fatal."""
    if not uri:
        return []
    if not uri.startswith("s3://") or "/" not in uri[5:]:
        print("Archive: ARCHIVE_URI must look like s3://bucket/prefix/")
        return []
    bucket, _, prefix = uri[5:].partition("/")
    prefix = prefix.rstrip("/") + now.strftime("/%Y/%m/%d/") if prefix else now.strftime("%Y/%m/%d/")
    client = client or _s3_client()
    stored = []
    for path in sorted(folder.iterdir()):
        if not path.is_file():
            continue
        try:
            client.put_object(Bucket=bucket, Key=prefix + path.name, Body=path.read_bytes())
            stored.append(prefix + path.name)
        except Exception as exc:
            print(f"Archive: could not store {path.name} ({type(exc).__name__})")
    print(f"Archive: {len(stored)} file(s) stored")
    return stored


def run_cli(args: list[str]) -> tuple[int, str]:
    """Run the CLI, echo its output to the log and return (exit code, output)."""
    from clever_trade.__main__ import main

    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
        try:
            code = main(args)
        except SystemExit as exc:  # argparse errors, e.g. outside the checkpoint window
            code = exc.code if isinstance(exc.code, int) else 2
    output = buffer.getvalue()
    print(output, end="")
    return code, output


def scheduled_today(code: str, now: datetime) -> bool:
    from clever_trade.schedule import BERLIN, plan_checkpoints

    return any(item.code == code for item in plan_checkpoints(now.astimezone(BERLIN).date()))


def brief(event: dict | None, context=None) -> dict:
    """Event: {"checkpoint": "us_after_open"} from the scheduler.

    Manual tests: {"dry_run": true} builds an .eml preview without sending;
    {"demo": true} renders the fictional demo report (no network, no email).
    """
    event = event or {}
    now = datetime.now(timezone.utc)
    checkpoint = event.get("checkpoint")
    if checkpoint is not None:
        from clever_trade.schedule import CHECKPOINT_LABELS

        if checkpoint not in CHECKPOINT_LABELS:
            raise ValueError(f"unknown checkpoint: {checkpoint!r}")
        if not scheduled_today(checkpoint, now):
            print(f"Skipped: {checkpoint} is not scheduled today (market closed)")
            return {"status": "skipped", "reason": "market closed"}
    with tempfile.TemporaryDirectory() as folder:
        if event.get("demo"):
            args = ["--mode", "demo", "--output-dir", folder, "--email-dry-run"]
        else:
            state_uri = os.environ.get("STATE_URI")
            if not state_uri:
                raise RunFailed("STATE_URI is not set")
            _prepare()
            args = ["--mode", "live", "--output-dir", folder, "--state-file", state_uri]
            args += ["--checkpoint", checkpoint] if checkpoint else []
            args.append("--email-dry-run" if event.get("dry_run") else "--send")
        code, _ = run_cli(args)
        stored = archive(Path(folder), os.environ.get("ARCHIVE_URI"), now)
    if code != 0:
        raise RunFailed(f"brief finished with exit code {code}")
    return {"status": "ok", "archived": len(stored)}


def alert(event: dict | None, context=None) -> dict:
    """SEC instant alert poll. Event {"dry_run": true} writes a preview instead of sending."""
    from clever_trade.alerts import run_alert

    event = event or {}
    now = datetime.now(timezone.utc)
    state_uri = os.environ.get("STATE_URI")
    if not state_uri:
        raise RunFailed("STATE_URI is not set")
    _prepare()
    with tempfile.TemporaryDirectory() as folder:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = run_alert(state_uri, Path(folder), send=not event.get("dry_run"), now=now)
        print(buffer.getvalue(), end="")
        stored = archive(Path(folder), os.environ.get("ARCHIVE_URI"), now)
    if code != 0:
        raise RunFailed(f"alert finished with exit code {code}")
    return {"status": "ok", "archived": len(stored)}
