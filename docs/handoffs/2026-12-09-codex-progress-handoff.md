# Clever-Trade 进度交接（Codex，2026-12-09）

> 本文是 Codex 在 2026-12-09、PR #2 合并后的状态快照，不是实时状态页。Claude 也在并行开发；开始新任务前须先读 `AGENTS.md`，检查当前分支、工作区、远端 `dev`、开放的 PR 和相关文档。任何尚未合并的分支都不算已交付功能。

## 1. 资料与协作边界

- [项目启动记录](2026-12-09-codex-project-kickoff.md)保留最初的需求、方案和当时状态；其中“尚无应用代码”等表述已经过时，不应当作当前事实。
- [Claude 架构评审](../reviews/2026-12-09-architecture-review.md)包含建议和评审时的状态快照。建议不等于已获用户确认的决定；决策以用户后续明确答复为准。
- `AGENTS.md` 是 Codex、Claude 和其他代理共同遵守的审批、分支、逐步提交及数据质量规则；`CLAUDE.md` 对 Claude 补充提醒。本文不替代这些规则。
- 两位代理在同时工作。检查时，本仓库 worktree 位于 `feature/codex-handoff-refresh`，另一个 worktree `/home/shaoxiang/projects/Clever-Trade-claude` 位于 `feature/news-sources`。这是观察到的并行工作状态，不代表 Claude 的功能已完成、已测试或已合并。不要切换、清理或提交对方的工作区；新任务应从最新 `dev` 建独立分支，并在修改共享文件前重新检查其状态。

## 2. 已合并到 `dev` 的内容

| PR | 状态与提交 | 实际能力 |
| --- | --- | --- |
| [#1](https://github.com/Shaoxiang2021/Clever-Trade/pull/1) 本地简报 MVP | 已合并到 `dev`；`cd66e4b`、`5b0917e`、`33f5c1b` | 只读的 NVDA 本地原型：带来源的记录、NVIDIA 官方 RSS 标题、可选 Twelve Data 分钟线、中文 Markdown 简报和 JSON 证据包；失败或数据陈旧时显式标注。 |
| [#2](https://github.com/Shaoxiang2021/Clever-Trade/pull/2) 交易日历 | 已合并到 `dev`；`29bb59d`、`68cfe80`、`a9db5f3`、`682d285`、`19f6872` | 基于 `exchange-calendars==4.13.4` 规划 Xetra 开盘后 30 分钟、美股开盘前 30 分钟和开盘后 30 分钟；处理两地夏令时、独立休市与提前收盘；支持 `--mode plan` 和在计划时间 ±5 分钟内手动 `live --checkpoint`。 |

PR #2 用普通 merge 合并，保留分步提交；合并提交为 `39bdd16`。本次交接开始时，`origin/dev` 指向该提交，`main` 仍在 `548ede1`，没有 `dev` → `main` 的发布合并。PR #2 合并前运行 `.venv/bin/python -m unittest discover -s tests -v`，26 项离线测试通过；GitHub 当时没有为该分支报告 CI 检查。以上均是当时的验证结果，不代表未来提交也已测试。

## 3. 尚未完成与数据限制

- 目前仍是本地、手动运行的原型：没有后台调度、邮件发送、去重持久化、CDK 模板或 AWS 部署，也没有自动交易。用户只会人工在 Scalable Capital 操作。
- 免费 Twelve Data 美股分钟行情只覆盖部分交易场所，分钟成交量不是美股全市场成交量，也不是可成交报价；无密钥、缺失或过时的数据须写为不可用/不新鲜。不要将新闻标题当作已核实的事实或自动给出涨跌预测。
- 尚未实现德国交易场所的 NVDA 报价、欧洲/美国市场联动分析、完整的官方公告及监管信息核查，也没有达到示例中那种综合新闻判断能力。Claude 的新闻来源分支仍须以其实际 PR、测试和合并状态为准。
- 交易日历已按用户确认采用社区库，休市时显示休市并跳过该市场时间点。日历仍可能与临时停市或交易所最新公告不一致，须保留日历来源与时间标签。
- 用户希望后续使用 AWS CDK，并等整体功能准备好后再考虑部署；Claude 评审中的 SAM 是建议，不应视作已被用户采纳。AWS 月预算目标为 €10 以内。任何真实 AWS 创建/部署、密钥配置或发信都需要单独获批并重新估算成本。此交接未检查 AWS 当前账号、资源或账单，也未创建云资源。

## 4. 当前文档任务与下一次会话

本文在 `feature/codex-handoff-refresh` 分支编写，目标是向 `dev` 提交 PR；在 PR 实际合并前，它不属于 `dev` 的正式状态。首次提交 `dff0be6` 将旧 handoff 改名为 `2026-12-09-codex-project-kickoff.md` 并修复引用；本次进度交接及入口更新单独提交。不要据此推断 PR 已合并。

下一次会话应先运行 `git status --short --branch`、`git worktree list`、`git log --oneline -5 origin/dev`，并检查开放 PR 与最新用户确认。对每个新功能，先用中文提出范围、分支、验证和 AWS/费用影响，等用户明确同意后才开始改动；功能 PR 先进入 `dev`，只有另行批准后才能进入 `main`。不要复制或记录聊天中出现过的 API 密钥、邮箱凭据或 AWS 凭据。
