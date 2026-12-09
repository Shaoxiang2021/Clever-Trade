"""Conservative Chinese report rendering; no trade signals or fabricated analysis."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
import json
from zoneinfo import ZoneInfo

from clever_trade.models import Report
from clever_trade.schedule import CHECKPOINT_LABELS


BERLIN = ZoneInfo("Europe/Berlin")


def _when(value: datetime) -> str:
    return value.astimezone(BERLIN).strftime("%Y-%m-%d %H:%M:%S %Z")


def render_markdown(report: Report) -> str:
    lines = [f"# {report.symbol} 本地信息简报"]
    if report.demo:
        lines += ["", "⚠️ 演示数据：以下价格和新闻均为虚构测试样本，绝不可用于交易。"]
    lines += [
        "", f"运行开始时间（采集前取时）：{_when(report.generated_at)}",
        f"新闻窗口：{_when(report.lookback_start)} 至 {_when(report.generated_at)}",
    ]
    if report.checkpoint is None:
        lines.append("采集时间点：手动运行；未标记为三个预设时间点之一。")
    else:
        checkpoint = report.checkpoint
        early_close = "；当日提前收盘" if checkpoint.early_close else ""
        lines += [
            f"采集时间点：{CHECKPOINT_LABELS[checkpoint.code]}；计划 {_when(checkpoint.scheduled_at)}；实际启动 {_when(report.generated_at)}{early_close}",
            f"交易日历：{checkpoint.market} {checkpoint.session_date.isoformat()}；开盘 {_when(checkpoint.session_open)}；收盘 {_when(checkpoint.session_close)}；参考 {checkpoint.calendar_source}",
        ]
        if checkpoint.code == "us_before_open":
            lines.append("美股开盘前：免费分钟行情可能没有盘前数据；缺失不代表没有交易。")
    lines += ["", "## 行情与成交量"]
    if report.quote is None:
        lines.append("当前可用分钟行情：不可用。不要把上一交易日价格当作当前报价。")
    else:
        quote = report.quote
        lines += [
            f"价格：{quote.price} {quote.currency}（{quote.source} 的分钟线收盘价，并非可成交报价）",
            f"标的/场所：{quote.symbol}；{quote.venue}；时段：{quote.session}",
            f"数据分钟起点：{_when(quote.bar_start)}；采集时间：{_when(quote.fetched_at)}",
            f"成交量：{quote.volume if quote.volume is not None else '不可用'}；区间：{quote.volume_interval}；覆盖：{quote.volume_scope}",
            f"数据说明：{'；'.join(quote.quality_flags) if quote.quality_flags else '无额外标记'}",
            f"行情来源：{quote.source_url}",
        ]
    lines += ["", "## 新增官方新闻线索"]
    if report.news:
        for item in report.news:
            lines += [
                f"- {item.title}（{_when(item.published_at)}，{item.publisher}）",
                f"  来源：{item.url}",
            ]
        lines.append("以上仅是发布方标题与发布时间；外部标题视为不可信文本，未核验全文或独立证据，不自动判定利好/利空。")
    elif any(source.source == "NVIDIA Newsroom RSS" and source.status == "ok" for source in report.sources):
        lines.append("本轮成功检查 NVIDIA 官方新闻源；设定时间窗口内未发现新条目。")
    else:
        lines.append("官方新闻源未成功检查，无法判断是否有新增新闻。")
    lines += [
        "", "## 市场影响与判断边界",
        "本版尚未接入欧洲市场、美国指数/同行及 SEC 原始文件，不能判断这些因素对股价的影响。",
        "未提供利好/利空评分或当日涨跌预测；新闻标题和局部成交量不足以构成交易信号。",
        "", "## 数据源状态",
    ]
    for source in report.sources:
        lines.append(f"- {source.source}：{source.status}；{source.detail}；检查时间 {_when(source.checked_at)}")
    lines += ["", "仅供个人研究；由用户自行核查并决定交易，不构成投资建议。", ""]
    return "\n".join(lines)


def render_evidence_json(report: Report) -> str:
    def encode(value: object) -> str:
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        raise TypeError(f"cannot serialize {type(value).__name__}")
    return json.dumps(asdict(report), default=encode, ensure_ascii=False, indent=2) + "\n"
