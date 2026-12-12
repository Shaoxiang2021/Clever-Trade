# Cloud plan: Lambda container + EventBridge Scheduler (2026-12-11)

Status: the user approved the plan and implementation on 2026-12-11. On the same day, the cloud test environment was renamed **staging** (`dev` refers only to the branch) and CI/CD was added; see [docs/deployment.md](../deployment.md).

Branch: `feature/cloud-cdk` (branched from `dev`, PR back to `dev`).

## Goals

- Send briefs automatically at three daily checkpoints without keeping a computer on.
- Check SEC 8-K / Form 4 filings every five minutes on US trading days and send email only when new files exist.
- Keep monthly cost well below €10 (estimated €0.1–0.5).

## Architecture

```
EventBridge Scheduler
  ├─ xetra_after_open   09:30 Europe/Berlin    weekdays ─┐
  ├─ us_before_open     09:00 America/New_York weekdays ─┼→ Lambda "brief" → Gmail SMTP
  ├─ us_after_open      10:00 America/New_York weekdays ─┘
  └─ every 5 minutes 08:00–19:55 America/New_York weekdays → Lambda "alert" → Gmail SMTP
                         │
     S3 (one bucket per environment): state/seen.json (deduplication), reports/ (briefs and JSON evidence packs, delete after 90 days)
     SSM Parameter Store: /clever-trade/<env>/<name>, SecureString, free aws/ssm key
     CloudWatch Logs (14-day retention), alarms → SNS email; AWS Budgets monthly cost alarm
```

- US checkpoints are scheduled in New York time, so the non-synchronized European/US daylight-saving weeks are handled correctly.
- On holidays and early closes, the scheduler still fires on each weekday. `brief` uses the existing `schedule.py` (`exchange-calendars`) to determine whether that checkpoint exists; if the market is closed it exits without sending email.
- Both Lambda functions use the same image with different entry points. The image is based on `public.ecr.aws/lambda/python:3.12`, which includes boto3.
- **No VPC, NAT Gateway, or Secrets Manager:** these would be the main cost drivers.

## Code changes

1. **Replaceable state storage:** `state.py` supports local files and `s3://bucket/key`. S3 writes use conditional writes (If-Match / If-None-Match); when a brief and alert write concurrently, the loser rereads, merges, and retries.
2. **Secrets:** Lambda reads the allowed variables (the same names as `.env.example`) from SSM `/clever-trade/<env>/` at startup without overwriting existing environment variables. Local development continues to read `.env`.
3. **Lambda entry points** in `clever_trade/lambda_handler.py`:
   - `brief`: event `{"checkpoint": "us_after_open"}`; optional `"dry_run": true` creates an `.eml` preview without sending. Generated files are uploaded to `reports/`.
   - `alert`: checks 8-K, 8-K/A, and Form 4 filings from the last 24 hours; items already reported, including in briefs, are skipped. New files are combined into one short email and written to deduplication state after successful delivery.
   - “All sources failed” or “email failed” ends the Lambda with an error and triggers an alarm.
4. **CDK** (`infra/`, TypeScript; Node is available locally while pip is not, and CDK is natively TypeScript; Lambda code remains Python): separate `CleverTrade-Staging` and `CleverTrade-Prod` stacks with environment-specific resource names and tags. Staging schedules are **disabled by default** (otherwise staging and prod would compete for the same free API quota) and are tested manually or in CI. `CleverTrade-CICD` provides GitHub OIDC and two deployment roles.

## Cost estimate (eu-central-1)

| Resource | Monthly usage | Cost |
| --- | --- | --- |
| Lambda | About 3,300 invocations, about 5,000 GB-seconds | 0 (permanent free tier: 1 million requests, 400,000 GB-seconds) |
| EventBridge Scheduler | About 3,300 invocations | 0 (14 million free) |
| S3 | < 50 MB | About €0.01 |
| ECR images | About 0.3–0.5 GB × 2 | About €0.05–0.10 |
| SSM standard parameters | 5–6 | 0 |
| CloudWatch logs and alarms | < 100 MB, up to 4 alarms | 0 (5 GB and 10 alarms free) |
| SNS email | Occasional | 0 |
| **Total** | | **About €0.1–0.5** |

The prod stack creates an AWS Budgets monthly budget of USD 2 and emails an alert above 80%.

## Prerequisites and security

- The user already has the AWS CLI; IAM Identity Center login is recommended (`aws configure sso`) and long-lived keys must not be created.
- The user enters secrets in SSM through the AWS console or CLI. They never enter the repository or chat.
- The alarm email is supplied at deployment with `-c alarm_email=...` and is not stored in the repository.
- Deployment order: merge to `dev` → GitHub Actions deploys staging and runs smoke tests → merge to `main` → when `PROD_AUTO_DEPLOY` is `true`, deploy prod automatically (disabled by default; the user decides when to enable it).
- **First run:** the new S3 deduplication state is empty, so the first alert sends the previous 24 hours of filings once. Copy local `data/state/seen.json` to S3 first if that should be avoided.
- Form 4 filings can be frequent (NVDA may have five in one night). Each check combines them into one email; if that is too much, change `alerts.ALERT_FORMS` to keep only 8-K.
- See [docs/deployment.md](../deployment.md) for operating steps.
- Rollback: deploy the previous CDK version, or disable Scheduler in the console to stop email immediately. S3 buckets use RETAIN, so destroying a stack does not lose deduplication state.
