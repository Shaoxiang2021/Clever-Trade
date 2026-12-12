# Cloud deployment guide (AWS CDK + GitHub Actions)

See the [cloud deployment plan](plans/2026-12-11-cloud-deployment-plan.md) for design and cost assumptions.

## Environments

One AWS account in `eu-central-1`, isolated with naming prefixes and IAM permissions:

| Environment | Location | Branch | Deployment | Schedules |
| --- | --- | --- | --- | --- |
| local | Developer workstation | `feature/*` | — | — |
| staging | `CleverTrade-Staging`, resources `clever-trade-staging-*`, parameters `/clever-trade/staging/` | `dev` | Automatic deployment, smoke tests, and Prowler configuration audit | **Disabled** (to avoid competing with prod for the same free API quota) |
| prod | `CleverTrade-Prod`, resources `clever-trade-prod-*`, parameters `/clever-trade/prod/` | `main` | After a merge to `main`, automatic only when `PROD_AUTO_DEPLOY=true`; disabled by default | Enabled |

`CleverTrade-CICD` manages GitHub OIDC. Deployment roles are bound separately to `dev` and `main`. The independent read-only Prowler role `clever-trade-audit-staging` is bound to `dev`. Workflows use short-lived credentials.

Staging email subjects contain `[STAGING]`.

## GitHub Actions

| Workflow | Trigger | Action |
| --- | --- | --- |
| `CI` | Every PR | Python tests and CDK tests, including cdk-nag, without connecting to AWS |
| `Security` | Every PR, before each deployment, and every Monday | gitleaks, bandit, pip-audit, npm audit, and Trivy; see [security checks](security.md) |
| `Deploy staging` | Push to `dev` (normally after a PR merge) | Tests and security checks → deploy staging → `scripts/smoke-test.sh staging` → Prowler |
| `Deploy prod` | Push to `main` | Runs only when `PROD_AUTO_DEPLOY` is `true`: tests and security checks → deploy prod → smoke test. A manual “Run workflow” on `main` also deploys. |

Smoke tests run demo mode, a real-data dry run, and an SEC alert dry run in sequence. **They do not send email**; they fail when required SSM parameters are missing.

Repository settings (Settings → Secrets and variables → Actions):

- Variable `AWS_ACCOUNT_ID`: the AWS account ID.
- Variable `PROD_AUTO_DEPLOY`: `false` (default) or `true`. Enable automatic prod deployment with `gh variable set PROD_AUTO_DEPLOY --body true`.
- Optional secret `ALARM_EMAIL`: recipient for prod alarms and budget alerts. Without it, no email subscription or budget alarm is created.

## First-time setup (once, locally, with administrator access)

```bash
aws sso login --profile clever-trade-admin
export AWS_PROFILE=clever-trade-admin
cd infra && npm ci && npm run build
npx cdk bootstrap aws://<account ID>/eu-central-1        # already completed
npx cdk deploy CleverTrade-AccountSecurity             # ECR push scanning and Access Analyzer (free)
gh variable set AWS_ACCOUNT_ID --body <account ID>
gh variable set PROD_AUTO_DEPLOY --body false
```

### Initialize the Prowler read-only role

During first setup, manually deploy staging as described below and obtain the physical name of the deployed data bucket. For an account with an existing staging stack, update `CleverTrade-CICD` as an administrator before merging the PR that enables scanning. Accept only the single S3 bucket in the `CleverTrade-Staging` stack in the same account and Frankfurt region.

```bash
aws cloudformation list-stack-resources \
  --region eu-central-1 --stack-name CleverTrade-Staging \
  --query "StackResourceSummaries[?ResourceType=='AWS::S3::Bucket'].PhysicalResourceId" \
  --output text
```

Pass the verified physical name as the `StagingAuditBucketName` parameter when updating `CleverTrade-CICD`. If the staging bucket is replaced, update the role's bucket permission the same way. A missing role or bucket permission causes the post-smoke scan to fail. Actual deployment requires separate approval.

## Enter secrets (one set per environment)

Variables are `SEC_USER_AGENT`, `TWELVE_DATA_API_KEY`, `SMTP_USER`, `SMTP_APP_PASSWORD`, and `MAIL_TO`, with optional `MAIL_FROM`, `SMTP_HOST`, and `SMTP_PORT`. Values are the same as in local `.env`.

**Console:** select Frankfurt → Systems Manager → Parameter Store → Create parameter:

- Name: `/clever-trade/<staging|prod>/<variable name>`;
- Tier: Standard; Type: SecureString; Data type: text; KMS key: default `alias/aws/ssm`;
- Do not add quotes around values.

**CLI** (values are not displayed or retained in shell history):

```bash
ENV=staging
for NAME in SEC_USER_AGENT TWELVE_DATA_API_KEY SMTP_USER SMTP_APP_PASSWORD MAIL_TO; do
  read -rsp "$NAME: " VALUE; echo
  aws ssm put-parameter --name "/clever-trade/$ENV/$NAME" --type SecureString --value "$VALUE" --overwrite >/dev/null && echo "  saved"
done
unset VALUE
aws ssm get-parameters-by-path --path "/clever-trade/$ENV/" --query 'Parameters[].Name'   # names only
```

## Manual deployment and testing (local, administrator access)

```bash
cd infra
npx cdk diff CleverTrade-Staging
npx cdk deploy CleverTrade-Staging
cd .. && scripts/smoke-test.sh staging        # does not send email
aws lambda invoke --function-name clever-trade-staging-brief --cli-binary-format raw-in-base64-out \
  --payload '{}' /dev/stdout                  # sends one real [STAGING] email
```

Logs: `aws logs tail /aws/lambda/clever-trade-staging-brief --since 1h`.

Generated files are stored under `reports/year/month/day/` in that environment's S3 bucket.

## Prod

- Deploy only from `main`: enable `PROD_AUTO_DEPLOY`, manually run the workflow on GitHub, or run `npx cdk deploy CleverTrade-Prod -c alarm_email=<email>` locally.
- **First run:** the new S3 deduplication state is empty, so the first SEC alert sends all 8-K and Form 4 filings from the previous 24 hours. To avoid that, copy local state first: `aws s3 cp data/state/seen.json s3://<prod bucket>/state/seen.json`.

## Pause, rollback, and delete

- **Stop email immediately:** EventBridge console → Scheduler → Schedules → select `clever-trade-prod-*` → Disable.
- **Stop automatic deployment:** `gh variable set PROD_AUTO_DEPLOY --body false`.
- **Rollback:** revert and merge the problematic commit, or check out the previous version locally and run `npx cdk deploy`.
- **Delete:** `npx cdk destroy CleverTrade-Staging`. S3 buckets are retained and are not deleted; if they are no longer wanted, empty and delete them manually in the S3 console.

## Cost and cleanup

- Cloud resource cost follows the original estimate of €0.1–0.5 per month. Prowler uses the existing GitHub runner and read-only AWS configuration reads. Standard GitHub-hosted runner minutes are free for a public repository; see [GitHub Actions billing](https://docs.github.com/en/actions/concepts/billing-and-usage).
- Every Python code change pushes a new image to the CDK ECR repository; old images are not removed automatically. Periodically delete old images in ECR or add a lifecycle rule, such as retaining only the latest 10.

## Alarms

- `clever-trade-<env>-BriefFailed`: brief execution failed because all sources failed or email could not be sent.
- `clever-trade-<env>-AlertsFailing`: SEC alerts have failed for 45 consecutive minutes.
- Alarms send email only when their state changes.
