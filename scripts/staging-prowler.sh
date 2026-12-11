#!/usr/bin/env bash
# Collect only staging configuration, then evaluate it inside Prowler without an AWS session.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
summary="${GITHUB_STEP_SUMMARY:-/dev/stdout}"
snapshot="$scratch/snapshot.json"

python3 scripts/staging_audit.py collect "$snapshot" --account "${EXPECTED_AWS_ACCOUNT:?}" >> "$summary"
image="$(cat scripts/prowler-image.txt)"
docker run --rm --network none --user "$(id -u):$(id -g)" \
  --entrypoint /home/prowler/.venv/bin/python \
  --mount "type=bind,src=$PWD/scripts/staging_audit.py,dst=/audit.py,readonly" \
  --mount "type=bind,src=$snapshot,dst=/snapshot.json,readonly" \
  "$image" /audit.py evaluate /snapshot.json >> "$summary"
