# Clever-Trade (local prototype)

Clever-Trade is a read-only personal stock-information prototype. It does not connect to a broker, place orders, or run on AWS. Email is sent only when `--send` is explicitly supplied. The watchlist is defined in `config/watchlist.toml` (currently NVDA, TSLA, AAPL, ANT, SPCX, and SIE). Each run creates one consolidated Chinese Markdown brief and a JSON evidence pack from official company RSS/Atom feeds, SEC EDGAR filing metadata, BIS export-control documents on the Federal Register, and optional one-minute Twelve Data quotes. The prototype does not make model-based judgments, analyze Europe/US market linkages, or predict the day's price direction.

## Run locally

Development and verification are separate:

- **Development:** the local `.venv` is for manually running briefs, sending test email, and editor completion. It contains only the dependencies in `requirements.txt` and can be rebuilt at any time.
- **Verification:** `scripts/check.sh` runs all tests and security checks in a pinned container. GitHub CI runs the same script. It does not use `.venv` and cannot see `.env`, `data/`, or `reports/`. Docker is the only local prerequisite.

```bash
# Development environment (Python 3.12 and uv are required:
# sudo snap install astral-uv --classic)
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m clever_trade --mode demo
.venv/bin/python -m clever_trade --mode live

# Verification (the same checks as CI)
scripts/check.sh            # everything, about 1–2 minutes
scripts/check.sh test       # tests only; python, node, secrets, and image are also available
```

If `.venv` becomes unusable, rebuild it with `rm -rf .venv` and rerun the two `uv` commands above. Images and caches used by verification can be removed with `docker image prune` and `docker volume rm clever-trade-pip-cache clever-trade-npm-cache clever-trade-trivy-cache`.

`demo` never uses the network; all data is fictional test data and **must not be used for trading**. `live` accesses the configured official sources. If a source is not configured, lacks a key, or fails, the report is still generated and says “未配置”, “不可用”, or “无法判断” as appropriate; it never turns a collection failure into “no news”. Output is written to the Git-ignored `reports/` directory. Every run creates new `.md` and `.json` files without overwriting older reports. Use `--output-dir` to change the output directory and `--config` to select another configuration file.

## Watchlist configuration

`config/watchlist.toml` contains public information only (symbols, SEC CIKs, official feed URLs, and keywords). **Do not put secrets, account data, or holdings there.** The file contains item-by-item comments. Loading performs strict validation: unknown fields, duplicate symbols or CIKs, unsupported market codes, non-HTTPS feeds or feeds without a restricted path prefix, and more than `max_primary` entries (currently 10) cause an immediate error.

```bash
.venv/bin/python -m clever_trade --mode check-config
```

`check-config` prints a configuration summary. When `SEC_USER_AGENT` is set, it also checks every CIK against the SEC's official company index.

The default news window is `lookback = "auto"`: from **30 minutes after the previous US trading day's open** (the time of the previous report) through now. There is no gap between consecutive trading days; weekends and holidays are expanded automatically, up to 168 hours. Temporarily override it with `--lookback-hours 72` (1–168).

## Local secrets: `.env`

During local development, keep all secrets and contact details in `.env` at the repository root. Git ignores this file. **Do not commit it or paste it into chat:**

```bash
cp .env.example .env
chmod 600 .env
# Use an editor to fill in SEC_USER_AGENT and, optionally, TWELVE_DATA_API_KEY.
```

`live` and `check-config` load `.env` at startup. An environment variable already set in the process takes precedence; empty lines are ignored; no value is printed or written to a report. This is only the local-development arrangement. Cloud deployment will use AWS secret storage such as SSM Parameter Store, designed separately.

## Email

Reports can be sent by email. The subject summarizes company releases, SEC filings, potentially relevant regulatory documents, and source failures. The body contains both HTML and plain text, and the JSON evidence pack is attached. It ends with an optional “交给 ChatGPT 分析” instruction: upload the JSON attachment to ChatGPT with that instruction so it can read the evidence and distinguish facts from inferences. Sending is **disabled by default**.

```bash
.venv/bin/python -m clever_trade --mode live --email-dry-run   # create reports/*.eml only; open it in a mail client
.venv/bin/python -m clever_trade --mode demo --send            # send one fictional demo email for testing
.venv/bin/python -m clever_trade --mode live --send            # send a real brief
```

`--send` requires `SMTP_USER`, `SMTP_APP_PASSWORD`, and `MAIL_TO` in `.env` (see `.env.example`). For Gmail, enable two-step verification and create an application-specific password; **do not use the account login password**. Email is sent only to `MAIL_TO`. After a successful send, the program writes a `reports/*.sent` marker, so the same report is not sent twice. “Email sent” means only that the SMTP server accepted the message; check the mailbox to confirm delivery and spam-folder placement. A send failure exits with code 3.

## Deduplication: previously sent items

Briefs on the same day have overlapping lookback windows. To avoid presenting the same filing repeatedly as a new item, the program remembers **items successfully sent by email**, identified by their source URL:

- Records are stored in `data/state/seen.json` (Git-ignored) and entries older than 30 days are removed automatically. Use `--state-file` to select another path.
- Records are written only after a successful `live --send`. Normal `live`, `--email-dry-run`, `demo`, and failed sends do not write them, so previews do not mark items as reported in a real email.
- Reports never delete items: each section lists new items first, then collapses previously reported items and shows their first-report time. The overview says “N 条（新 X）”; **the email subject counts only new items**.
- If the state file is corrupt or unreadable, all items are treated as new and the report is sent normally. The report says “去重记录无法读取”, and the next successful send writes a valid state file.

## Data sources

| Source | Content | Notes |
| --- | --- | --- |
| Official company RSS/Atom | Release titles, times, and links | Only links under the configured `link_prefix` are accepted. Apple's Atom feed has update times only, so the report notes that the first publication may be earlier. No usable official RSS was found for TSLA or ANT on 2026-12-09; use SEC 8-K filings as the fallback. |
| [SEC EDGAR](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | Allow-listed forms: 8-K, 10-Q, 10-K, NT 10-Q/10-K, 3, 4, 144, S-3, 424B*, and 13D/13G | Metadata only; filing bodies are not fetched. 8-K item codes are rendered with fixed Chinese labels, such as 2.02 for earnings and 5.02 for an executive change. |
| [Federal Register](https://www.federalregister.gov/developers/documentation/api/v1) | All BIS documents | Dates have day-level precision only. Final rules, proposed rules, and notices are distinguished. Nothing is deleted; keyword matches or company mentions are marked “⚑ 可能相关”. |
| Optional Twelve Data | Latest trade, previous close, open, intraday and 52-week ranges, plus market and sector ETFs | See below. There is no free German quote source for SIE. |

The SEC requires a contact identity in the request header; put it in the local `.env` described below. If it is missing, the SEC section is marked “不可用”. It is used only in the HTTP request header and is not written to reports, evidence packs, or source status. The SEC rate limit is 10 requests per second; this program requests each company once per run.

SIE (Siemens) does not file with the SEC. Its statutory ad-hoc announcements, such as EQS disclosures, are not connected yet; only the press RSS feed is currently available.

## Three local collection checkpoints

The prototype currently calculates planned times and supports manual execution at the corresponding checkpoint; **it does not trigger in the background**. The German reference is the Xetra regular-session open at 09:00, not necessarily the venue routed by Scalable or Xetra's extended retail session. The US reference is the Nasdaq regular-session open at 09:30 Eastern Time. Plans account for daylight-saving differences, holidays, and early closes in both markets; a closed market is shown as “休市” and its checkpoint is skipped.

```bash
.venv/bin/python -m clever_trade --mode plan
.venv/bin/python -m clever_trade --mode plan --date 2026-03-16
.venv/bin/python -m clever_trade --mode plan --date 2026-11-26
```

The checkpoint codes are `xetra_after_open` (30 minutes after the German open), `us_before_open` (30 minutes before the US open), and `us_after_open` (30 minutes after the US open). Within five minutes before or after a planned time, manually collect and label a report with:

```bash
.venv/bin/python -m clever_trade --mode live --checkpoint us_before_open
```

Outside that window, or when the market is closed, the command rejects the checkpoint before making network requests. Reports and JSON evidence packs record the planned time, actual run start, and calendar source; request completion time is not yet recorded separately. A `live` run without `--checkpoint` can still be started at any time, but the report says that it is not one of the preset checkpoints. The Nasdaq calendar is mapped to the XNYS US equities calendar in the selected library. Temporary closures, calendar revisions, and special exchange arrangements must still be checked against the latest [Nasdaq holiday calendar](https://www.nasdaq.com/market-activity/stock-market-holiday-schedule) and [Deutsche Börse trading calendar](https://cashmarket.deutsche-boerse.com/cash-en/trading/trading-calendar-and-trading-hours).

## Cloud deployment (AWS)

The prototype can be deployed to AWS to send briefs at the three daily checkpoints and check SEC 8-K and Form 4 filings every five minutes, sending a short email only when new files are found. The design uses a Lambda container and EventBridge Scheduler, with an estimated monthly cost of €0.1–0.5. See the [cloud deployment plan](docs/plans/2026-12-11-cloud-deployment-plan.md), [deployment guide](docs/deployment.md), and [security checks](docs/security.md).

SEC alert previews can also be generated locally (no email is sent by default):

```bash
.venv/bin/python -m clever_trade.alerts --output-dir reports
```

## Optional: quotes and price context

For quote data, create a free Basic account at [Twelve Data](https://twelvedata.com/pricing), put the API key in `TWELVE_DATA_API_KEY` in the local `.env`, and **never send it in chat, commit it, or put it in a report**.

For each stock the program shows the latest price, **change from the previous close**, **opening gap** (open versus previous close), the intraday range, and the 52-week range. The program calculates the percentage change and gap from the previous close instead of trusting a provider percentage.

**Market and sector context:** `[market]` in `config/watchlist.toml` lists reference ETFs (by default QQQ for Nasdaq 100, SPY for the S&P 500, and SMH for semiconductors). Each stock can set `benchmark` to choose one (NVDA defaults to SMH; TSLA, AAPL, and ANT default to QQQ). “相对基准” in the report equals the stock's change from the previous close minus the benchmark's change, in percentage points. It is calculated only when both quotes are available and have the same trading state; otherwise it is “不可比”. This is context only, not a trading signal.

Limitations:

- The free plan has **no pre-market or after-hours data**. The “美股开盘前” brief shows the previous close; the opening gap becomes meaningful only after the open.
- At the US close, the quote is explicitly marked “上一交易时段的数据，非实时”. During a session, an update older than 20 minutes is marked stale.
- Free US data covers only some venues that do not require additional exchange licenses (the provider says about 5% of total US volume). Volume is therefore **not total-market volume** and cannot be compared with average volume; the program does not calculate relative volume, and the price is not an executable quote. Check [Twelve Data's coverage description](https://support.twelvedata.com/en/articles/9935903-us-stock-market-data) and the account terms before use.

The free Basic account permits eight requests per minute. Requests per run equal the number of stocks with `quote_symbol` plus the ETFs in `[market]` (currently 4 + 3 = 7). If the count exceeds eight, configuration loading fails instead of waiting for runtime failure.

The program displays only titles, filing types, publication times, and source links. External titles are treated as untrusted text and escaped for Markdown; the program does not confirm claims from a body it has not read or label them positive or negative.

This version has no automatic scheduler, IaC, or AWS deployment; each requires a separate feature and acceptance. No report is investment advice.

## License

Clever-Trade's project code is licensed under [PolyForm Noncommercial 1.0.0](LICENSE). Personal non-commercial use is free under its terms. Commercial use requires separate authorization from copyright holder Shaoxiang Tan. Third-party dependencies and data remain subject to their own licenses and terms of use.
