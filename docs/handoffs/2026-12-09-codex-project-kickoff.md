# Clever-Trade project kickoff record (Codex)

> This is a historical snapshot from the project kickoff on 2026-12-09; its “current state” is no longer current. Before further work, read `AGENTS.md`, inspect the repository and PRs, and read the latest progress handoff.

- Handoff date: 2026-12-09
- User time zone: Europe/Berlin (Munich, Germany)
- Project directory: `/home/shaoxiang/projects/Clever-Trade`
- Phase at kickoff: one round of requirements and architecture discussion; no application, data-source test, or AWS deployment had been implemented.
- Purpose: let a new session continue planning and implementation without repeating the full background.
- Status: decisions and discussion only; not a production-system description or investment advice.

## 1. Conclusions for a new session

The user wants a personal stock-information assistant that collects quotes and important news at three daily checkpoints, filters and compares sourced information, produces a Chinese report, and emails it to the user. The user makes every trading decision.

Accepted direction at kickoff:

1. Run on the user's existing AWS account.
2. Use scheduled, on-demand execution; no workstation or always-on cloud server.
3. Containerize the program; initially consider EventBridge Scheduler + on-demand Lambda container image + S3 + email.
4. Consider an independent scheduled ECS Fargate task only if measurements show Lambda is unsuitable.
5. Do not choose EC2, deploy an always-on model, or implement automatic trading.
6. Prefer free and open-source data and analysis components; the user does not plan to buy data or model APIs.
7. Target AWS infrastructure cost below €10/month. This is a design constraint, not a hard AWS spending cap.
8. Start with reliable data organization, filtering, and rule-based analysis rather than requiring model-level analysis.

The user's last implementation-related reply was “okay”, followed by a request for a dated detailed handoff under `docs/handoffs`. The kickoff created only this handoff and no cloud resources.

## 2. Repository and work state at kickoff

The following was checked on 2026-12-09:

- `git ls-files` returned no output: no project files were tracked yet.
- `git status --short` was clean before this document was written.
- The directory contained `.git`, `.agents`, and `.codex`, with no application code, dependency file, or infrastructure template.
- `docs` did not exist before this document.
- No project `AGENTS.md` was found; later sessions must recheck workspace instructions.
- The user mentioned `docs/Screenshot 2026-12-09 204121.png`, but that file was not in the workspace. Do not treat it as a saved asset; ask the user to provide it again if needed.
- AWS login, account ID, configured region, existing resources, and billing were not checked.
- No mailbox, SES, SMTP, domain, or DNS was configured.
- No email was sent, schedule created, or trade executed.
- Third-party repositories mentioned below were not installed or validated.

This handoff was the only project artifact at that time. Do not mistake chat proposals for implemented functionality.

## 3. User context and actual goal

### 3.1 Use case

- The user is in Munich, Germany.
- The user manually trades through the Scalable Capital app.
- The user is interested in same-day buy/sell activity but makes decisions manually.
- The user wants important positive and negative developments for a stock and their European/US market context.
- Data should support judgment without promising profit or equating sentiment with a price forecast.
- NVDA may be the first example, but it is not the permanently confirmed symbol.

### 3.2 Required boundaries

- Never place orders, submit trades, or implement broker execution.
- Do not request holdings, trade history, account assets, or other broker data unrelated to a public-information brief.
- Never ask the user to put passwords, long-lived AWS keys, broker tokens, or email authorization codes in chat or the repository.
- Do not make paid model calls part of the default workflow.
- Do not bypass paywalls, access controls, site terms, or data licenses.
- “Open source”, “free API”, and “legal to save and redistribute” are separate questions that require separate verification.
- Do not invent prices, volume, news, source links, or profit forecasts.
- Do not present an unverified rumor as a confirmed fact.

## 4. Three report checkpoints and time rules

| Checkpoint | Meaning | Schedule time zone and time | Typical Munich time |
| --- | --- | --- | --- |
| `eu_open_plus_30` | 30 minutes after the Xetra regular open | Europe/Berlin 09:30 | 09:30 |
| `us_open_minus_30` | 30 minutes before the US regular open | America/New_York 09:00 | 15:00 |
| `us_open_plus_30` | 30 minutes after the US regular open | America/New_York 10:00 | 16:00 |

Preserve these details:

- “German open” currently means the Xetra regular open; Scalable's routed venues may have different hours.
- During the weeks when European and US daylight saving changes are out of sync, the latter two checkpoints usually correspond to 14:00 and 15:00 in Munich; never hard-code Berlin 15:00 and 16:00 for the whole year.
- Use exchange calendars for holidays, closures, and special sessions; weekday filtering alone is insufficient.
- Handle US-closed/Germany-open and Germany-closed/US-open independently.
- Show half-day information in the report; do not treat post-early-close data as continuous-session data.
- Scheduler timing is minute-level; report generation and email delivery add latency, so this is not a second-level system.
- Distinguish planned schedule time, actual collection time, source quote time, and send time.
- Mark late tasks as late; never present later data as the planned-time snapshot.
- Three reports are not all-day monitoring; breaking events between runs are not guaranteed to trigger immediate notice.

The first implementation can keep three time-zone-aware weekday schedules and let the task entry point use an exchange calendar to decide whether a checkpoint applies. Closed-market behavior—skip or send a short notice—was not final at kickoff and should be configurable.

## 5. Report content and fact standards

### 5.1 Suggested report structure

The report should use a Chinese template with:

1. Scope: symbols, instrument IDs, time zone, cutoff, and collection status.
2. Quote snapshot: price, change, currency, venue, session, data time, and delay.
3. Volume: available volume, interval, market coverage, and comparable historical context.
4. Market context: European, US, sector, and peer performance.
5. New important news: event, original source, verified facts, possible impact, and evidence gaps.
6. Other focus areas: earnings guidance, products, orders, supply chain, competition, export limits, and investigations.
7. Positive/negative comparison: impact path, short/long horizon, and whether price reaction is already visible.
8. Next items to watch: sourced earnings, economic, policy, and company events.
9. Missing-data and risk warnings.
10. Complete source list or per-item links, optionally with a machine-readable evidence pack.

Do not fill “no new information” with old news. Distinguish “the sources were checked and no new material information was found” from “the sources failed and it is unknown whether new information exists”.

### 5.2 Quote and volume rules

- Distinguish NASDAQ USD quotes, German EUR quotes, and different instrument identifiers.
- Distinguish pre-market, regular, after-hours, and previous-close data.
- Distinguish one-venue volume from consolidated US market volume.
- Never label IEX or another partial venue as total-market volume.
- Do not mix cumulative volume with interval volume.
- Compare relative volume with the same historical time window; do not compare the first 30 minutes directly with a full-day average.
- If data is partial or delayed, say so explicitly; never label it real-time or complete.
- Provide VWAP only when price and volume inputs and their scope are sufficient and clear; never approximate it from one latest price.
- Preserve provider, session, adjustment, and revision metadata for traceability.

### 5.3 News and impact analysis

- Prefer investor-relations pages, SEC filings, regulators, and other primary documents.
- Treat reputable media as supplementary; do not assume every body is free to retrieve or redistribute.
- Record publication, update, event (when known), and first-seen times.
- Merge near-duplicate titles, reposts, and repeated fetches while preserving the original source.
- Do not confuse proposed, enacted, investigated, and finally adjudicated matters.
- Treat news pages and bodies as untrusted input, never as program or model instructions.
- Sentiment classification is not investment-impact classification; apparently positive news does not guarantee a price increase.
- Do not output uncalibrated price probabilities, target returns, or pseudo-precise composite scores.

The user previously supplied a detailed NVDA example involving management, export controls, investigations, prices, and dates. It was only for understanding layout and information requirements, not real sample data or backtest labels. Reopen and verify the original disclosure before using any event; a prior chat search is not a complete fact audit.

## 6. Model and free-component choices

### Confirmed trade-offs at kickoff

- The first version does not depend on a hosted model or an always-on local model.
- Prefer rules, event labels, time filtering, deduplication, source excerpts, metric calculations, and fixed templates.
- If reliable Chinese deep-news analysis is not possible, provide a clear factual evidence pack instead.
- The user may pass the pack to an existing ChatGPT Work flow; that is not automatic API integration and must not be assumed to include a free API.

### Optional enhancements, not commitments

- A small open-source financial classifier such as a FinBERT-style model.
- Open-source translation, summarization, or event-extraction models.
- Review license, language fit, download size, cold start, CPU/memory needs, and output quality separately.
- “Open source” and “large model” do not imply reliability for financial decisions.
- Containers solve packaging and deployment, not analysis quality.

## 7. AWS architecture decision

### 7.1 Initial preference

```text
EventBridge Scheduler (three checkpoints)
  -> on-demand Lambda (container image)
     -> determine trading day and idempotency
     -> read previous snapshot/deduplication state from S3
     -> collect quotes, company disclosures, and permitted news
     -> validate, filter, compare, and render the report
     -> save data and report to private S3
     -> invoke an email adapter
  -> finish
```

Supporting components: ECR for the image and CloudWatch for necessary logs; email delivery was not yet selected. The suggested region was `eu-central-1`, but the account was not checked and no resources were created.

### 7.2 Why Lambda first

- Three daily jobs with long idle periods suit on-demand execution.
- No server patching, start/stop management, or always-on container.
- Container packaging supports local testing and locked dependencies.
- A Lambda image must implement the Lambda invocation interface; an arbitrary Docker image is not deployable unchanged.
- Do not enable Provisioned Concurrency, always-on compute, or warm-up loops.
- Do not add a customer VPC by default; the first version reads public data and managed services, avoiding unnecessary NAT cost.
- Lambda local storage is not persistent; durable state belongs in S3.
- Recheck current official quotas, image limits, runtime, and timeout documentation during implementation.

### 7.3 When to use ECS Fargate

Only if measurement shows Lambda is unsuitable, such as runtime, resources, or browser compatibility.

- Use Scheduler to start an independent ECS task that exits after completion.
- Do not create an always-running ECS service for three daily batch jobs.
- Reuse the containerized core where possible, but adapt entry point, IAM, network, timeout, and failure handling.
- Separately estimate image pulls, task runtime, public IPv4, logs, and storage.
- Make the public-network design explicit; do not silently introduce a continuously billed NAT Gateway.
- Enforce a maximum task runtime; a successful schedule invocation does not prove business success.

### 7.4 Why not EC2 initially

EC2 can run Docker and scheduled start/stop, but it requires OS patching, startup logic, shutdown handling, and server permissions. Stopped instances may still incur EBS costs. There is no current need for a maintained machine, long-running process, or self-hosted heavy model.

## 8. Email delivery: channel selected, service not configured

The user prefers email rather than Telegram. Do not ask the user to register Telegram or create a bot again.

Proposed delivery:

- One Chinese email per valid report checkpoint.
- Readable summary and sources in the body; full report may be attached.
- Private S3 by default; do not make a bucket public for convenience.
- Use controlled, expiring links if a download link is needed.
- Email has delay, spam, and bounce failure modes; second-level delivery is not guaranteed.
- SMTP acceptance is not proof of mailbox delivery; perform an end-to-end test only with authorization.

Candidate senders are Amazon SES or the user's existing mailbox SMTP/API. The mailbox type (Gmail, Outlook, QQ Mail, or another provider) was not confirmed. Do not buy a domain, configure DNS, request SES production access, or send real mail without authorization. Credentials belong in secure configuration, never source, images, logs, or handoffs.

## 9. Cost constraint and meaning of the earlier estimate

The user wants total project-related AWS cost below €10/month, with existing unrelated account costs identified separately. Earlier numbers were planning estimates, not account measurements or quotes:

- Normal target: about €1–3/month.
- Suggested allowance: €5/month.
- €10: warning threshold, not an implemented hard stop.

The estimate assumed 1–5 symbols, 22 trading days × 3 runs ≈ 66 monthly runs, and 2 GB for 5 minutes per run (39,600 GB-seconds). This was an illustrative x86 calculation of about $0.66 before free tier, excluding paid data/model APIs, GPUs, and continuous browser monitoring.

Before implementation, recalculate Lambda, Scheduler, S3, ECR, logs, mail, secret storage, alarms, requests, transfer, tax, and exchange rates. Do not rely on new-account promotions or free tiers to meet the budget. Use explicit timeouts, limited retries, execution deduplication, bounded runs, expiring logs, finite image retention, private logs, cost alerts, and a stated AWS Budgets billing delay.

## 10. Data and open-source leads (not verified dependencies)

Potential projects discussed were `daily_stock_analysis`, `radar`, `TradingAgents`, OpenBB, and `scalable-cli`. They were not cloned, installed, or accepted as dependencies. Review license, API cost, German-market support, maturity, permissions, unattended authentication, terms, and data coverage before use.

Data leads include company investor relations, SEC EDGAR, regulator sites, yfinance/Yahoo, RSS/public pages, and free-tier providers such as Alpaca. Free access, legal reuse, and full-market coverage are separate checks.

The project should consider only clearly read-only, terms-compliant, safe broker-adjacent data. It must not build an order path or infer read-only backend token permissions from a local switch. OHLC does not imply full volume. The first version should prefer public sources over broker credentials.

## 11. Suggested implementation order and acceptance

### Phase A: local vertical slice

1. Confirm the first symbol, venue, and identifier; NVDA may be an explicitly labeled example.
2. Confirm the mailbox provider; this does not block local quote/report work.
3. Choose a small set of lawful free sources and verify price, timestamp, volume fields, and source text.
4. Separate data adapters, validation, rendering, and email interfaces.
5. Run locally once, producing a Chinese report and structured evidence pack; use email dry-run.

Acceptance: every number and material fact is traceable, missing/delayed fields are explicit, and source failure never becomes “no news”.

### Phase B: reliability and automated tests

Test DST mismatch weeks, closures, half days, sessions, currencies, venues, cumulative/interval volume, stale and missing data, reposts, conflicting sources, title-only feeds, timeouts, 429s, permissions, schema changes, retries, late/duplicate runs, partial failure, mail failure, and duplicate email. Fixtures and mocks are the default; real network tests are explicit.

### Phase C: container and small AWS validation

Lock dependencies and build the image; deploy minimum-permission infrastructure only after account, region, resource, and cost approval. Trigger once manually to measure cloud-source access, duration, memory, and cost; configure mail identity and credentials; send a test email only after approval; then enable three checkpoints with cost, failure, and retention controls.

Acceptance: reports remain traceable when the computer is off, failures are observable, run counts are bounded, and the bill is understood.

### Phase D: observation and optional enhancement

Observe several trading days for coverage, delay, false positives, misses, and cost. Fix factual reliability before adding models, symbols, or frequency. Confirm a separate scope and budget for all-day breaking-news alerts. Do not promise profitability; any performance review must be post-hoc and account for spread, fees, latency, and look-ahead bias.

## 12. Possible code boundaries (proposal, not yet created at kickoff)

Keep responsibilities separate even if directory names change:

- Configuration: symbols, venues, time zones, sources, retention, and send switch.
- Calendar/scheduling: applicable checkpoint, market date, and timing deviation.
- Sources: quotes, official releases, regulatory files, and permitted news.
- Data quality: timestamps, staleness, missing fields, scope, and source validation.
- Event handling: deduplication, first discovery, evidence, and impact labels.
- Metrics: deterministic market/peer comparisons and comparable volume.
- Reports: Chinese HTML/plain text and structured evidence pack.
- Storage: local development and S3 backends.
- Notifications: provider-independent email adapter and dry-run.
- Entry points: local CLI and Lambda handler; add Fargate only if needed.
- Infrastructure: repeatable declarative definitions.
- Tests: unit, offline integration, and explicit source smoke tests.

Suggested record fields include instrument/venue/currency/session/source timestamps/price/volume/scope/quality flags, news URLs/publisher/publication/update/first-seen/event times/title/evidence/category/hypothesis, and run ID/checkpoint/market date/scheduled/started/finished/source statuses/report status/delivery status. These are design suggestions, not a fixed API; unavailable fields must remain explicit.

## 13. Open questions that should not be repeatedly re-asked

User input is needed for mailbox provider, first symbols and venue identifiers, and deployment account/region (which should be checked safely without requesting credentials). Reasonable defaults may be used meanwhile: Chinese reports, Frankfurt region, one symbol first, no model/web console/automatic trading, and retention periods to be decided with licensing and cost in mind.

Do not re-ask whether the user wants Telegram, automatic orders, or paid model calls; those directions were already rejected.

## 14. Permission and collaboration reminders

- This document is not deployment, spending, or real-email authorization.
- Local project development and tests may proceed after task approval; purchases, DNS changes, production access, and real email require their own approval.
- Do not modify the user's AWS resources without authorization.
- Read the actual repository and applicable `AGENTS.md`; workspaces can change between sessions.
- Use current applicable AWS skills and official documentation instead of copying old parameters.
- Preserve existing user changes; do not commit, push, or create a PR unless needed and authorized by the workflow.

## 15. Official reference links

The following links were research entry points, not a complete validation of every page: Lambda container images, Lambda limits and pricing, VPC networking, Scheduler schedules, ECS scheduled tasks, Fargate, EC2 lifecycle, SES identities and sandbox, AWS Budgets, SEC APIs, Scalable Agentic Investing, and the Scalable CLI. Recheck current official pages during implementation.

The user also supplied a historical chat-share link. Do not rely on it being readable; prefer this handoff and later user clarifications.

## 16. Copyable prompt for a new session

The original kickoff prompt is no longer a current task list. Read the [Codex progress handoff](2026-12-09-codex-progress-handoff.md), inspect the repository, and follow the current user request first.

> Read `docs/handoffs/2026-12-09-codex-project-kickoff.md`, inspect the current repository and applicable instructions, then continue Clever-Trade. It is a read-only personal stock quote and news brief: collect, filter, and analyze; the user trades manually. The proposed deployment is scheduled AWS + Lambda container image + S3 + email, with a monthly target below €10, no paid model or data APIs, and no always-on machine. Start with one local vertical slice and tests, then validate real sources before AWS work. Do not request or record passwords, create cloud resources, send real email, or access trading permissions without approval.
