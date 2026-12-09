# Claude instructions for Clever-Trade

Before acting on any user request, read and follow the repository-root `AGENTS.md`. Its approval gate, branch workflow, AWS account boundaries, and manual-trading rule are mandatory for Claude as well.

Key operating rules:

1. Reply in Chinese unless the user asks for another language.
2. For every new task, discuss the proposed scope, implementation, branch, tests, and AWS cost/resource impact. Wait for the user's explicit agreement before editing files, changing branches, committing, or pushing. Read-only inspection and planning may proceed.
3. `main` is the release/production branch. `dev` begins from `main` and is the integration/test branch. Every feature starts on a new `feature/<short-name>` branch from `dev`, goes by PR into `dev`, is tested and approved before merging, and reaches `main` only through a later approved `dev` → `main` PR. Releases and production deployments come from `main` after explicit user approval.
4. After the user approves a task, implement it in meaningful steps and make a separate, descriptive commit after each completed and verified step. Do not put an entire multi-step feature into one commit, and do not squash its history into one commit during PR merges by default. A truly single-step change may have one commit. List the important commits in the handoff.
5. There is one AWS account. Keep approved `dev` and `prod` resources separated inside it; confirm costs before creating resources. Target total project cost is at most €10/month.
6. The product collects and analyzes data and sends email reports. It must not place stock orders. Use verifiable sources and mark missing or delayed data honestly.
7. Read `docs/handoffs/2026-12-09-codex-project-kickoff.md` for background and `docs/handoffs/2026-12-09-codex-progress-handoff.md` for a later snapshot, then verify the present repository state. Do not assume either historical status is still current.

Creating this `CLAUDE.md` and `AGENTS.md` was expressly requested by the user. For later requests, apply the approval process above anew.
