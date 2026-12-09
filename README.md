# Clever-Trade（本地原型）

这是只读的个人股票信息原型，不连接券商、不下单、不发邮件、不在 AWS 运行。当前仅支持 NVDA：读取 NVIDIA Newsroom 官方 RSS 标题，并可选读取 Twelve Data 的 1 分钟行情；输出中文 Markdown 简报和 JSON 证据包。没有模型判断、欧洲/美国市场联动分析或当天涨跌预测。

## 本地运行

需要 Python 3.12+，不需要安装第三方 Python 包。从仓库根目录执行：

```bash
python3 -m unittest discover -s tests -v
python3 -m clever_trade --mode demo
python3 -m clever_trade --mode live
```

`demo` 不联网，所有数据都是虚构测试样本，**不可用于交易**。`live` 访问 NVIDIA 官方 RSS；若没有行情 key，报告仍会生成，并明确标记行情不可用。输出保存在被 Git 忽略的 `reports/`，每次运行创建新的 `.md` 和 `.json` 文件，不覆盖旧报告。可用 `--lookback-hours 72` 改变新闻窗口（允许 1–168 小时），或用 `--output-dir` 改变输出目录。

## 可选：免费分钟行情

如需测试盘中行情，自己在 [Twelve Data](https://twelvedata.com/pricing) 注册免费 Basic 账户，把 API key 仅放在本地终端环境变量，**不要发到聊天、写进仓库或放进报告**：

```bash
read -rsp 'Twelve Data API key: ' TWELVE_DATA_API_KEY
export TWELVE_DATA_API_KEY
python3 -m clever_trade --mode live
```

免费 Basic 账户有使用额度和权限限制，可能不包含盘前/盘后行情。此原型只读取最新 1 分钟线；超过 20 分钟的数据不显示为当前行情。其免费美国盘中数据仅覆盖部分无需额外交易所许可的场所，据供应商说明约占美国总成交量的 5%，因此报告中的分钟成交量**不是美股全市场成交量**，价格也不是可成交报价。使用前请核对 [Twelve Data 的覆盖说明](https://support.twelvedata.com/en/articles/9935903-us-stock-market-data)和账户条款。

新闻来自 [NVIDIA 官方 RSS](https://investor.nvidia.com/investor-resources/rss/default.aspx)。程序只展示标题、发布时间和来源链接；不自动确认正文中的事实，也不会把标题判为利好或利空。若来源失败，报告会写“无法判断”，不会写成“没有新闻”。

本版没有定时调度、交易所日历、去重状态、邮件、CDK 或 AWS 部署；这些需要后续 feature 分别实现与验收。任何报告均不构成投资建议。
