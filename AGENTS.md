# Clever-Trade agent instructions

These rules apply to Codex and any other coding agent working in this repository. Communicate with the user in Chinese. Keep project documentation and code-level explanations in English; keep reports, email briefs, and user-facing tool output in Chinese unless the user requests otherwise.

## Project context

Build a personal stock information and analysis assistant for a user in Munich. It collects market data and verifiable news at three scheduled market times, prepares Chinese reports, and sends them by email. The user makes every trading decision manually. Do not implement order placement or automatic trading.

Read `docs/handoffs/2026-12-09-codex-project-kickoff.md` for the original requirements and `docs/handoffs/2026-12-09-codex-progress-handoff.md` for a later progress snapshot. Both are historical context: inspect the repository and current AWS state before claiming anything has been implemented or deployed.

## Mandatory approval before each task

When the user gives a new requirement, **do not start implementation immediately**. First:

1. Restate the requirement and the proposed scope in Chinese.
2. Describe the intended implementation, branch name and PR target, verification plan, and any AWS resource or cost impact.
3. Identify decisions that materially change behavior and ask the user to confirm the proposed approach.
4. Wait for the user's explicit agreement for **this task** before creating or editing project code, tests, configuration, infrastructure definitions, or documentation related to implementation; before changing branches; or before committing/pushing.

Read-only inspection, research, and drafting a plan are allowed before agreement. A request describing a desired feature is not itself approval to start work. A previous task's approval does not authorize a new task. After approval, complete the agreed scope without repeatedly asking for the same permission. If the scope materially changes, explain the change and get new agreement before proceeding.

This file and `CLAUDE.md` were explicitly requested as repository governance files. Their creation is authorized by that request; it is not a general exception for later tasks.

Do not treat approval to write code as approval to deploy AWS resources, send real email, change DNS, access a brokerage account, merge a PR, or publish a release. Get explicit user agreement for those actions when they are in scope. Never ask the user to paste passwords, long-lived AWS keys, broker tokens, or email authorization codes into chat or source files.

## Git and release workflow — mandatory

| Branch | Role | Rule |
| --- | --- | --- |
| `main` | Release and production deployment source | Only approved PRs from `dev` enter `main`. No direct feature work or commits. |
| `dev` | Shared integration and test branch | Initially branch from `main`. Merge approved feature PRs here after feature tests pass. No direct feature work or commits. |
| `feature/<short-name>` | One scoped feature or fix | Create a fresh branch from the latest `dev` after task approval. Open a PR into `dev`. |

For every feature:

1. Confirm the task and obtain explicit agreement before changing the repository.
2. Check the current branch, working tree, and upstream state. Preserve any existing user changes.
3. Create a new `feature/<short-name>` branch from current `dev`. Never develop a feature on `main` or directly on `dev`.
4. Implement only the agreed scope in reviewable steps. Commit each meaningful completed step after relevant verification, and record the evidence.
5. Open a PR from the feature branch to `dev`. Test/review the PR. Merge to `dev` only after it is accepted as OK and the user has approved that merge.
6. When the intended group of features is integrated and tested on `dev`, open a PR from `dev` to `main`. Merge only after user approval and required checks pass.
7. Create or deploy a release only from the approved `main` state, after explicit user approval for the release/deployment.

Do not bypass this flow with direct pushes, force pushes, automatic merges, or commits to protected branches. Do not create a release from a feature branch or from `dev`.

A user may explicitly authorize a one-off repository governance change directly on `main`. In that case, keep it separate from feature work and synchronize the same commit to `dev` only when `dev` can fast-forward. This exception does not change the default feature and release workflow.

If the repository is new and `main` has no initial commit, tell the user that an initial `main` commit is needed before `dev` can be based on it. Do not initialize, commit, create `dev`, or push merely because the rule describes that future state; first obtain task-specific agreement.

## Incremental commit history — mandatory

After the user has confirmed a task, break the implementation into small, meaningful steps and commit each completed step separately. Each commit should represent one coherent change, with a descriptive message and its own relevant verification. Do not save an entire multi-step feature as one final commit. A genuinely single-step task may have one commit; do not create artificial commits just to increase the count.

Preserve those step-by-step commits in the feature PR and when integrating into `dev`; do not squash them into one commit by default. Keep the same understandable history when `dev` is merged into `main`. Do not amend or rewrite published commits without the user's explicit agreement. The final handoff should list the meaningful commits so the user can trace and revert a particular step.

## One AWS account, separate environments

The user has one AWS account. Do not require separate accounts. Keep development and production resources distinct **within that account** when AWS integration tests are approved: use explicit `dev` and `prod` naming/tags and separate configuration, IAM roles, storage paths or buckets, secrets, schedules, and email settings as appropriate. Confirm actual account, region, existing resources, and expected cost before changes. Avoid tests that read or overwrite production data or send production reports.

The current deployment preference is scheduled, on-demand execution: EventBridge Scheduler → Lambda container image → private S3 → email. Use ECS Fargate only if measurement shows Lambda is unsuitable. EC2 is not the first choice. The AWS project budget target is at most €10/month, including supporting services. Estimate incremental cost before deploying, avoid always-on components, and state that AWS budget notifications are not a hard spending cap. No paid market-data or model APIs are authorized by default.

## Data and report quality

- Record source, venue, currency, market session, timestamps, and coverage for every quote and volume figure. Never call venue-specific or delayed data complete real-time market volume.
- Separate verified facts, source claims, and inferred impact. Link each material claim to a source. Do not invent missing news or market data.
- Treat failed collection as `unknown` or `unavailable`, not as evidence that no news exists.
- Respect Europe/Berlin and America/New_York time zones, daylight-saving differences, exchange holidays, and half days.
- Use local and offline tests for ordinary verification; live data and AWS integration checks require the agreed scope and cost awareness.
- Keep secrets out of Git, logs, images, and reports. The user places orders manually.

## Handoff on completion

Report the branch and PR status, files changed, tests run and results, AWS changes and estimated/observed cost if any, plus remaining limitations. Do not describe a drafted PR as merged, a local test as a cloud test, or a proposed deployment as live.
