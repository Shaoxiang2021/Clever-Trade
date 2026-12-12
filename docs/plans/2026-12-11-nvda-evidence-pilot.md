# NVDA earnings and guidance: local ChatGPT evidence-pack comparison

Recorded on 2026-12-11. The current deliverable is an experiment plan. The A/B attachments, ChatGPT answers, and evaluation results have not yet been generated.

## Problem to solve

The user first reads the Chinese brief and then checks the chart in TradingView when needed; trading decisions remain manual. The most time-consuming step is finding the original disclosure and then finding what the company said earlier about the **same fiscal quarter and metric**. The goal is for one JSON file to let ChatGPT explain changes, cite evidence, and identify what still cannot be determined.

The current [JSON output](../../clever_trade/reporting.py) serializes the report directly. The [SEC collector](../../clever_trade/filings.py) records form type, item code, acceptance time, and URL, while the company RSS collector mostly preserves titles and links. Attachments can help discover new filings, but answering “what exactly did management change?” still requires ChatGPT to find the body and historical comparison itself.

**Experiment question:** Does giving the same model checkable source text and a comparable earlier disclosure improve key-fact accuracy, reduce mismatched comparisons, or noticeably reduce manual verification time? One case is for finding value and errors; the result must be replicated before retaining the feature.

## First-round deliverable

Select one real historical NVDA earnings disclosure, record the target fiscal quarter, information cutoff, and material list. Prefer the [NVIDIA quarterly results page](https://investor.nvidia.com/financial-info/quarterly-results/default.aspx) and [SEC EDGAR](https://www.sec.gov/about/developer-resources) for the earnings release, applicable 8-K exhibits, and the previous comparable guidance. Use only versions public by the cutoff, retaining official links, document dates, and section or table locations.

| Deliverable | Content |
| --- | --- |
| A: current-format JSON | Provide the titles, filing metadata, links, and source statuses available at the time of the historical case under the current report structure. State whether the case is reconstructed or archived; mark unavailable historical quote or collection state as unknown. |
| B: enhanced JSON | Keep A's company, disclosure window, quote, and source status. Add the current and historical evidence listed below. Mark older disclosures as comparison context so they are not mistaken for new news. |
| Shared prompt | Use the same copyable Chinese question for both groups; see the next section. |
| Verification worksheet | Before seeing the answers, record key facts, acceptable comparisons, and unknowns from the original documents. Keep it for the evaluator so answers are not embedded in the prompt. |

| What B must express | Minimum information |
| --- | --- |
| Source of a fact | Unique evidence ID, disclosing entity, original URL, document identifier, publication time or date, short source excerpt, and section or table row. If only a title is available, state the reading scope. |
| Whether two records are comparable | Metric, target fiscal quarter, currency, unit, accounting basis, actual or guidance value, range or original wording. Keep current and earlier evidence IDs and the reason for comparison; record why a pair cannot be made. |
| When it was knowable and what is missing | Execution cutoff, time precision, covered and missing materials. Distinguish first disclosure, revision, first system discovery, and first user delivery; mark fields that cannot be reconstructed as unknown. |

Example: the current release contains actual second-quarter revenue and first guidance for the third quarter, while an earlier release gave second-quarter guidance. Compare actual second-quarter revenue with the original second-quarter guidance; list first third-quarter guidance separately. Without an earlier value for the same target quarter, do not call the change an “increase”. Without consensus data, do not claim that the result beat expectations. If the IR release and SEC exhibit contain the same content, associate them with one event.

## User test procedure

Use the same ChatGPT model in two new conversations, uploading A and B separately. Disable browsing in both conversations, use identical settings and the same prompt below, and upload only that group's attachments. Record the model name and the two unedited answers. Compare each answer with the worksheet and official source text.

> 请仅依据附件，用中文告诉我本次披露最值得关注的变化。列出本次与此前可比的指标、数值、单位和财季，给出附件中可用的原文定位或链接。说明哪些是公司披露的事实，哪些是你对影响的推断。指出还缺什么证据、下一次看什么能验证。缺少原文或可比数据时请明确写出。请勿给出买卖建议。

## Retention decision

Record “question, A answer, B answer, source location, verdict” for each item. Check that key changes are not omitted, numbers, units, and fiscal quarters are correct, citations locate the supporting source, and insufficient evidence does not produce an unsupported directional conclusion. Optionally record how many file openings are needed to verify each conclusion; this shows whether B saves time even when both answers are correct.

- **Continue validation:** B adds a material, verifiable change, avoids a substantive A error, or makes an equally accurate answer materially easier to verify. Retest with cases such as maintained guidance, first guidance for a new quarter, and a missing prior comparable value.
- **Retest after adjustment:** B introduces a mismatched quarter, misquotes a number, or treats a company statement as independent corroboration. Locate the field, pairing rule, or prompt wording and retest the same case.
- **Stop expanding:** if repeated tests show no stable benefit, keep only fields proven to improve verification. To test prompts separately, freeze the JSON and compare prompt versions afterward.

## Future candidates and boundaries

Use experiment errors to prioritize extensions. Candidates include using [SEC Company Facts](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) to check historical actuals, adding [Siemens statutory ad-hoc disclosures](https://www.siemens.com/de-de/company/investor-relations/ad-hoc-releases/) to the German morning brief, and carrying already-read BIS summaries, document IDs, and applicability into JSON while preserving publication-date precision. Verify collection method, terms of use, and coverage separately before adding a source.

The experiment runs locally, with the user uploading attachments manually. The branch is `feature/nvda-evidence-pilot`; if integration is later approved, the PR target is `dev`. Incremental AWS cost is zero; no paid model API, live-market subscription, or real email is required. Record actual benefits and trade-offs after the user returns the A/B answers.
