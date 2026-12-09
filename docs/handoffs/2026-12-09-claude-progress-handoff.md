# Clever-Trade 进度交接（Claude，2026-12-09）

> 本文是 Claude 在 2026-12-09、PR #4 合并到 `dev` 后的状态快照，不是实时状态页。开始新任务前须先读 `AGENTS.md`，检查当前分支、工作区、远端 `dev`、开放的 PR 和相关文档。任何尚未合并的分支都不算已交付功能。

## 1. 资料与协作边界

- [项目启动记录](2026-12-09-codex-project-kickoff.md)：最初的需求、方案和边界。其中的“当前状态”已过时。
- [Codex 进度交接](2026-12-09-codex-progress-handoff.md)：PR #1、#2（本地 MVP、交易日历）合并后的快照。其中“Claude 的 worktree 位于 `/home/shaoxiang/projects/Clever-Trade-claude`”已过时，见下文。
- [Claude 架构评审](../reviews/2026-12-09-architecture-review.md)：评审建议和**决策表（第 4 节）**。决策表是各项决定的权威记录；用户确认或否决一项后，请更新该表。
- `AGENTS.md` 是所有代理共同遵守的审批、分支、逐步提交和数据质量规则；本文不替代它。

**协作状态（2026-12-09 结束时）**：用户告知 Codex 已停止工作。应用户要求，Claude 删除了自己的 worktree，主目录 `/home/shaoxiang/projects/Clever-Trade` 现在是唯一的工作目录，位于 `dev`。如果将来两个代理再次并行，建议每个代理用独立的 `git worktree`，按模块分工，并在修改 `models.py`、`reporting.py`、`__main__.py` 这些共享文件前，先 rebase 或 merge 最新的 `dev`。

## 2. 本次合并到 `dev` 的内容

| PR | 状态 | 内容 |
| --- | --- | --- |
| [#3](https://github.com/Shaoxiang2021/Clever-Trade/pull/3) Codex 交接更新 | 经用户同意，由 Claude 用普通 merge 合并 | 旧 handoff 改名为 kickoff，新增 Codex 进度交接，评审决策表 R7（CDK）、R9 |
| [#4](https://github.com/Shaoxiang2021/Clever-Trade/pull/4) 多股票汇总简报 + 官方来源 | 经用户同意，由 Claude 用普通 merge 合并；合并提交 `3c2a69e` | 见下表 |

PR #4 的分步提交（未 squash，可单独追溯或回退）：

| 提交 | 内容 |
| --- | --- |
| `587aed8` | `NewsItem` 增加 `category`、`subject`、`tags` 和证据状态 `official_publication` |
| `929ba23` | SEC EDGAR 采集器：表单白名单、8-K 事项编号的中文翻译、SEC 原文链接 |
| `ece1dd5` | Federal Register BIS 采集器：全部列出，关键词命中标为“可能相关” |
| `2f84195` | `config/watchlist.toml` 与严格校验、CIK 联网核对函数 |
| `078a635` | 通用 RSS/Atom 采集器；行情代码、监管机构、关键词参数化 |
| `9cb4a7f` | 合入 `dev`（PR #2 日历），无冲突 |
| `e9c6497` | `lookback = "auto"` 回看窗口 |
| `b9bfde0` | 多股票汇总报告与 CLI（`--config`、`--mode check-config`） |
| `78b6e05` | README 与决策表 R2、R10–R14 |
| `00977cd` | 本地 `.env` 读取与 `.env.example` 模板 |
| `e994819` | 合入 `dev`（PR #3），解决决策表冲突：R7/R9 用 Codex 的版本，R10–R14 保留 |

**合并后的整理**：已删除全部已合并的 feature 分支（`feature/local-report-mvp`、`feature/market-session-calendar`、`feature/codex-handoff-refresh`、`feature/news-sources`），本地和远程都删了，删除前逐个确认已合并进 `dev`。远端现在只剩 `main` 和 `dev`。`main` 仍在 `548ede1`（只有治理文档），尚未有 `dev` → `main` 的合并。

**验证**：合并前在主目录 `.venv` 中运行 `.venv/bin/python -m unittest discover -s tests`，70 个离线测试全部通过。GitHub 上没有配置 CI 检查。联网 smoke test 在本地显式执行（见第 3 节）。这些是当时的结果，不代表之后的提交也已测试。

## 3. 当前实际能力

只读、本地、手动运行；不下单、不发邮件、不在 AWS 上运行。

```bash
.venv/bin/python -m clever_trade --mode check-config   # 校验配置；有 SEC_USER_AGENT 时联网核对 CIK
.venv/bin/python -m clever_trade --mode live           # 生成汇总简报到 reports/（Git 忽略）
.venv/bin/python -m clever_trade --mode demo           # 虚构数据，不联网
.venv/bin/python -m clever_trade --mode plan           # 三个时间点的计划（Codex 实现）
```

- **关注清单**：`config/watchlist.toml`，目前是 NVDA、TSLA、AAPL、ANT（Anthropic，2026-11 在 Nasdaq 上市）、SIE（Siemens，Xetra），上限 `max_primary = 10`。加股票只改这个文件。
- **每次运行一份汇总报告**：开头是概览表；然后每只股票一节（行情 / 公司官方新闻 / SEC 文件）；最后是共用的“监管动态”；结尾是判断边界和全部来源状态。外部标题会转义 Markdown 特殊字符。
- **来源**：

  | 来源 | 覆盖 | 实测（2026-12-09） |
  | --- | --- | --- |
  | 公司 RSS/Atom | NVDA（NVIDIA Newsroom）、AAPL（Apple Newsroom，Atom，只有更新时间）、SIE（Siemens Press） | 正常；TSLA、ANT 未找到官方 RSS |
  | SEC EDGAR | NVDA、TSLA、AAPL、ANT 的白名单表单 | 30 天内 NVDA 有 9 份，含财报 8-K、NT 10-Q；`acceptanceDateTime` 已核实为 UTC |
  | Federal Register | BIS 全部文件 | 30 天 9 份，“Remote Access to Advanced Semiconductors”“Entity List”被正确标为可能相关 |
  | Twelve Data（可选） | 美股 1 分钟线 | 未测试真实 key；没有 key 时显示“不可用” |

- **新闻窗口**：`lookback = "auto"` 从上一个美股交易日开盘后 30 分钟（即前一交易日最后一次报告的时间）算起，周末和假期自动放宽，上限 168 小时。`--lookback-hours` 可以临时覆盖。
- **本地密钥**：仓库根目录的 `.env`，被 Git 忽略，权限 600。用户已从 `.env.example` 复制并自行填写了 `SEC_USER_AGENT`。程序只在 `live` / `check-config` 时读取，系统环境变量优先，值不会输出到任何地方。**代理不要打开 `.env`，也不要在文档、提交或聊天中记录其中的值。**

## 4. 代码结构与接口（供后续开发）

| 模块 | 职责 |
| --- | --- |
| `clever_trade/config.py` | 加载并校验 `watchlist.toml`（`AppConfig`、`Watch`、`Feed`、`Regulator`）；`verify_sec_ciks()` |
| `clever_trade/sources.py` | `http_get`、`collect_feed()`（RSS/Atom）、`collect_twelve_data_quote(symbol=...)` |
| `clever_trade/filings.py` | `collect_sec_filings(cik, subject)`、表单和 8-K 事项映射、`user_agent_from_env()` |
| `clever_trade/regulatory.py` | `collect_bis_documents(agency, keywords, symbol_keywords)`、`relevance_tags()` |
| `clever_trade/schedule.py` | Codex 的时间点规划；Claude 新增 `auto_lookback_start(now)` |
| `clever_trade/localenv.py` | 本地 `.env` 读取（只用于本地开发） |
| `clever_trade/models.py` | `Report` 是汇总结构：`sections: tuple[SymbolSection, ...]`、`regulatory`、`regulatory_statuses`、`lookback_basis`；`report.sources` 是属性 |
| `clever_trade/reporting.py` | Markdown 渲染与 JSON 证据包 |
| `clever_trade/__main__.py` | CLI；`live_report(lookback_hours=None, checkpoint_code=None, now=None, config=None)` |

约定：
- 所有采集器返回 `(结果, SourceResult)`。失败时 `status` 为 `error` / `unavailable`，报告据此写“无法判断”或“未配置”，绝不写“没有新闻”。
- 结果不完整时（例如 Federal Register 返回的条数少于 `count`），状态标为 `error`，并在 detail 里写明 incomplete。
- 测试默认离线，用虚构的 fixture；联网验证只能显式手动执行。
- 配置中的市场代码用 ISO MIC（`XNAS`/`XNYS`/`XETR`）；`Checkpoint.market` 仍是日历模块原有的 `XETR`/`NASDAQ`，两者尚未统一。

## 5. 用户在本轮确认的决定

详细记录见评审决策表；这里只列要点：

- **R2**：报告重心是新闻、公告和监管信息，行情只作参考。
- **R10**：关注清单由配置驱动，首批 5 只，上限 10 只。
- **R11**：每个时段发一封汇总报告。
- **R12**：同行（peer）公司暂不做，配置里也不预留字段。
- **R13**：`auto` 回看窗口已实现；跨运行去重要等 S3 状态功能。
- **R14**：德国/欧洲法定 Ad-hoc 公告（如 EQS）待调研。
- 本地密钥先用 Git 忽略的 `.env`；上云时如何存放密钥，等部署时再决定。
- 来自 Codex 交接：IaC 用 **AWS CDK**，等功能整体完成后再考虑部署（R7）。

## 6. 已知限制

- 同一条信息会在同一天的多份报告里重复出现，因为还没有跨运行的去重状态。
- SIE 没有免费行情源，也没有法定 Ad-hoc 公告来源，目前只有新闻稿 RSS。
- TSLA、ANT 没有官方 RSS，以 SEC 8-K 为准。
- SEC 和 BIS 只用元数据和标题，不读正文。“可能相关”只是关键词匹配，不代表已确认影响。
- Federal Register 的发布日期只精确到天。
- Twelve Data 免费版每分钟约 8 次请求；关注的美股超过 8 只时，多出的行情请求会被标为失败。
- ANT 上市不到一个月：没有季报历史，Form 3/4 很多。锁定期到期日要以招股书原文为准，尚未核实。
- 仍然没有邮件、后台调度、CDK 或 AWS 部署。

## 7. 下一步候选（均需用户先确认范围）

1. **邮件发送（R5）**：做 dry-run 加 SMTP 适配器；凭证放进本地 `.env`。真实发信需要用户单独批准。
2. **德国本地来源调研（R14）**：EQS Ad-hoc 公告的免费接口和使用条款，SIE 的行情来源。
3. **跨运行去重**：先做本地状态文件，上云后换成 S3。
4. **CDK 部署**：等以上功能完成后再做；需要先估算成本，并经用户批准才能创建资源。
5. **`dev` → `main`**：一组功能在 `dev` 上测好后，经用户批准再开 PR。

## 8. 下一次会话检查清单

```bash
git status --short --branch
git worktree list
git log --oneline -5 origin/dev
gh pr list --state open
.venv/bin/python -m unittest discover -s tests
```

对每个新任务，先用中文提出范围、分支、验证方式和 AWS/费用影响，等用户明确同意后再改动。功能 PR 先进入 `dev`，只有另行批准后才能进入 `main`。不要复制或记录 `.env`、聊天中出现过的邮箱或任何凭据。
