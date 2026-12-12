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
docker run --rm --network none --user "$(id -u):$(id -g)" \
  --entrypoint /home/prowler/.venv/bin/python \
  --mount "type=bind,src=$PWD/scripts/staging_audit.py,dst=/audit.py,readonly" \
  --mount "type=bind,src=$snapshot,dst=/snapshot.json,readonly" \
  --mount "type=bind,src=$public_report,dst=/public.md" \
  "$image" /audit.py evaluate /snapshot.json --summary /public.md > "$scratch/diagnostics" 2>&1 || status=$?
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
