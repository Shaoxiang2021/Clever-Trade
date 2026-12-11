#!/usr/bin/env bash
# The project's checks, in pinned containers. GitHub CI runs exactly this script, so a local
# pass means a CI pass. Nothing is installed on the host and the local .venv is not used.
#
#   scripts/check.sh            all checks
#   scripts/check.sh test       Python tests + CDK tests (incl. cdk-nag)
#   scripts/check.sh python     bandit + pip-audit
#   scripts/check.sh node       npm audit (CDK dependencies)
#   scripts/check.sh secrets    gitleaks over the full git history (values redacted)
#   scripts/check.sh image      build the Lambda image and scan it with Trivy
#   scripts/check.sh prowler    test pinned Prowler checks with offline staging fixtures
#
# Containers get a copy of the working tree without .env, .venv, .git, data/, reports/ and
# node_modules, so local secrets and state never reach a check.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON_IMAGE=python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
NODE_IMAGE=node:22-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070
GITLEAKS_IMAGE=zricethezav/gitleaks:v8.28.0@sha256:cdbb7c955abce02001a9f6c9f602fb195b7fadc1e812065883f695d1eeaba854
TRIVY_IMAGE=aquasec/trivy:0.67.2@sha256:e2b22eac59c02003d8749f5b8d9bd073b62e30fefaef5b7c8371204e0a4b0c08
BANDIT=bandit==1.8.6
PIP_AUDIT=pip-audit==2.9.0

# Shell prelude for a container: copy the mounted repository to /work, leaving local files out.
COPY='mkdir -p /work && tar -C /src --exclude=./.env --exclude="./.env.*" --exclude=./.venv --exclude=./.git \
  --exclude=./data --exclude=./reports --exclude=./infra/node_modules --exclude=./infra/dist \
  --exclude=./infra/cdk.out --exclude="*/__pycache__" -cf - . | tar -C /work -xf - && cd /work'

section() { printf '\n=== %s\n' "$1"; }

in_python() {
  docker run --rm -e PYTHONDONTWRITEBYTECODE=1 -e PIP_DISABLE_PIP_VERSION_CHECK=1 -e PIP_ROOT_USER_ACTION=ignore \
    -v "$PWD:/src:ro" -v clever-trade-pip-cache:/root/.cache/pip "$PYTHON_IMAGE" sh -ec "$COPY && $1"
}

in_node() {
  docker run --rm -v "$PWD:/src:ro" -v clever-trade-npm-cache:/root/.npm "$NODE_IMAGE" sh -ec "$COPY && cd infra && $1"
}

check_test() {
  section "Python tests"
  in_python 'pip install -q -r requirements.txt && python -m unittest discover -s tests'
  section "CDK tests (including cdk-nag)"
  in_node 'npm ci --no-audit --no-fund --loglevel=error && npm test'
}

check_python() {
  section "bandit (Python static analysis)"
  in_python "pip install -q $BANDIT && bandit -q -r clever_trade scripts/staging_audit.py && echo 'bandit: no issues'"
  section "pip-audit (Python dependencies)"
  in_python "pip install -q $PIP_AUDIT && pip-audit -r requirements.txt"
}

check_node() {
  section "npm audit (CDK dependencies)"
  in_node 'npm ci --no-audit --no-fund --ignore-scripts --loglevel=error && npm audit --audit-level=moderate'
}

check_secrets() {
  section "gitleaks (full history, values redacted)"
  docker run --rm -v "$PWD:/repo:ro" "$GITLEAKS_IMAGE" git /repo --redact --no-banner --exit-code 1
}

check_image() {
  section "Lambda image (Trivy: HIGH/CRITICAL with a fix)"
  docker build -q -t clever-trade-lambda:check . >/dev/null
  docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v clever-trade-trivy-cache:/root/.cache "$TRIVY_IMAGE" \
    image --quiet --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 clever-trade-lambda:check
  echo "trivy: no fixable HIGH/CRITICAL findings"
}

check_prowler() {
  section "Prowler staging audit (offline fixtures)"
  docker run --rm --network none \
    --entrypoint /home/prowler/.venv/bin/python \
    --mount "type=bind,src=$PWD/scripts/staging_audit.py,dst=/audit/staging_audit.py,readonly" \
    --mount "type=bind,src=$PWD/scripts/tests/test_staging_audit.py,dst=/audit/test_staging_audit.py,readonly" \
    --workdir /audit "$(cat scripts/prowler-image.txt)" -B -m unittest -v test_staging_audit
}

targets=("$@")
[ ${#targets[@]} -eq 0 ] && targets=(all)
for target in "${targets[@]}"; do
  case "$target" in
    all) check_test; check_python; check_node; check_secrets; check_image; check_prowler ;;
    test|python|node|secrets|image|prowler) "check_$target" ;;
    *) echo "unknown check: $target (use all, test, python, node, secrets, image or prowler)" >&2; exit 2 ;;
  esac
done
printf '\nAll requested checks passed: %s\n' "${targets[*]}"
