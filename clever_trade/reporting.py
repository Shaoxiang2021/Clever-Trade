"""Conservative Chinese report rendering; no trade signals or fabricated analysis."""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from decimal import Decimal
import html
import json
import re
from zoneinfo import ZoneInfo

from clever_trade.models import MarketQuote, NewsItem, Quote, Report, SourceResult, SymbolSection
from clever_trade.schedule import CHECKPOINT_LABELS


BERLIN = ZoneInfo("Europe/Berlin")
_MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]()#<>|!~{}])")


CHATGPT_PROMPT = (
    "附件是我关注的股票的官方信息证据包（JSON）。字段说明：",
    "- sections：每只股票一项；releases 是公司新闻稿，filings 是 SEC 文件，quote 是行情",
    "- regulatory：美国商务部 BIS 的出口管制文件；tags 里有 possibly relevant 的是关键词匹配，不代表已确认相关",
    "- previously_reported_at 不为空：之前的简报已经报告过；为空的是新条目",
    "- quote_status、release_statuses、filing_status、regulatory_statuses 里 status 不是 ok：该来源检查失败，不代表没有新闻",
    "- quote：免费数据源的最新成交，只覆盖部分交易所；price 是最新价，previous_close 是昨收，open 是开盘价；session 为 closed 时是上一交易时段的数据；成交量不是全市场成交量，价格不是可成交报价",
    "- market：大盘与板块 ETF 的行情；每只股票的 benchmark 指明它对比哪一个",
    "- 所有时间都是 UTC，请换算成德国时间",
    "",
    "请按以下格式用中文回答，总长度控制在 500 字左右：",
    "1. 一句话结论：今天最值得我注意的一件事；没有就写“今天没有需要特别注意的新消息”。",
    "2. 新条目（previously_reported_at 为空的）：按重要性（高、中、低）排序。每条写明：发生了什么（原文写明的事实）；可能偏利好还是利空、影响偏短期还是长期（这是你的推断，请标明）。",
    "   - 先打开 url 读原文；打不开时，根据标题和 8-K 事项代码说明含义，并标注“未读原文”，不要猜测原文内容。",
    "   - Form 4：区分 10b5-1 计划内交易和主动买卖；主动买入值得特别指出。",
    "   - 没有新条目就直接写“无新条目”。",
    "3. 价格异动：用 price 和 previous_close 算出个股与其 benchmark 的涨跌差；相差超过 1.5 个百分点、又没有对应的新官方条目时，请联网搜索当天新闻找可能原因，并注明来源；找不到就直接说找不到。",
    "4. 来源问题：列出 status 不是 ok 的来源，提醒我这部分信息不完整。",
    "",
    "不要给出买入或卖出建议，交易由我自己决定；不要编造信息，不确定的地方直接说不确定。",
)
_PROMPT_INTRO = "想让 ChatGPT 深入分析时：下载本邮件附件中的 JSON 证据包，上传到 ChatGPT，并附上下面这段说明。AI 的解读也可能出错，交易前请自行核对原文。"


def _when(value: datetime) -> str:
    return value.astimezone(BERLIN).strftime("%Y-%m-%d %H:%M:%S %Z")


def _md(text: str) -> str:
    """External titles are untrusted: neutralise Markdown/HTML so they render as plain text."""
    return _MARKDOWN_SPECIAL.sub(r"\\\1", " ".join(text.split()))


def _split(items: tuple[NewsItem, ...]) -> tuple[tuple[NewsItem, ...], tuple[NewsItem, ...]]:
    """(new, previously reported) in their original order."""
    return (tuple(item for item in items if item.previously_reported_at is None),
            tuple(item for item in items if item.previously_reported_at is not None))


def _status_note(items: tuple[NewsItem, ...], statuses: tuple[SourceResult, ...], what: str) -> list[str]:
    failed = [status.source for status in statuses if status.status != "ok"]
    new, old = _split(items)
    if not failed:
        if not items:
            return [f"本轮成功检查{what}；窗口内未发现新条目。"]
        if not new:
            return [f"本轮成功检查{what}；没有新条目，此前已报告 {len(old)} 条见下。"]
        return []
    names = "、".join(failed)
    if items:
        return [f"注意：{names} 检查失败或不完整，以上列表可能不全。"]
    if len(failed) == len(statuses):
        return [f"{what}未成功检查（{names}），无法判断是否有新增信息。"]
    return [f"部分来源检查失败（{names}），无法完整判断是否有新增信息。"]


def _item_lines(item: NewsItem) -> list[str]:
    flags = [tag for tag in item.tags if tag.startswith("feed updated time")]
    suffix = "；时间为 feed 更新时间，首次发布可能更早" if flags else ""
    return [f"- {_md(item.title)}（{_news_time(item)}，{item.publisher}{suffix}）", f"  来源：{item.url}"]


def _news_time(item: NewsItem) -> str:
    if item.publication_precision == "date":
        return f"{item.published_at.date().isoformat()}（具体时间未知）"
    prefix = "SEC 接收 " if item.publication_time_kind == "sec_accepted" else ""
    return prefix + _when(item.published_at)


def _old_lines(old: tuple[NewsItem, ...]) -> list[str]:
    if not old:
        return []
    lines = [f"此前已报告 {len(old)} 条（已在之前的邮件中发送过）："]
    for item in old:
        lines += [f"- {_md(item.title)}（首次报告 {_when(item.previously_reported_at)}）", f"  来源：{item.url}"]
    return lines


def _pct(value: Decimal | None) -> str:
    return "不可用" if value is None else f"{value:+.2f}%"


def _num(value: Decimal | None) -> str:
    return "不可用" if value is None else f"{value.quantize(Decimal('0.01'))}"


def _quote_lines(quote: Quote | None, status: SourceResult) -> list[str]:
    if quote is None:
        return [f"当前可用行情：不可用（{status.detail}）。不要把其他来源的旧价格当作当前报价。"]
    state = "美股交易中" if quote.session == "open" else "已收盘：以下为上一交易时段的数据，非实时"
    lines = [
        f"价格：{_num(quote.price)} {quote.currency}，较昨收 {_pct(quote.change_pct)}（{state}）",
        f"昨收 {_num(quote.previous_close)}；开盘 {_num(quote.open)}（开盘跳空 {_pct(quote.gap_pct)}）；"
        f"日内区间 {_num(quote.day_low)}–{_num(quote.day_high)}；52 周区间 {_num(quote.week52_low)}–{_num(quote.week52_high)}",
        f"最后成交：{_when(quote.last_update)}；采集时间：{_when(quote.fetched_at)}；场所：{quote.venue}",
        f"成交量：{quote.volume if quote.volume is not None else '不可用'}（覆盖：{quote.volume_scope}）",
        f"数据说明：{'；'.join(quote.quality_flags) if quote.quality_flags else '无额外标记'}",
        f"行情来源：{quote.source_url}",
    ]
    return lines


def _overview_cell(items: tuple[NewsItem, ...], statuses: tuple[SourceResult, ...], missing: str) -> str:
    if not statuses:
        return missing
    if all(status.status != "ok" for status in statuses):
        return "检查失败"
    partial = "（部分失败）" if any(status.status != "ok" for status in statuses) else ""
    new, old = _split(items)
    fresh = f"（新 {len(new)}）" if old else ""
    return f"{len(items)} 条{fresh}{partial}"


_OVERVIEW_HEADERS = ("代码", "公司", "价格", "较昨收", "相对基准", "公司公告", "SEC 文件")


def _relative(report: Report, section: SymbolSection) -> tuple[Decimal, MarketQuote] | None:
    """Stock change minus benchmark change, in percentage points, when both are comparable."""
    benchmark = next((item for item in report.market if item.symbol == section.benchmark), None)
    if section.quote is None or benchmark is None or benchmark.quote is None:
        return None
    if section.quote.session != benchmark.quote.session:
        return None
    mine, theirs = section.quote.change_pct, benchmark.quote.change_pct
    if mine is None or theirs is None:
        return None
    return mine - theirs, benchmark


def _relative_cell(report: Report, section: SymbolSection) -> str:
    if section.benchmark is None:
        return "未设置"
    found = _relative(report, section)
    if found is None:
        return "不可比"
    difference, benchmark = found
    word = "强" if difference > 0 else "弱" if difference < 0 else "持平"
    return f"{word} {abs(difference):.2f}（{benchmark.symbol}）" if difference else f"持平（{benchmark.symbol}）"


def _relative_line(report: Report, section: SymbolSection) -> str | None:
    if section.benchmark is None:
        return None
    found = _relative(report, section)
    if found is None:
        return f"相对基准 {section.benchmark}：不可比（缺少行情，或两者交易状态不同）。"
    difference, benchmark = found
    if difference == 0:
        verdict = "与基准持平"
    else:
        verdict = f"比{benchmark.name}{'强' if difference > 0 else '弱'} {abs(difference):.2f} 个百分点"
    return (f"相对基准：{verdict}（{section.symbol} {_pct(section.quote.change_pct)}，"
            f"{benchmark.symbol} {_pct(benchmark.quote.change_pct)}）。")


def _with_relative(quote_lines: list[str], relative: str | None) -> list[str]:
    """Place the relative-strength line right after price and previous-close lines."""
    if not relative:
        return quote_lines
    return quote_lines[:2] + [relative] + quote_lines[2:]


def _overview_rows(report: Report) -> list[tuple[str, ...]]:
    rows = []
    for section in report.sections:
        quote = section.quote
        filing_statuses = (section.filing_status,) if section.filing_status else ()
        rows.append((
            section.symbol, section.name,
            f"{_num(quote.price)} {quote.currency}" if quote else "不可用",
            _pct(quote.change_pct) if quote else "不可用",
            _relative_cell(report, section),
            _overview_cell(section.releases, section.release_statuses, "未配置"),
            _overview_cell(section.filings, filing_statuses, "不适用"),
        ))
    return rows


def _market_lines(report: Report) -> list[str]:
    lines = []
    for item in report.market:
        if item.quote is None:
            lines.append(f"{item.name}：不可用（{item.status.detail}）")
        else:
            state = "交易中" if item.quote.session == "open" else "已收盘，上一交易时段数据"
            lines.append(f"{item.name}：{_num(item.quote.price)}，较昨收 {_pct(item.quote.change_pct)}（{state}）")
    return lines


_RELATIVE_NOTE = ("“相对基准”= 个股较昨收涨跌幅 − 基准较昨收涨跌幅（百分点）。明显为负说明个股比板块或大盘弱，"
                  "可能有个股因素，值得对照新闻查看；这只是参考，不构成交易信号。")


def _overview(report: Report) -> list[str]:
    lines = ["| " + " | ".join(_OVERVIEW_HEADERS) + " |", "|" + " --- |" * len(_OVERVIEW_HEADERS)]
    for row in _overview_rows(report):
        lines.append("| " + " | ".join(_md(cell) for cell in row) + " |")
    if report.market:
        lines += ["", "大盘与板块："] + [f"- {_md(line)}" for line in _market_lines(report)] + ["", _RELATIVE_NOTE]
    if report.regulatory_statuses:
        lines += ["", _regulatory_summary(report)]
    return lines


def _regulatory_summary(report: Report) -> str:
    new, _ = _split(report.regulatory)
    relevant = sum("possibly relevant" in item.tags for item in new)
    return f"监管文件：{_overview_cell(report.regulatory, report.regulatory_statuses, '未配置')}，其中新的可能相关 {relevant} 条。"


def _section(section: SymbolSection, relative: str | None = None) -> list[str]:
    lines = ["", f"## {section.symbol} · {_md(section.name)}（主市场 {section.primary_market}）", "", "### 行情与成交量"]
    lines += _with_relative(_quote_lines(section.quote, section.quote_status), relative)
    lines += ["", "### 公司官方新闻"]
    if not section.release_statuses:
        lines.append("未配置可用的官方新闻 RSS；重大事件以 SEC 8-K 等法定披露为准。")
    else:
        new, old = _split(section.releases)
        for item in new:
            lines += _item_lines(item)
        if new:
            lines.append("以上仅是发布方标题与发布时间；未核验全文，不自动判定利好/利空。")
        lines += _status_note(section.releases, section.release_statuses, "官方新闻源")
        lines += _old_lines(old)
    lines += ["", "### SEC 文件"]
    if section.filing_status is None:
        lines.append("该公司不在 SEC 申报；本版尚未接入其所在市场的法定披露来源。")
    else:
        new, old = _split(section.filings)
        for item in new:
            lines += _item_lines(item)
        if new:
            lines.append("列表展示 SEC 文件元数据。已核对的财报节选和覆盖状态见 JSON 附件。")
        lines += _status_note(section.filings, (section.filing_status,), "SEC EDGAR")
        lines += _old_lines(old)
    return lines


def _regulatory(report: Report) -> list[str]:
    if not report.regulatory_statuses:
        return []
    lines = ["", "## 监管动态"]
    new, old = _split(report.regulatory)
    ordered = sorted(new, key=lambda item: "possibly relevant" not in item.tags)
    for item in ordered:
        if "possibly relevant" in item.tags:
            matched = [tag.split(":", 1)[1] for tag in item.tags if tag.startswith("keyword:")]
            mentions = [tag.split(":", 1)[1] for tag in item.tags if tag.startswith("mentions:")]
            reason = "；".join(part for part in (
                f"关键词：{', '.join(matched)}" if matched else "",
                f"提及：{', '.join(mentions)}" if mentions else "",
            ) if part)
            lines.append(f"- ⚑ 可能相关（{reason}）：{_md(item.title)}（发布日期 {item.published_at.date().isoformat()}）")
        else:
            lines.append(f"- {_md(item.title)}（发布日期 {item.published_at.date().isoformat()}）")
        lines.append(f"  来源：{item.url}")
    if new:
        lines.append("“可能相关”只是关键词匹配，不代表已确认影响；正式规则的生效日期和适用范围以原文为准。")
    lines += _status_note(report.regulatory, report.regulatory_statuses, "监管来源")
    lines += _old_lines(old)
    return lines


def render_markdown(report: Report) -> str:
    symbols = "、".join(section.symbol for section in report.sections)
    lines = [f"# 关注清单信息简报（{symbols}）"]
    if report.demo:
        lines += ["", "⚠️ 演示数据：以下价格和新闻均为虚构测试样本，绝不可用于交易。"]
    lines += [
        "", f"运行开始时间（采集前取时）：{_when(report.generated_at)}",
        f"新闻窗口：{_when(report.lookback_start)} 至 {_when(report.generated_at)}（{report.lookback_basis}）",
    ]
    if report.dedup_note:
        lines.append(f"⚠ {report.dedup_note}。")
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
            lines.append("美股开盘前：免费行情不含盘前数据，下面显示的是上一交易日收盘，不代表盘前没有交易。")
    lines += ["", "## 概览"] + _overview(report)
    for section in report.sections:
        lines += _section(section, _relative_line(report, section))
    lines += _regulatory(report)
    lines += [
        "", "## 判断边界",
        "行情和披露各有覆盖范围，具体口径与证据见 JSON 附件。",
        "未提供利好/利空评分或当日涨跌预测；标题、文件类型和局部成交量不足以构成交易信号。",
        "", "## 数据源状态",
    ]
    for source in report.sources:
        link = f" <{source.source_url}>" if source.source_url else ""
        stamp = "" if link else f"；检查时间 {_when(source.checked_at)}"
        lines.append(f"- {source.source}：{source.status}；{source.detail}{stamp}{link}")
    lines += ["", "## 交给 ChatGPT 分析（可选）", _PROMPT_INTRO, "", "```text", *CHATGPT_PROMPT, "```"]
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
    payload = asdict(report)
    news_groups = [payload["regulatory"]]
    for section in payload["sections"]:
        news_groups.extend((section["releases"], section["filings"]))
    for items in news_groups:
        for item in items:
            if item["publication_precision"] == "date":
                item["published_at"] = item["published_at"].date()
    return json.dumps(payload, default=encode, ensure_ascii=False, indent=2) + "\n"


_STYLE = (
    "body{font-family:-apple-system,'Segoe UI','PingFang SC','Microsoft YaHei',sans-serif;"
    "font-size:14px;line-height:1.5;color:#1f2328;max-width:760px}"
    "table{border-collapse:collapse}td,th{border:1px solid #d0d7de;padding:4px 8px;text-align:left}"
    "h1{font-size:20px}h2{font-size:17px;border-bottom:1px solid #d0d7de;margin-top:24px}h3{font-size:15px}"
    ".muted{color:#656d76}.warn{color:#9a6700}.flag{color:#cf222e;font-weight:600}"
)


def _h(text: str) -> str:
    return html.escape(text, quote=True)


def _link(url: str, label: str = "来源") -> str:
    if not url.startswith("https://"):
        return _h(url)
    return f'<a href="{_h(url)}">{_h(label)}</a>'


def _html_items(items: tuple[NewsItem, ...]) -> list[str]:
    if not items:
        return []
    out = ["<ul>"]
    for item in items:
        updated = any(tag.startswith("feed updated time") for tag in item.tags)
        note = "；时间为 feed 更新时间，首次发布可能更早" if updated else ""
        out.append(
            f"<li>{_h(item.title)} <span class=\"muted\">（{_h(_news_time(item))}，"
            f"{_h(item.publisher)}{note}）</span> {_link(item.url)}</li>"
        )
    out.append("</ul>")
    return out


def _html_old(old: tuple[NewsItem, ...]) -> list[str]:
    if not old:
        return []
    out = [f'<p class="muted">此前已报告 {len(old)} 条（已在之前的邮件中发送过）：</p>', '<ul class="muted">']
    for item in old:
        out.append(f"<li>{_h(item.title)}（首次报告 {_h(_when(item.previously_reported_at))}） {_link(item.url)}</li>")
    out.append("</ul>")
    return out


def _html_paragraphs(lines: list[str], css: str = "") -> list[str]:
    attr = f' class="{css}"' if css else ""
    return [f"<p{attr}>{_h(line)}</p>" for line in lines]


def _html_section(section: SymbolSection, relative: str | None = None) -> list[str]:
    out = [f"<h2>{_h(section.symbol)} · {_h(section.name)} <span class=\"muted\">（主市场 {_h(section.primary_market)}）</span></h2>"]
    out.append("<h3>行情与成交量</h3>")
    quote_lines = _with_relative(_quote_lines(section.quote, section.quote_status), relative)
    out += _html_paragraphs([line for line in quote_lines if not line.startswith("行情来源：")])
    if section.quote is not None:
        out.append(f"<p>{_link(section.quote.source_url, '行情来源')}</p>")
    out.append("<h3>公司官方新闻</h3>")
    if not section.release_statuses:
        out += _html_paragraphs(["未配置可用的官方新闻 RSS；重大事件以 SEC 8-K 等法定披露为准。"], "muted")
    else:
        new, old = _split(section.releases)
        out += _html_items(new)
        if new:
            out += _html_paragraphs(["以上仅是发布方标题与发布时间；未核验全文，不自动判定利好/利空。"], "muted")
        out += _html_paragraphs(_status_note(section.releases, section.release_statuses, "官方新闻源"), "warn")
        out += _html_old(old)
    out.append("<h3>SEC 文件</h3>")
    if section.filing_status is None:
        out += _html_paragraphs(["该公司不在 SEC 申报；本版尚未接入其所在市场的法定披露来源。"], "muted")
    else:
        new, old = _split(section.filings)
        out += _html_items(new)
        if new:
            out += _html_paragraphs(["列表展示 SEC 文件元数据。已核对的财报节选和覆盖状态见 JSON 附件。"], "muted")
        out += _html_paragraphs(_status_note(section.filings, (section.filing_status,), "SEC EDGAR"), "warn")
        out += _html_old(old)
    return out


def _html_regulatory(report: Report) -> list[str]:
    if not report.regulatory_statuses:
        return []
    out = ["<h2>监管动态</h2>"]
    new, old = _split(report.regulatory)
    ordered = sorted(new, key=lambda item: "possibly relevant" not in item.tags)
    if ordered:
        out.append("<ul>")
        for item in ordered:
            day = item.published_at.date().isoformat()
            if "possibly relevant" in item.tags:
                matched = [tag.split(":", 1)[1] for tag in item.tags if tag.startswith("keyword:")]
                mentions = [tag.split(":", 1)[1] for tag in item.tags if tag.startswith("mentions:")]
                reason = "；".join(part for part in (
                    f"关键词：{', '.join(matched)}" if matched else "",
                    f"提及：{', '.join(mentions)}" if mentions else "",
                ) if part)
                out.append(f"<li><span class=\"flag\">⚑ 可能相关（{_h(reason)}）</span> {_h(item.title)} "
                           f"<span class=\"muted\">（发布日期 {day}）</span> {_link(item.url)}</li>")
            else:
                out.append(f"<li>{_h(item.title)} <span class=\"muted\">（发布日期 {day}）</span> {_link(item.url)}</li>")
        out.append("</ul>")
        out += _html_paragraphs(["“可能相关”只是关键词匹配，不代表已确认影响；正式规则的生效日期和适用范围以原文为准。"], "muted")
    out += _html_paragraphs(_status_note(report.regulatory, report.regulatory_statuses, "监管来源"), "warn")
    out += _html_old(old)
    return out


def render_html(report: Report) -> str:
    """Self-contained HTML for email; every external string is escaped, links are https only."""
    symbols = "、".join(section.symbol for section in report.sections)
    out = ["<!DOCTYPE html>", '<html lang="zh-CN"><head><meta charset="utf-8">',
           f"<style>{_STYLE}</style></head><body>", f"<h1>关注清单信息简报（{_h(symbols)}）</h1>"]
    if report.demo:
        out.append('<p class="flag">⚠️ 演示数据：以下价格和新闻均为虚构测试样本，绝不可用于交易。</p>')
    header = [
        f"运行开始时间（采集前取时）：{_when(report.generated_at)}",
        f"新闻窗口：{_when(report.lookback_start)} 至 {_when(report.generated_at)}（{report.lookback_basis}）",
    ]
    if report.dedup_note:
        out.append(f'<p class="warn">⚠ {_h(report.dedup_note)}。</p>')
    if report.checkpoint is None:
        header.append("采集时间点：手动运行；未标记为三个预设时间点之一。")
    else:
        checkpoint = report.checkpoint
        early_close = "；当日提前收盘" if checkpoint.early_close else ""
        header.append(f"采集时间点：{CHECKPOINT_LABELS[checkpoint.code]}；计划 {_when(checkpoint.scheduled_at)}；实际启动 {_when(report.generated_at)}{early_close}")
        if checkpoint.code == "us_before_open":
            header.append("美股开盘前：免费行情不含盘前数据，下面显示的是上一交易日收盘，不代表盘前没有交易。")
    out += _html_paragraphs(header, "muted")
    out += ["<h2>概览</h2>", "<table><tr>" + "".join(f"<th>{_h(head)}</th>" for head in _OVERVIEW_HEADERS) + "</tr>"]
    for row in _overview_rows(report):
        out.append("<tr>" + "".join(f"<td>{_h(cell)}</td>" for cell in row) + "</tr>")
    out.append("</table>")
    if report.market:
        out.append("<p><b>大盘与板块</b></p><ul>" + "".join(f"<li>{_h(line)}</li>" for line in _market_lines(report)) + "</ul>")
        out += _html_paragraphs([_RELATIVE_NOTE], "muted")
    if report.regulatory_statuses:
        out += _html_paragraphs([_regulatory_summary(report)])
    for section in report.sections:
        out += _html_section(section, _relative_line(report, section))
    out += _html_regulatory(report)
    out += ["<h2>判断边界</h2>"] + _html_paragraphs([
        "行情和披露各有覆盖范围，具体口径与证据见 JSON 附件。",
        "未提供利好/利空评分或当日涨跌预测；标题、文件类型和局部成交量不足以构成交易信号。",
    ])
    out.append("<h2>数据源状态</h2><ul>")
    for source in report.sources:
        link = f" {_link(source.source_url, '官方入口')}" if source.source_url else ""
        stamp = "" if link else f"；检查时间 {_h(_when(source.checked_at))}"
        out.append(f"<li>{_h(source.source)}：{_h(source.status)}；{_h(source.detail)}{stamp}{link}</li>")
    out.append("</ul>")
    out += ["<h2>交给 ChatGPT 分析（可选）</h2>"] + _html_paragraphs([_PROMPT_INTRO])
    out.append('<pre style="white-space:pre-wrap;background:#f6f8fa;border:1px solid #d0d7de;padding:8px;font-size:13px">'
               + _h("\n".join(CHATGPT_PROMPT)) + "</pre>")
    out += _html_paragraphs(["仅供个人研究；由用户自行核查并决定交易，不构成投资建议。附件为机器可读的 JSON 证据包。"], "muted")
    out.append("</body></html>")
    return "\n".join(out) + "\n"
