#!/usr/bin/env bash
# Smoke test a deployed stage without sending email: demo brief, live dry-run brief, alert dry run.
# Usage: scripts/smoke-test.sh staging|prod   (needs AWS credentials allowed to invoke the functions)
set -euo pipefail
stage="${1:?usage: smoke-test.sh staging|prod}"
case "$stage" in staging|prod) ;; *) echo "unknown stage: $stage" >&2; exit 2 ;; esac
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT

invoke() {
  local fn="clever-trade-${stage}-$1" payload="$2" error
  error="$(aws lambda invoke --function-name "$fn" --cli-binary-format raw-in-base64-out \
    --cli-read-timeout 240 --payload "$payload" "$out/result.json" --query FunctionError --output text)"
  echo "$fn $payload -> $(cat "$out/result.json")"
  if [ "$error" != "None" ]; then
    echo "::error::$fn failed for $payload"
    exit 1
  fi
}

invoke brief '{"demo": true}'
invoke brief '{"dry_run": true}'
invoke alert '{"dry_run": true}'
echo "Smoke test passed for $stage (no email sent)."
