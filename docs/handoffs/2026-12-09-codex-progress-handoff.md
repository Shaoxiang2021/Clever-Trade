# Clever-Trade progress handoff (Codex, 2026-12-09)

> This is a snapshot after PR #2 was merged on 2026-12-09, not a live status page. Claude was developing in parallel. Before a new task, read `AGENTS.md`, inspect the current branch, worktree, remote `dev`, open PRs, and relevant documents. An unmerged branch is not delivered functionality.

## 1. References and collaboration boundaries

- The [project kickoff](2026-12-09-codex-project-kickoff.md) contains the original requirements and boundaries; statements such as “no application code” are historical.
- The [Claude architecture review](../reviews/2026-12-09-architecture-review.md) contains proposals and a review-time state snapshot. Proposals are not approved decisions unless the user later confirmed them.
- `AGENTS.md` is authoritative for approval, branching, incremental commits, and data quality; `CLAUDE.md` adds Claude-specific reminders.
- At handoff time, two agents were working in separate worktrees. Do not switch, clean, or commit another worktree. Start each new task from the latest `dev` in a fresh feature branch.

## 2. Content merged into `dev`

| PR | Status and commits | Actual capability |
| --- | --- | --- |
| [#1](https://github.com/Shaoxiang2021/Clever-Trade/pull/1) local brief MVP | Merged into `dev`; `cd66e4b`, `5b0917e`, `33f5c1b` | Read-only local NVDA prototype with sourced records, NVIDIA RSS titles, optional Twelve Data minute quotes, Chinese Markdown brief, and JSON evidence pack; failures and stale data are explicit. |
| [#2](https://github.com/Shaoxiang2021/Clever-Trade/pull/2) trading calendar | Merged into `dev`; `29bb59d`, `68cfe80`, `a9db5f3`, `682d285`, `19f6872` | Plans Xetra +30 minutes, US −30/+30 minutes, handles DST, independent closures and early closes, and supports `--mode plan` plus manual `live --checkpoint` within ±5 minutes. |

PR #2 used a normal merge and retained incremental commits; merge commit `39bdd16`. At handoff time, `origin/dev` pointed there, `main` was at `548ede1`, and no `dev` → `main` release merge existed. Before merging PR #2, `.venv/bin/python -m unittest discover -s tests -v` passed 26 offline tests. GitHub reported no CI check for that branch. These are historical results, not evidence for later commits.

## 3. Incomplete work and data limits

- The system was still local and manual: no background schedule, email, persistent deduplication, CDK template, AWS deployment, or automatic trading. The user operates Scalable Capital manually.
- Free Twelve Data US minute quotes cover only some venues. Minute volume is not total US volume or an executable quote. Missing, stale, or keyless data must be unavailable/stale; a news title is not a verified fact or price forecast.
- German NVDA quotes, Europe/US linkage analysis, complete official disclosures, and regulatory-body verification were not complete. Claude's source branch had to be judged by its actual PR, tests, and merge state.
- The exchange calendar used the community library as confirmed by the user. Closures display “休市” and skip the checkpoint; temporary closures and exchange changes still require current calendar/source labels.
- The user preferred AWS CDK after the overall feature was ready; an earlier SAM proposal was not adopted. Monthly target was €10 or less. Any real AWS creation, secret configuration, or email requires separate approval and cost review.

## 4. Handoff status

This document was created on `feature/codex-handoff-refresh` for a PR into `dev`; it was not part of `dev` until merged. The original kickoff file was renamed to its dated name and references were repaired in commit `dff0be6`; the progress handoff and entry-point update were separate commits. Do not infer merge status from this document.

Before a new session, run `git status --short --branch`, `git worktree list`, `git log --oneline -5 origin/dev`, and inspect open PRs and the latest user confirmation. For each new task, propose scope, branch, verification, and AWS/cost impact in Chinese, wait for explicit approval, develop in a feature branch, target `dev`, and reach `main` only through a later approved PR. Never copy API keys, mailbox credentials, or AWS credentials into a handoff.
