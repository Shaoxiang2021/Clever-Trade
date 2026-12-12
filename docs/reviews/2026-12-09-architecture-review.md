# Clever-Trade architecture review (2026-12-09)

- Review date: 2026-12-09
- Reviewer: Claude Code (Opus 5.5), asked by the user to review `docs/handoffs/2026-12-09-codex-project-kickoff.md`
- Review scope: requirements, architecture, implementation order, and repository state observed during the review
- Document status: **review comments and proposals**. Unless marked “confirmed” in the decision table below, a proposal was not approved and must not be implemented as a settled decision.
- Audience: Codex, Claude, and other coding agents working in this repository. The root `AGENTS.md` / `CLAUDE.md` approval and branch rules still apply.

## 0. How to use this document

1. Read `AGENTS.md`, then the handoff, then this review.
2. The handoff is the main source for requirements and context; this document provides corrections and a snapshot of repository state at review time.
3. If a proposal conflicts with the handoff, follow the **latest explicit user confirmation**. Until confirmed, both are candidate approaches; ask the user to choose instead of deciding silently.
4. After the user confirms or rejects a proposal, update the “decision status” table in section 4 with the date, conclusion, and evidence. Do not remove the original analysis.

## 1. Repository state checked during the review (2026-12-09)

The handoff's statement that there was “no application code” was already **out of date**. The observed state was:

| Item | Status |
| --- | --- |
| `main` | `548ede1`, governance documents only (`AGENTS.md`, `CLAUDE.md`, and handoff) |
| `dev` / `origin/dev` | `3bbf4e5`, with PR #1 (`feature/local-report-mvp` → `dev`) merged |
| PR #1 | “feat: local NVDA information brief MVP”, merged into `dev`; no `dev` → `main` PR yet |
| Local branch | `feature/market-session-calendar`, at the same commit as `dev`, with no commits |
| Code | `clever_trade/`: `models.py` (source-aware records), `sources.py` (NVIDIA RSS and optional one-minute Twelve Data quotes), `reporting.py` (Chinese Markdown and JSON evidence pack), `__main__.py` (CLI `--mode demo/live`) |
| Dependencies | Python 3.12 standard library only; no third-party packages |
| Tests | `python3 -m unittest discover -s tests`: all 14 offline tests passed |
| Not implemented | Scheduling, exchange calendars, deduplication state, email, IaC, and AWS deployment |
| AWS | Account not checked and no resources created during the review |

Future agents must use actual `git log` / `gh pr list` results instead of relying on this table.

## 2. Overall conclusion

The direction is viable, and the handoff's boundaries and data-honesty requirements should be retained. The main adjustments concern **focus** and **over-design**:

- Free-source availability and coverage are the largest risks, not AWS architecture.
- The report's core value should be **news, disclosures, regulatory information, and market context**, not quotes and volume; the user's trading app already provides live prices.
- Deployment can be lighter than initially proposed: a zip Lambda package, SAM, and SSM Parameter Store.

## 3. Detailed comments

### 3.1 Keep these parts

- **Boundaries:** no orders, no broker account, no paid model or data APIs; collection failures must be “unknown/unavailable”, never “no news”.
- **Architecture:** EventBridge Scheduler + on-demand Lambda + private S3 + email. About 66 short jobs per month need no EC2, ECS service, or always-on component.
- **Time rules:** Europe/Berlin and America/New_York DST differences, exchange holidays, half days, separate planned and actual times, and late-run markers.
- **Implementation order:** complete a local vertical slice before cloud work; tests are offline by default and network tests are explicit.

### 3.2 [R1] Data sources are the largest risk → move cloud availability testing to phase A

**Problem:** Twelve Data's free US intraday data covers only about 5% of total US volume and cannot represent full-market volume. Yahoo/yfinance has no SLA and AWS IPs may be rate-limited or blocked. Reliable, licensed free EUR quotes and volume for German venues such as Xetra and Tradegate are difficult to find. Therefore the proposed quote, volume, and Europe-market fields may be partial, delayed, or unavailable.

**Recommendation:** Move the proposed phase-C cloud-source check into phase A. Use one minimal Lambda or equivalent cloud environment to call each candidate source once and record status, latency, and field completeness. This requires approval for temporary AWS resources (expected cost near zero, but still must be confirmed). Adjust the report after the result: write “not provided in this version” instead of filling gaps with low-quality data.

### 3.3 [R2] Report priority: news/disclosures/regulation > quotes

The user makes manual intraday decisions and the trading app already has live quotes; a minute-delayed email has little price advantage. The useful part is information that is difficult to aggregate in the app.

Preferred free primary sources, subject to their terms and rate limits:

- SEC EDGAR: 8-K, 10-Q/10-K, and Form 4, with the required User-Agent and rate limits.
- Company IR releases / RSS, including the implemented NVIDIA Newsroom RSS.
- Regulatory sources such as BIS export-control notices and the Federal Register, using the original text and distinguishing proposed, effective, investigated, and adjudicated matters.
- Market context from major indices and peers, with source and delay labels.

Keep quotes as reference information, not executable prices, with the existing staleness and coverage labels.

### 3.4 [R3] Deployment: zip Lambda first, no container image for now

The standard-library-only code fits the managed Python 3.12 runtime and a zip package. This avoids ECR, image builds, image retention, and Lambda runtime-interface adaptation. Switch to a container when heavy dependencies or package-size limits make it necessary. Keep core code and entry points separate so the change remains inexpensive. This proposal changes the handoff's container preference and requires user confirmation.

### 3.5 [R4] Cost estimate is conservative; budget is not the bottleneck

The handoff estimated 2 GB × 5 minutes × 66 runs. Current code is closer to 128–256 MB and tens of seconds, so compute should be near zero. Likely small costs are Secrets Manager (about $0.40 per secret per month; use free standard SSM SecureString instead), CloudWatch logs, and small S3 storage. Keep AWS Budgets, timeouts, limited retries, and deduplication; recalculate official prices before implementation.

### 3.6 [R5] Email delivery

The email provider was not yet confirmed and must not be guessed. For a self-only mailbox, the provider's SMTP with an app password is usually simplest; keep credentials in SSM SecureString. Alternatively implement a delivery adapter with dry-run and SMTP. Real sending requires separate user authorization.

### 3.7 [R6] Exchange-calendar implementation

The standard library has no exchange calendar. Options:

| Option | Advantages | Disadvantages |
| --- | --- | --- |
| A. `exchange_calendars` / `pandas_market_calendars` | Broad data and community maintenance | Adds dependencies, possibly pandas, and license review; may affect zip deployment |
| B. Maintain annual XETR/XNYS holiday and half-day tables in the repository | No dependencies, transparent, easy to audit | Manual yearly updates; must cite official calendars and fail or warn clearly when out of range |

The review preferred B for a two-market personal project, but the user later confirmed option A and it was implemented on `feature/market-session-calendar`. The same branch should define closed-market behavior; the recommended default is skip and record rather than send a notice.

### 3.8 [R7] IaC tool

The review suggested AWS SAM because one `template.yaml` can describe Lambda, Scheduler, S3, IAM, and log retention without Node. The user later explicitly chose AWS CDK and to defer deployment until the overall feature set was ready; SAM remains only a review suggestion.

### 3.9 [R8] Report checkpoints

At 09:30 Berlin, NVDA's European-session volume may be low and the information may mostly be overnight news plus the previous US close. Keep the checkpoint if desired, but label it as an overnight-news summary or initially implement only the two US checkpoints. This does not affect the code structure because checkpoints should remain configurable.

### 3.10 [R9] Documentation maintenance

The handoff's state section becomes stale. Keep stable requirements and background in handoffs, and record changing state in dated progress handoffs or a separate status document. `AGENTS.md` is authoritative for agent rules; handoffs should link to it instead of duplicating rules. The user confirmed the dated Codex handoff approach.

## 4. Decision status

| ID | Topic | Review proposal | Status |
| --- | --- | --- | --- |
| R1 | Move cloud source check earlier | One cloud probe in phase A | Awaiting user confirmation; temporary AWS resources involved |
| R2 | Report priority | News/disclosures/regulation first; quotes as context | Confirmed 2026-12-09; SEC EDGAR and Federal Register/BIS were added on `feature/news-sources` |
| R3 | Deployment form | Zip Lambda first, no container | Awaiting confirmation at review time; later work uses the approved CDK container plan |
| R4 | Secret storage | SSM Parameter Store SecureString | Awaiting confirmation at review time |
| R5 | Email | Confirm provider; prefer SMTP + app password | Provider still requires user decision |
| R6 | Exchange calendar | Option B in the review | User confirmed option A, a community calendar library, on 2026-12-09 |
| R6b | Closed-market behavior | Configurable, default skip and record | User confirmed “show closed and skip the checkpoint” on 2026-12-09 |
| R7 | IaC | AWS SAM | User explicitly chose AWS CDK and to defer deployment; SAM was not adopted |
| R8 | European checkpoint | Keep, relabel as overnight summary, or defer | Awaiting user decision |
| R9 | Documentation structure | Separate changing state from stable background | User confirmed a Codex kickoff plus dated progress handoff |
| R10 | Watchlist | Configuration-driven, maximum 10 primary symbols | User confirmed NVDA, TSLA, AAPL, ANT, and SIE initially; maximum 10 |
| R11 | Report shape | One consolidated report per checkpoint | User confirmed consolidated reports |
| R12 | Peer companies | Fetch peer 8-K only | User deferred it; no configuration field reserved |
| R13 | News window | `lookback = "auto"` from 30 minutes after the previous US open | Implemented on `feature/news-sources`; cross-run deduplication awaited S3 state |
| R14 | German/European sources | Research free EQS-style statutory disclosures and terms | Open; SIE currently has only press RSS, no quote or statutory source |

## 5. Suggested next steps

This section preserves recommendations from review time; current decisions are in section 4.

1. Confirm any remaining calendar and closed-market choices, then follow `AGENTS.md` before development.
2. Confirm the email provider without sharing a password.
3. If approved, run a cloud-source probe and use its results to finalize report coverage.
4. Confirm R3, R4, and R7 before the AWS deployment feature.

## 6. References

- Requirements and context: `docs/handoffs/2026-12-09-codex-project-kickoff.md`
- Agent rules: `AGENTS.md`, `CLAUDE.md`
- Current implementation guide: `README.md`
- Official documentation links are in the handoff; prices and service limits must be rechecked against current official pages during implementation.
