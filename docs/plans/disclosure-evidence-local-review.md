# Local disclosure evidence review

The `feature/disclosure-evidence` branch brings together the changes exercised on
`feature/disclosure-evidence-preview`. The user-facing briefs, emails, and ChatGPT
prompt are in Chinese. Source excerpts retain their original wording.

| Area | Coverage |
| --- | --- |
| NVIDIA earnings | Supported 8-K Exhibit 99.1 releases contribute cited excerpts. An exact match from the issuer's feed can share the SEC event ID. The filing metadata remains available if an exhibit is unavailable. |
| Same-quarter revenue | Reported revenue and guidance use a prior disclosure for the same fiscal quarter when available. The Company Facts check uses 10-Q/K filings with SEC acceptance times at or before the cutoff. |
| Disclosure timing and BIS | The evidence pack distinguishes SEC acceptance timestamps, day-precision publication dates, amendments, prior delivery, and recorded first observation. BIS entries include the official abstract, document number, and stated effective date when available. |
| Siemens statutory filings | The brief and JSON link to the [official disclosure page](https://www.siemens.com/de-de/company/investor-relations/ad-hoc-releases/) for manual review. Permission for automated collection and analysis has not been verified. See the [Siemens terms](https://www.siemens.com/de-de/terms-of-use/) and [EQS News terms](https://www.eqs-news.com/termsandconditions/). |
| ChatGPT prompt | The prompt reads across the watchlist, leads with the main disclosure, and covers up to three material events with source links. This change overlaps with [PR #30](https://github.com/Shaoxiang2021/Clever-Trade/pull/30). |

First observation comes from retained records of successful email delivery. Older
observations without recorded timestamps remain unknown. The NVIDIA parser covers
supported English-language earnings release formats and leaves unavailable
comparisons blank.

## Replay from local source captures

```bash
scripts/check.sh test
.venv/bin/python -m experiments.disclosure_preview
```

Place the saved public SEC and Federal Register responses under
`reports/disclosure-evidence-preview/samples/` before running the replay. The
[replay module](../../experiments/disclosure_preview.py) lists the expected
filenames. It reads those captures without network access and writes Markdown,
JSON, and email previews to `reports/disclosure-evidence-preview/`. You can pass
`--output-dir` to use another directory containing `samples/`. Captures and
generated files stay outside Git.

## Review results

### NVIDIA, August 28, 2024

The user ran the report prompt with `nvda-2024-08-28.json` and supplied the
resulting Chinese brief. It led with FY2025 Q2 actual revenue of USD 30.04 billion,
7.29% above the company's prior guidance midpoint and USD 1.48 billion above the
upper bound. The Q3 outlook was reported separately at USD 32.5 billion ±2%, with
an implied 8.19% sequential increase at the midpoint. The brief identified the lack
of consensus estimates, historical quotes, and full disclosure coverage. All three
evidence IDs resolved to the supplied excerpts.

| Evidence ID | Location |
| --- | --- |
| `000104581024000262:actual` | [Q2 FY2025 earnings release, GAAP revenue row](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000262/q2fy25pr.htm) |
| `000104581024000262:outlook` | [Q2 FY2025 earnings release, Q3 outlook](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000262/q2fy25pr.htm) |
| `000104581024000113:outlook` | [Q1 FY2025 earnings release, Q2 outlook](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000113/q1fy25pr.htm) |

The simulated cutoff was 21:00 UTC (23:00 CEST). The saved SEC records put the
8-K acceptance at 20:21:16 UTC and the 10-Q acceptance at 21:05:08 UTC. The 8-K
exhibit supports the revenue comparison. The Company Facts check remains
unavailable at that cutoff. This review covers one historical report.

### BIS and Siemens, December 4, 2024

The offline replay preserved the Federal Register publication date at day
precision and included the original English abstract and source URL. Siemens
statutory filings remained marked as requiring manual review.
