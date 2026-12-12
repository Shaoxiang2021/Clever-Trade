#!/usr/bin/env bash
# Collect only staging configuration, then evaluate it inside Prowler without an AWS session.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
summary="${GITHUB_STEP_SUMMARY:-/dev/stdout}"
snapshot="$scratch/snapshot.json"
public_report="$scratch/public.md"

write_incomplete() {
  printf '## Staging configuration audit\n\n**Incomplete.** %s\n' "$1" > "$public_report"
}

report_failure() {
  if [[ -n "${GITHUB_STEP_SUMMARY:-}" ]]; then
    cat "$public_report" >> "$summary"
  fi
  cat "$public_report" >&2
}

if ! python3 scripts/staging_audit.py collect "$snapshot" --account "${EXPECTED_AWS_ACCOUNT:-}" \
  --summary "$public_report" > "$scratch/collector-diagnostics" 2>&1; then
  if [[ ! -s "$public_report" ]]; then
    write_incomplete 'AWS configuration collection did not produce an audit summary.'
  fi
  report_failure
  exit 2
fi

image="$(cat scripts/prowler-image.txt)"
: > "$public_report"
status=0
# The pinned image's non-root user owns the Prowler virtual environment.
# Pass the private snapshot over stdin so the image user needs no host file permissions.
docker run --rm --interactive --network none --entrypoint /bin/sh \
  --mount "type=bind,src=$PWD/scripts/staging_audit.py,dst=/audit.py,readonly" \
  "$image" -ec '
    umask 077
    report="$(mktemp)"
    status=0
    /home/prowler/.venv/bin/python /audit.py evaluate /dev/stdin --summary "$report" >&2 || status=$?
    cat "$report"
    exit "$status"
  ' < "$snapshot" > "$public_report" 2> "$scratch/diagnostics" || status=$?
if [[ "$status" -eq 0 && -s "$public_report" ]]; then
  cat "$public_report" >> "$summary"
  exit 0
fi
if [[ ! -s "$public_report" ]]; then
  case "$status" in
    125) write_incomplete 'Docker could not start the Prowler container.' ;;
    126|127) write_incomplete 'Docker could not execute the Prowler command.' ;;
    *) write_incomplete 'Prowler rule evaluation did not produce an audit summary.' ;;
  esac
fi
report_failure
exit 2
