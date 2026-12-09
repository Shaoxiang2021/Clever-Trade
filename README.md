# Clever-Trade（本地原型）

这是只读的个人股票信息原型，不连接券商、不下单、不发邮件、不在 AWS 运行。当前仅支持 NVDA：读取 NVIDIA Newsroom 官方 RSS 标题，并可选读取 Twelve Data 的 1 分钟行情；输出中文 Markdown 简报和 JSON 证据包。没有模型判断、欧洲/美国市场联动分析或当天涨跌预测。

## 本地运行

需要 Python 3.12+。交易日历使用免费、Apache-2.0 许可的 `exchange-calendars`；从仓库根目录创建虚拟环境并安装依赖：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m clever_trade --mode demo
.venv/bin/python -m clever_trade --mode live
```

若 Ubuntu/WSL 提示缺少 `ensurepip`，需要先安装系统的 `python3.12-venv` 包；也可以用 `uv venv .venv` 和 `uv pip install --python .venv/bin/python -r requirements.txt`。本项目的 `.venv/` 已被 Git 忽略。

`demo` 不联网，所有数据都是虚构测试样本，**不可用于交易**。`live` 访问 NVIDIA 官方 RSS；若没有行情 key，报告仍会生成，并明确标记行情不可用。输出保存在被 Git 忽略的 `reports/`，每次运行创建新的 `.md` 和 `.json` 文件，不覆盖旧报告。可用 `--lookback-hours 72` 改变新闻窗口（允许 1–168 小时），或用 `--output-dir` 改变输出目录。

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

## 可选：免费分钟行情

如需测试盘中行情，自己在 [Twelve Data](https://twelvedata.com/pricing) 注册免费 Basic 账户，把 API key 仅放在本地终端环境变量，**不要发到聊天、写进仓库或放进报告**：

```bash
read -rsp 'Twelve Data API key: ' TWELVE_DATA_API_KEY
export TWELVE_DATA_API_KEY
.venv/bin/python -m clever_trade --mode live
```

免费 Basic 账户有使用额度和权限限制，可能不包含盘前/盘后行情。此原型只读取最新 1 分钟线；超过 20 分钟的数据不显示为当前行情。其免费美国盘中数据仅覆盖部分无需额外交易所许可的场所，据供应商说明约占美国总成交量的 5%，因此报告中的分钟成交量**不是美股全市场成交量**，价格也不是可成交报价。使用前请核对 [Twelve Data 的覆盖说明](https://support.twelvedata.com/en/articles/9935903-us-stock-market-data)和账户条款。

新闻来自 [NVIDIA 官方 RSS](https://investor.nvidia.com/investor-resources/rss/default.aspx)。程序只展示标题、发布时间和来源链接；不自动确认正文中的事实，也不会把标题判为利好或利空。若来源失败，报告会写“无法判断”，不会写成“没有新闻”。

本版没有自动定时调度、去重状态、邮件、CDK 或 AWS 部署；这些需要后续 feature 分别实现与验收。任何报告均不构成投资建议。
