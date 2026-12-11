# Clever-Trade（本地原型）

这是只读的个人股票信息原型，不连接券商、不下单、不在 AWS 运行；只有在明确加 `--send` 时才会发送邮件。关注哪些股票由 `config/watchlist.toml` 决定（当前：NVDA、TSLA、AAPL、ANT、SPCX、SIE）。每次运行生成**一份汇总**的中文 Markdown 简报和 JSON 证据包，内容来自：公司官方新闻 RSS/Atom、SEC EDGAR 文件元数据、Federal Register 上的 BIS（出口管制）文件，以及可选的 Twelve Data 1 分钟行情。没有模型判断、欧洲/美国市场联动分析或当天涨跌预测。

## 本地运行

开发和检查分开：
- **开发**：本机的 `.venv`，只用来手动运行简报、发测试邮件，以及编辑器的自动补全。它只装 `requirements.txt` 里的依赖，随时可以删掉重建。
- **检查**：`scripts/check.sh` 在固定版本的容器里运行全部测试和安全检查，GitHub CI 运行的就是这个脚本。它不使用 `.venv`，也看不到 `.env`、`data/` 和 `reports/`。只需要安装 Docker。

```bash
# 开发环境（需要 Python 3.12 和 uv：sudo snap install astral-uv --classic）
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python -m clever_trade --mode demo
.venv/bin/python -m clever_trade --mode live

# 检查（和 CI 完全相同）
scripts/check.sh            # 全部，约 1–2 分钟
scripts/check.sh test       # 只跑测试；另有 python、node、secrets、image
```

`.venv` 出问题时直接重建：`rm -rf .venv`，然后重新运行上面两条 uv 命令。检查用到的镜像和缓存可以用 `docker image prune` 和 `docker volume rm clever-trade-pip-cache clever-trade-npm-cache clever-trade-trivy-cache` 清理。

`demo` 不联网，所有数据都是虚构测试样本，**不可用于交易**。`live` 按配置访问各官方来源；某个来源未配置、缺少 key 或访问失败时，报告仍会生成，并分别写明“未配置”“不可用”或“无法判断”，不会写成“没有新闻”。输出保存在被 Git 忽略的 `reports/`，每次运行创建新的 `.md` 和 `.json` 文件，不覆盖旧报告。用 `--output-dir` 改变输出目录，用 `--config` 指定其他配置文件。

## 关注清单配置

`config/watchlist.toml` 只写公开信息（股票代码、SEC CIK、官方 feed 地址、关键词），**不要放任何密钥、账号或持仓**。文件内有逐项注释。加载时会严格校验：未知字段、重复的代码或 CIK、不支持的市场代码、非 https 或没有限定路径前缀的 feed、超过 `max_primary`（当前 10）的条目，都会直接报错。

```bash
.venv/bin/python -m clever_trade --mode check-config
```

`check-config` 打印配置摘要；设置了 `SEC_USER_AGENT` 时，还会用 SEC 官方的代码对照表核对每个 CIK。

新闻窗口默认 `lookback = "auto"`：从**上一个美股交易日开盘后 30 分钟**（即前一交易日最后一次报告的时间）到现在。连续交易日之间没有空档，周末和假期自动放宽，最长 168 小时。临时可用 `--lookback-hours 72` 覆盖（1–168）。

## 本地密钥：`.env`

本地开发时，所有密钥和联系人都放在仓库根目录的 `.env` 里。该文件已被 Git 忽略，**不要提交，也不要贴到聊天里**：

```bash
cp .env.example .env
chmod 600 .env
# 用编辑器填写 SEC_USER_AGENT 和（可选）TWELVE_DATA_API_KEY
```

`live` 和 `check-config` 启动时会自动读取 `.env`：系统中已设置的同名环境变量优先；值为空的行会被忽略；任何值都不会被打印或写进报告。这只是本地开发方案；上云后改用 AWS 的密钥存储（如 SSM Parameter Store），届时另行设计。

## 邮件

报告可以作为邮件发送：标题汇总公告、SEC 文件和可能相关监管文件的条数，以及是否有来源失败；正文是 HTML 加纯文本，附件是 JSON 证据包。正文末尾附有一段“交给 ChatGPT 分析”的说明：把 JSON 附件上传到 ChatGPT 并粘贴这段说明，就能让它读原文并区分事实与推断。默认**不发送**。

```bash
.venv/bin/python -m clever_trade --mode live --email-dry-run   # 只生成 reports/*.eml 预览，可用邮件客户端打开
.venv/bin/python -m clever_trade --mode demo --send            # 发送一封虚构的演示邮件，用于测试
.venv/bin/python -m clever_trade --mode live --send            # 发送真实简报
```

`--send` 需要在 `.env` 里填写 `SMTP_USER`、`SMTP_APP_PASSWORD`、`MAIL_TO`（见 `.env.example`）。Gmail 要先开启两步验证，再生成“应用专用密码”，**不要使用登录密码**。邮件只发给 `MAIL_TO`。每份报告发送成功后会写一个 `reports/*.sent` 标记，同一份报告不会重复发送。“Email sent” 只表示 SMTP 服务器已接受；是否进了收件箱，或者被分到垃圾邮件，需要你在邮箱里确认。发送失败时退出码为 3。

## 去重：已经发过的条目

同一天的几封简报回看窗口有重叠。为了不让同一份文件反复“当作新消息”出现，程序会记住**已经通过邮件发送过的条目**（按原文链接识别）：

- 记录保存在 `data/state/seen.json`（Git 忽略），超过 30 天的记录自动清理。可用 `--state-file` 指定其他位置。
- 只有 `live --send` **发送成功**后才写入记录。普通 `live`、`--email-dry-run`、`demo` 和发送失败都不会写入，所以预览不会让正式邮件里的条目变成“已报告”。
- 报告里不删除任何条目：每节先列新条目，此前已报告的折叠在后面，并注明首次报告时间。概览表显示“N 条（新 X）”，**邮件标题只统计新条目**。
- 记录文件损坏或无法读取时，本次全部按新条目处理并照常发送，报告开头会注明“去重记录无法读取”；下一次成功发送会写回一个正常的记录文件。

## 数据来源

| 来源 | 内容 | 说明 |
| --- | --- | --- |
| 公司官方 RSS/Atom | 新闻稿标题、时间、链接 | 只接受配置中 `link_prefix` 下的链接。Apple 的 Atom 只有更新时间，报告会注明首次发布可能更早。TSLA、ANT 在 2026-12-09 未找到可用的官方 RSS，以 SEC 8-K 为准 |
| [SEC EDGAR](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) | 白名单内的表单：8-K、10-Q、10-K、NT 10-Q/10-K、3、4、144、S-3、424B*、13D/13G | 只用元数据，不读正文。8-K 事项编号按固定表翻译成中文（如 2.02 财报、5.02 高管变动） |
| [Federal Register](https://www.federalregister.gov/developers/documentation/api/v1) | BIS 发布的全部文件 | 按发布日期（仅精确到日）。区分正式规则、拟议规则和通知；不删除任何文件，只把命中关键词或提及关注公司的标为“⚑ 可能相关” |
| Twelve Data（可选） | 最新成交、昨收、开盘、日内和 52 周区间；大盘与板块 ETF | 见下文；SIE 没有免费德国行情源 |

SEC 要求请求头声明联系人，填在下一节的本地 `.env` 里即可；未设置时 SEC 部分会标为“不可用”。该值只用于 HTTP 请求头，不会写入报告、证据包或来源状态。SEC 的访问频率上限是每秒 10 次，本程序每次运行每家公司只请求一次。

SIE（西门子）的普通新闻稿从 RSS 采集。法定 Ad-hoc 披露在报告中标为待人工核查，并附官方入口。本地核验确认西门子页面使用 EQS 数据，但尚未核实该来源允许自动采集后交给 AI 分析。[西门子法定披露](https://www.siemens.com/de-de/company/investor-relations/ad-hoc-releases/) · [西门子使用条款](https://www.siemens.com/de-de/terms-of-use/) · [EQS News 使用条款入口](https://www.eqs-news.com/termsandconditions/)

## 三个本地采集时间点

目前只计算计划时间、支持你在对应时间手动运行；**不会在后台自动触发**。德国基准是 Xetra 常规交易 09:00 开盘，不代表 Scalable 实际路由的交易场所或 Xetra 的扩展零售时段。美股基准是 Nasdaq 常规交易 09:30 美东时间。计划会按两地夏令时、休市和提前收盘日期换算到德国时间；休市时显示“休市”并跳过该市场的时间点。

```bash
.venv/bin/python -m clever_trade --mode plan
.venv/bin/python -m clever_trade --mode plan --date 2026-03-16
.venv/bin/python -m clever_trade --mode plan --date 2026-11-26
```

三个时间点的代码分别是 `xetra_after_open`（德国开盘后 30 分钟）、`us_before_open`（美股开盘前 30 分钟）和 `us_after_open`（美股开盘后 30 分钟）。在计划时间前后 5 分钟内，可以这样手动采集并给报告打标记：

```bash
.venv/bin/python -m clever_trade --mode live --checkpoint us_before_open
```

超出窗口或该市场休市时，命令会在联网前拒绝打标，不会把任意时间的运行伪装成预定采集。报告和 JSON 证据包同时记录计划时间、实际运行开始时间和日历来源；当前尚未单独记录请求完成时间。未指定 `--checkpoint` 的 `live` 仍可随时手动运行，但报告会注明它不是预设时间点。Nasdaq 日历在所用库中映射到 XNYS 的美国股票常规交易日历；临时停市、日历修订和交易所特别安排，仍须以 [Nasdaq 官方日历](https://www.nasdaq.com/market-activity/stock-market-holiday-schedule)及 [Deutsche Börse 官方日历](https://cashmarket.deutsche-boerse.com/cash-en/trading/trading-calendar-and-trading-hours)的最新公告为准。

## 云部署（AWS）

可以部署到 AWS，每天三个时间点自动发简报，并且每 5 分钟检查关注股票的 SEC 8-K 和 Form 4，有新文件才发一封短邮件。架构是 Lambda 容器加 EventBridge Scheduler，预计每月 €0.1–0.5。设计见 [docs/plans/2026-12-11-cloud-deployment-plan.md](docs/plans/2026-12-11-cloud-deployment-plan.md)，操作步骤见 [docs/deployment.md](docs/deployment.md)，安全检查见 [docs/security.md](docs/security.md)。

本地也可以预览 SEC 即时提醒（默认只生成 .eml 预览，不发信）：

```bash
.venv/bin/python -m clever_trade.alerts --output-dir reports
```

## 可选：行情与价格背景

如需行情，自己在 [Twelve Data](https://twelvedata.com/pricing) 注册免费 Basic 账户，把 API key 填进本地 `.env` 的 `TWELVE_DATA_API_KEY`，**不要发到聊天、写进仓库或放进报告**。

每只股票显示：最新价、**较昨收涨跌幅**、**开盘跳空**（开盘价相对昨收）、日内区间和 52 周区间。涨跌幅和跳空由程序用昨收自己计算，不直接用供应商给的百分比。

**大盘与板块**：`config/watchlist.toml` 的 `[market]` 列出作为参照的 ETF（默认 QQQ 纳指 100、SPY 标普 500、SMH 半导体），每只股票可以用 `benchmark` 指定对比哪一个（默认 NVDA 对比 SMH，TSLA、AAPL、ANT 对比 QQQ）。报告里的“**相对基准**”= 个股较昨收涨跌幅 − 基准较昨收涨跌幅，单位是百分点。只有两者都有行情、并且交易状态相同（都在交易或都已收盘）时才计算，否则写“不可比”。它只是参考，不构成交易信号。

限制：
- 免费版**没有盘前和盘后数据**。“美股开盘前”那封显示的是上一交易日收盘；“开盘跳空”要到开盘后才有意义。
- 美股收盘时，行情明确标为“上一交易时段的数据，非实时”。交易时段内超过 20 分钟没有更新，会标为不新鲜。
- 免费美国数据只覆盖部分无需额外交易所许可的场所（据供应商说明约占美国总成交量的 5%）。所以成交量**不是全市场成交量**，也**不能**和平均成交量比较，程序不计算相对成交量；价格也不是可成交报价。使用前请核对 [Twelve Data 的覆盖说明](https://support.twelvedata.com/en/articles/9935903-us-stock-market-data)和账户条款。

免费 Basic 账户每分钟 8 次请求。每次运行的请求数 = 有 `quote_symbol` 的股票数 + `[market]` 里的 ETF 数（当前 4 + 3 = 7）。超过 8 时，加载配置就会报错，不会等到运行时才失败。

程序只展示标题、文件类型、发布时间和来源链接；外部标题按不可信文本处理（转义 Markdown），不自动确认正文中的事实，也不会判为利好或利空。

本版没有自动定时调度、IaC 或 AWS 部署；这些需要后续 feature 分别实现与验收。任何报告均不构成投资建议。
