# Clever-Trade progress handoff (Claude, 2026-12-11)

> This is a snapshot from before the v0.2.0 release on 2026-12-11, not a live status page. Before a new task, read `AGENTS.md`, inspect the current branch, worktree, remote `dev` and `main`, open PRs, GitHub Actions results, and AWS stacks.
> Earlier snapshots: [2026-12-09 Claude handoff](2026-12-09-claude-progress-handoff.md) (before v0.1.0), [Codex handoff](2026-12-09-codex-progress-handoff.md), and [project kickoff](2026-12-09-codex-project-kickoff.md). Their current-state statements are historical.

## 1. One-line status

Read-only personal stock-information assistant: collects official information and quotes, generates a Chinese brief, and emails it; **it never places orders**. Local execution is complete; **AWS staging is deployed** and automatically deployed when changes merge into `dev`; **prod is not deployed**, with `PROD_AUTO_DEPLOY=false`.

## 2. Documentation map

| Document | Content |
| --- | --- |
| `AGENTS.md`, `CLAUDE.md` | Approval, branch, incremental-commit, AWS, and no-order rules |
| `README.md` | Local development, checks, configuration, `.env`, email, deduplication, sources, and quotes |
| `docs/plans/2026-12-11-cloud-deployment-plan.md` | Cloud architecture and cost estimate |
| `docs/deployment.md` | Environments, CI/CD, setup, SSM secrets, deployment, and rollback |
| `docs/security.md` | Security checks, expected Access Analyzer findings, fixed issues, and cdk-nag exceptions |
| `docs/reviews/2026-12-09-architecture-review.md` | Architecture review and R1–R14 decision table |

## 3. Content merged into `dev` since v0.1.0

| PR | Content |
| --- | --- |
| #8 (included in v0.1.0) | ChatGPT prompt appended to email |
| #9 (included in v0.1.0) | Price context: previous-close change, opening gap, intraday/52-week range, QQQ/SPY/SMH benchmarks, and relative strength |
| #10 (included in v0.1.0) | Cloud code: S3 state, SSM secrets, Lambda entry points, SEC 8-K/Form 4 alerts, and CDK |
| #12 | ChatGPT prompt v2: fixed format, importance levels, web search for price moves, Form 4 10b5-1 explanation, and no trading advice |
| #13 | Renamed cloud test environment to **staging**; `CleverTrade-CICD`, GitHub OIDC, CI, automatic staging deployment, and gated prod deployment |
| #14 | OIDC trust conditions use GitHub numeric IDs |
| #15 | Security checks: gitleaks, bandit, pip-audit, npm audit, Trivy, cdk-nag least privilege, defusedxml, HTTPS-only requests, ECR push scanning, and Access Analyzer |
| #16, #17, #23 | Actions upgrades and Dependabot exclusions for runtime/toolchain major versions |
| #24 | TypeScript 5.6 → 5.9 via Dependabot |
| #25 | `scripts/check.sh`: all checks run in a container and CI calls the same script |

All PRs used normal merges rather than squash merges, so each step remains traceable. Dependabot PRs #18–#22 were closed with reasons in their PR comments.

## 4. Environments

| Environment | Location | Branch | Deployment | Schedule |
| --- | --- | --- | --- | --- |
| local | `.venv` managed by uv; only `requirements.txt`; rebuildable | `feature/*` | — | — |
| staging | `CleverTrade-Staging`, `clever-trade-staging-*`, SSM `/clever-trade/staging/` | `dev` | push to `dev`: tests → security → deploy → smoke test | **Disabled** to avoid sharing the free API quota with prod |
| prod | `CleverTrade-Prod` (**not deployed**), SSM `/clever-trade/prod/` (**not populated**) | `main` | only `PROD_AUTO_DEPLOY=true` or manual workflow run | Enabled after deployment |

AWS uses one account in `eu-central-1`; the account ID is the GitHub variable `AWS_ACCOUNT_ID`. Existing stacks at snapshot time were `CDKToolkit`, `CleverTrade-CICD`, `CleverTrade-Staging`, and `CleverTrade-AccountSecurity`. The old `CleverTrade-dev` stack and bucket were deleted. Local administrator login uses IAM Identity Center: `aws sso login --profile clever-trade-admin`; no long-lived key.

Staging smoke tests passed, one real `[STAGING]` email was sent, and deduplication state was written to S3.

## 5. Code structure

- `clever_trade/`: sources, models, reporting (Markdown/HTML/JSON and ChatGPT prompt), delivery, local/S3 state, SSM secrets, SEC alerts, Lambda handlers, calendar, and CLI.
- `infra/` (TypeScript CDK): environment stack, CI/CD stack, account-security stack, and cdk-nag in `bin/app.ts`.
- `.github/workflows/`: CI, security, staging deployment, prod deployment; `.github/dependabot.yml`.
- `scripts/check.sh`: all checks; `scripts/smoke-test.sh`: post-deployment checks without email; `Dockerfile`: Lambda image with build-time Amazon Linux security updates.

## 6. Decisions confirmed on 12-10 and 12-11

- Cloud architecture: Lambda container, EventBridge Scheduler, S3, SSM, and CloudWatch; no VPC, NAT, or Secrets Manager; target €10/month and estimate €0.1–0.5.
- SEC alerts cover 8-K and Form 4 every five minutes on US trading days; no email when there is no new file.
- Cloud environments are **staging** and **prod**; `dev` is only a branch. Staging deploys after merging to `dev`; prod automatic deployment starts disabled and the user decides when to enable it.
- Security uses free tools and AWS features only; Security Hub, Inspector, and GuardDuty remain disabled.
- Local development uses `.venv`; verification always runs in the container through `scripts/check.sh`.
- The ChatGPT prompt may search the web for price-move causes but gives no trading advice.
- Do not replace licensed quote sources with web scraping.

## 7. Known pitfalls

- Repository commit IDs use SHA-256; `actions/checkout` needed a custom SHA-256 fetch step.
- GitHub OIDC `sub` contains numeric IDs; inspect CloudTrail's `AssumeRoleWithWebIdentity` event if rejected.
- SSM `GetParametersByPath` needs permissions for both the path without the trailing wildcard and the child parameters.
- Without `ListBucket`, missing S3 objects return AccessDenied rather than NoSuchKey; handle first-run state accordingly.
- The local `gh` token lacked `workflow` permission for an old Dependabot Actions PR; use a feature branch for equivalent updates.
- Local pip is unavailable; use uv for `.venv` and the container for checks.
- The Lambda base image is pinned to its Amazon Linux release; `dnf upgrade --releasever=latest` is needed for security fixes.
- Local RIE image tests keep `docker run` alive; stop the container after use.

## 8. Known limitations

- Free quotes have no pre-market/after-hours data, volume covers only some venues, and SIE has no quote source.
- Frequent Form 4 filings are combined into one email; `alerts.ALERT_FORMS` can be narrowed to 8-K.
- Prod's first S3 deduplication state is empty and sends the previous 24 hours once; copy local state first if desired.
- Staging and prod share one account and CDK bootstrap roles; naming and IAM are isolation, not a hard account boundary.
- New Python builds leave old ECR images and require periodic cleanup.
- At snapshot time, governance documents had not yet described staging/CI/CD or this handoff; governance-file edits require user authorization.

## 9. Candidate next steps (all require user confirmation)

1. Deploy prod: populate prod SSM, optionally set `ALARM_EMAIL`, decide whether to seed deduplication, then enable `PROD_AUTO_DEPLOY` or run manually.
2. Research German sources and Siemens quotes/official information.
3. Planned major upgrades: cdk-nag 3, TypeScript 7, and the Lambda Python version across local, CI, and image.
4. Add an ECR old-image lifecycle rule.
5. Adjust the ChatGPT prompt after observing real user results.

## 10. Next-session checklist

- [ ] Read `AGENTS.md`; run `git status`, `git log origin/dev -5`, and `git log origin/main -3`.
- [ ] Run `gh pr list` and `gh run list --limit 5` for staging and weekly security results.
- [ ] Log in with `aws sso login --profile clever-trade-admin`; list CloudFormation stacks and verify the four stacks above.
- [ ] Run `scripts/check.sh` before and after code changes.
