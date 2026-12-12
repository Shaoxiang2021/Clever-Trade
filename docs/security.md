# Security checks

Staging and prod depend on `Security` and `CI` before deployment. Staging also has a post-deployment configuration audit.

## Code and dependencies (`scripts/check.sh`)

GitHub Actions `CI` and `Security` call the same checks as local development: `scripts/check.sh` for everything, or `scripts/check.sh secrets|python|node|image|test` for one category.

Checks run on every PR, before each deployment, and every Monday on the default branch to find newly disclosed vulnerabilities.

| Check | Tool | Failure condition |
| --- | --- | --- |
| Secrets in commit history | gitleaks (full history; output masks values) | Any suspected secret |
| Python code | bandit | Any finding; exceptions require `# nosec <rule>` and a reason on the preceding line |
| Python dependencies | pip-audit | Any known vulnerability |
| CDK dependencies | npm audit | Moderate or higher |
| Lambda image | Trivy | HIGH/CRITICAL when a fixed version exists |
| AWS infrastructure | cdk-nag (AwsSolutions rules, during CDK tests and every synth/deploy) | Any finding without a documented reason |

## Post-deployment staging audit

After the `dev` deployment and smoke test succeed, `Audit staging with Prowler` checks the real AWS configuration. The scope is one data bucket and two unversioned Lambda functions in `CleverTrade-Staging` in `eu-central-1`. The first version checks S3 bucket-level public-access blocking and default encryption, Lambda resource policies, public function URLs, and the four bucket-level public-access protection settings expected by CDK.

GitHub uses the separate `clever-trade-audit-staging` OIDC role. The collector reads expected resources from the staging stack and sends configuration-read requests only for those resources. The network-disabled container uses the pinned Prowler image's non-root user and reads the private configuration snapshot from standard input. The container needs no AWS credentials.

- **Findings:** the GitHub Actions summary keeps the corresponding check result. Deployment is retained and the scan currently runs in report-only mode.
- **Insufficient permissions, missing configuration, or missing results:** the scan job fails and marks the audit incomplete. The failed step log and job summary show the stage and a sanitized reason. A function that exists without a function URL is shown as `NOT CONFIGURED`.
- Public-repository Actions summaries contain only fixed resource labels, check names, and statuses. Configuration snapshots stay in the runner's temporary directory and are removed when the job exits.

Run `scripts/check.sh prowler` to execute offline Docker fixtures covering a normal configuration, public access, insufficient permissions, and an empty report. See the [deployment guide](deployment.md) for the role setup required before use.

For supply-chain protection, third-party Actions are pinned to commit SHAs and scanner images to digests. Dependabot opens weekly update PRs against `dev` for pip, npm, Actions, and Docker. The following major upgrades are ignored and require separate tasks: `@types/node` (must match Node 22 in workflows), `typescript`, `cdk-nag`, and the Python version in the Lambda base image (must match local development and CI).

Before merging a Dependabot PR, verify that each pinned Action SHA corresponds to the official repository's version tag: `gh api repos/<owner>/<action>/commits/<tag> -q .sha`.

## AWS account (`CleverTrade-AccountSecurity` stack)

- **ECR push scanning** (BASIC, free): every new image is scanned; results are available in the ECR image details.
- **IAM Access Analyzer** (external access, free): lists resources accessible from outside the account. These three results are **expected**:
  - `clever-trade-deploy-staging` and `clever-trade-deploy-prod`: used by GitHub OIDC and restricted to the repository and corresponding branch with numeric IDs;
  - `AWSReservedSSO_AdministratorAccess_*`: the role used for IAM Identity Center login.

  Any other finding, such as a public S3 bucket, must be investigated. View findings with:

  ```bash
  aws accessanalyzer list-findings-v2 --analyzer-arn \
    arn:aws:access-analyzer:eu-central-1:<account ID>:analyzer/clever-trade-external-access \
    --query 'findings[?status==`ACTIVE`].[resourceType,resource]'
  ```

- Paid services that are intentionally disabled: Security Hub (which requires AWS Config), Amazon Inspector, GuardDuty, ECR enhanced scanning, and unused-access analysis in Access Analyzer.

## Issues fixed (first scan on 2026-12-11)

| Source | Issue | Fix |
| --- | --- | --- |
| bandit B314/B405 | `xml.etree` parsed external RSS/XML and could be exposed to entity-expansion attacks | Use `defusedxml` |
| bandit B310 | `urlopen` did not restrict the protocol and could be redirected to `file:` | `http_get` allows HTTPS only, including redirects |
| Trivy | Lambda base image had 30 high-severity system-package vulnerabilities (glibc, sqlite, rpm, krb5, and others) | Upgrade to the latest Amazon Linux release during the build |
| npm audit | Low-severity `minimatch` dependency of `aws-cdk-lib` | Run `npm audit fix` |
| cdk-nag | Excess permissions for deleting/listing all S3 objects, managed log policies, all function versions, and wildcard deployment roles; SNS did not enforce TLS | Restrict permissions to specific objects, log groups, and functions; enable `enforceSSL` for SNS |

## cdk-nag rules allowed with documented reasons

- `AwsSolutions-IAM5`: SSM `/clever-trade/<env>/*` (read parameters under the environment path), `kms:Decrypt` on `*` (the `aws/ssm` key ARN is not known before deployment; a condition restricts use to SSM decryption), log streams under this function's log group, and dated archive objects under `reports/*`.
- `AwsSolutions-S1`: the data bucket has no access logging because only the two functions in this stack can access it; enabling logging would require another bucket.
