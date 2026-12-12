# Clever-Trade progress handoff (Claude, 2026-12-09)

> This is a snapshot after PR #4 was merged into `dev` on 2026-12-09, not a live status page. Before a new task, read `AGENTS.md`, inspect the current branch, worktree, remote `dev`, open PRs, and relevant documents. An unmerged branch is not delivered functionality.

## 1. References and collaboration boundaries

- [Project kickoff](2026-12-09-codex-project-kickoff.md): original requirements, plan, and boundaries; its “current state” is historical.
- [Codex progress handoff](2026-12-09-codex-progress-handoff.md): snapshot after PRs #1 and #2 (local MVP and exchange calendar). Its old Claude-worktree note is obsolete.
- [Claude architecture review](../reviews/2026-12-09-architecture-review.md): review proposals and the **decision table in section 4**. That table is authoritative for decisions and should be updated after user confirmation or rejection.
- `AGENTS.md` contains shared approval, branch, incremental-commit, and data-quality rules; this handoff does not replace it.

**Collaboration state at the end of 2026-12-09:** the user said Codex had stopped working. At the user's request, Claude removed its worktree, leaving `/home/shaoxiang/projects/Clever-Trade` as the only worktree on `dev`. If agents work in parallel again, use separate worktrees and rebase or merge current `dev` before editing shared files such as `models.py`, `reporting.py`, and `__main__.py`.

## 2. Content merged into `dev` in this round

| PR | Status | Content |
| --- | --- | --- |
| [#3](https://github.com/Shaoxiang2021/Clever-Trade/pull/3) Codex handoff refresh | Merged by Claude with user approval using a normal merge | Renamed the old handoff to kickoff, added Codex progress handoff, and recorded decisions R7 and R9 |
| [#4](https://github.com/Shaoxiang2021/Clever-Trade/pull/4) Multi-stock consolidated brief and official sources | Merged by Claude with user approval using a normal merge; merge commit `3c2a69e` | Added the collectors, configuration, and consolidated report |

PR #4 retained incremental commits without squashing, including the `NewsItem` evidence fields, SEC EDGAR and Federal Register collectors, strict watchlist validation and CIK checks, generic RSS/Atom collection, `lookback = "auto"`, consolidated reporting, local `.env` loading, and the decision-table updates. The calendar from PR #2 merged cleanly in `9cb4a7f`. The PR #3 handoff merge (`e994819`) resolved a decision-table conflict by keeping Codex's R7 and R9 updates and the feature branch's R10–R14 entries.

Merged feature branches were deleted locally and remotely after verifying that each had reached `dev`. `main` remained at `548ede1` with governance documents only; no `dev` → `main` merge existed.

**Verification:** before the merge, `.venv/bin/python -m unittest discover -s tests` passed all 70 offline tests. GitHub had no CI checks configured. An explicit local network smoke test was run as described below. These are historical results only.

## 3. Actual capability at handoff

Read-only, local, and manual; no orders, email, or AWS execution.

```bash
.venv/bin/python -m clever_trade --mode check-config   # validate config; verifies CIK online when SEC_USER_AGENT is set
.venv/bin/python -m clever_trade --mode live           # write a consolidated brief to Git-ignored reports/
.venv/bin/python -m clever_trade --mode demo           # fictional data, no network
.venv/bin/python -m clever_trade --mode plan           # three checkpoint plans
```

- **Watchlist:** `config/watchlist.toml`, then NVDA, TSLA, AAPL, ANT (Anthropic), and SIE (Siemens/Xetra), with `max_primary = 10`. Add symbols only in that file.
- **One consolidated report per run:** overview table, one section per stock (quotes/company news/SEC filings), shared regulatory section, then boundaries and all source statuses. External titles are Markdown-escaped.
- **Sources:** company RSS/Atom worked for NVIDIA, Apple, and Siemens; TSLA and ANT had no official RSS. SEC EDGAR allow-listed forms were collected for NVDA, TSLA, AAPL, and ANT. Federal Register BIS documents were collected and keyword matches marked. Twelve Data was optional and untested with a real key; without a key it says “不可用”.
- **News window:** `lookback = "auto"` starts 30 minutes after the previous US trading-day open and expands over weekends/holidays up to 168 hours; `--lookback-hours` overrides it.
- **Local secrets:** `.env` is Git-ignored and mode 600. Agents must not open it or record values in documents, commits, or chat. The program reads it only for `live` and `check-config`; process environment variables win.

## 4. Code structure and interfaces

| Module | Responsibility |
| --- | --- |
| `clever_trade/config.py` | Load and validate `watchlist.toml`; `AppConfig`, `Watch`, `Feed`, `Regulator`, and `verify_sec_ciks()` |
| `clever_trade/sources.py` | `http_get`, RSS/Atom collection, and `collect_twelve_data_quote(symbol=...)` |
| `clever_trade/filings.py` | SEC collection, form and 8-K item mapping, and `user_agent_from_env()` |
| `clever_trade/regulatory.py` | BIS collection and `relevance_tags()` |
| `clever_trade/schedule.py` | Checkpoint planning and `auto_lookback_start(now)` |
| `clever_trade/localenv.py` | Local `.env` loading |
| `clever_trade/models.py` | `Report` aggregate and source-status structures |
| `clever_trade/reporting.py` | Markdown rendering and JSON evidence pack |
| `clever_trade/__main__.py` | CLI and `live_report(...)` |

Conventions: collectors return `(result, SourceResult)`; failures use `error` or `unavailable`, which render as “无法判断” or “未配置”, never “没有新闻”. Incomplete results must be `error` with `incomplete` in detail. Tests default to fictional offline fixtures; network checks are explicit. Configuration uses ISO MIC codes (`XNAS`/`XNYS`/`XETR`), while `Checkpoint.market` still uses the calendar module's `XETR`/`NASDAQ` names.

## 5. Decisions confirmed in this round

- **R2:** reports prioritize news, disclosures, and regulation; quotes are context.
- **R10:** configuration-driven watchlist, first five symbols, maximum ten.
- **R11:** one consolidated report per checkpoint.
- **R12:** peer companies deferred and not reserved in configuration.
- **R13:** automatic lookback implemented; cross-run deduplication awaits S3 state.
- **R14:** German/European statutory ad-hoc sources such as EQS require research.
- Local secrets use Git-ignored `.env`; cloud storage is decided during deployment.
- From the Codex handoff: IaC is AWS CDK, deferred until the feature set is ready.

## 6. Known limitations

- The same item repeats in multiple reports on one day until cross-run state is added.
- SIE has no free quote or statutory ad-hoc source, only press RSS.
- TSLA and ANT have no official RSS, so use SEC 8-K as fallback.
- SEC and BIS use metadata and titles only; “potentially relevant” is keyword matching, not confirmed impact.
- Federal Register dates have day precision only.
- Twelve Data Basic allows about eight requests per minute; excess quote requests fail explicitly.
- ANT was newly listed and lacked earnings history; Form 3/4 frequency and lock-up dates require source verification.
- There was no email, background scheduling, CDK deployment, or AWS deployment at handoff.

## 7. Candidate next steps (each needs user-approved scope)

1. Email dry-run and SMTP adapter; real sending requires separate approval.
2. Research free EQS-style statutory disclosures and SIE quotes.
3. Cross-run deduplication: local state first, S3 in the cloud.
4. CDK deployment after the other features, with cost estimate and approval.
5. After testing a feature group on `dev`, request approval for a `dev` → `main` PR.

## 8. Next-session checklist

```bash
git status --short --branch
git worktree list
git log --oneline -5 origin/dev
gh pr list --state open
.venv/bin/python -m unittest discover -s tests
```

For every new task, propose scope, branch, verification, and AWS/cost impact in Chinese, wait for explicit agreement, then modify a feature branch. Feature PRs target `dev`; `main` requires a separate approved PR. Never copy `.env`, mailbox details, or credentials.
