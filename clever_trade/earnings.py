"""Bounded enrichment of NVIDIA quarterly earnings filings with issuer excerpts."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import timedelta
from html.parser import HTMLParser

from clever_trade.models import DisclosureExcerpt, NewsItem
from clever_trade.sources import Fetch, _failure, http_get


_FILING = re.compile(r"(https://www\.sec\.gov/Archives/edgar/data/1045810/(\d{18})/)[\w.-]+\.html?")
_EXHIBIT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.html?")
_TITLE = re.compile(
    r"NVIDIA Announces Financial Results for (?:First|Second|Third|Fourth) Quarter (?:of )?Fiscal 20\d{2}",
    re.IGNORECASE,
)
_SUMMARY = re.compile(
    r"\bQ[1-4] Fiscal 20\d{2} Summary\s+GAAP\s*\(\$ in millions\b.{0,400}?\bRevenue\s*\$\s*[\d,]+",
    re.IGNORECASE,
)
_PERIOD_END = re.compile(r"\breported revenue for the \w+ quarter ended [A-Z][a-z]+ \d{1,2}, 20\d{2}\b")
_OUTLOOK = re.compile(
    r"\bOutlook\s+NVIDIA.{0,300}?\bRevenue is expected to be.{1,150}?\.(?=\s|$)", re.IGNORECASE,
)
_END_OF_BLOCK = {"div", "p", "td", "th", "tr", "li", "br", "h1", "h2", "h3"}
_HIDDEN = {"script", "style", "ix:hidden"}


class _Document(HTMLParser):
    def __init__(self, raw: bytes):
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self.parts: list[str] = []
        self.rows: list[tuple[str, tuple[tuple[str, str], ...]]] = []
        self.row_start: tuple[int, int] | None = None
        self.hidden = 0
        self.href: str | None = None
        self.anchor: list[str] = []
        self.feed(raw.decode("utf-8-sig"))
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in _HIDDEN:
            self.hidden += 1
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.anchor = []
        if tag == "tr":
            self.row_start = (len(self.parts), len(self.links))
        if tag in _END_OF_BLOCK:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in _HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join("".join(self.anchor).split())))
            self.href = None
        if tag == "tr" and self.row_start is not None:
            part, link = self.row_start
            self.rows.append((" ".join("".join(self.parts[part:]).split()), tuple(self.links[link:])))
            self.row_start = None
        if tag in _END_OF_BLOCK:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)
            if self.href:
                self.anchor.append(data)

    @property
    def text(self):
        return " ".join("".join(self.parts).split())


def _read_earnings(filing: NewsItem, user_agent: str, fetch: Fetch) -> tuple[NewsItem, str | None]:
    match = _FILING.fullmatch(filing.url)
    if not match:
        return replace(filing, body_status="unavailable", body_detail="未找到可验证的 SEC 主文件链接"), None
    folder, accession = match.groups()
    headers = {"User-Agent": user_agent}
    try:
        primary = _Document(fetch(filing.url, headers, 500_000))
        paths = {href for href, label in primary.links
                 if label in {"99.1", "EX-99.1"} and _EXHIBIT.fullmatch(href)}
        for label, links in primary.rows:
            if label.startswith("99.1 "):
                paths.update(href for href, _ in links if _EXHIBIT.fullmatch(href))
        if len(paths) != 1:
            raise ValueError("missing or ambiguous same-folder earnings exhibit")
        url = folder + paths.pop()
        exhibit = _Document(fetch(url, headers, 1_500_000)).text
        title = _TITLE.search(exhibit)
        if title is None:
            raise ValueError("not a supported NVIDIA earnings release")
        excerpts = [DisclosureExcerpt(f"{accession}:title", url, accession, "Headline", title[0])]
        for name, pattern, locator in (
            ("actual", _SUMMARY, "Quarterly summary → GAAP Revenue"),
            ("outlook", _OUTLOOK, "Outlook → Revenue"),
            ("period-end", _PERIOD_END, "Opening paragraph → Quarter end"),
        ):
            section = pattern.search(exhibit)
            if section:
                excerpts.append(DisclosureExcerpt(f"{accession}:{name}", url, accession, locator, section[0]))
        detail = "已读取财报附件节选" if len(excerpts) > 1 else "已核对附件标题，营收段落不可用"
        return replace(filing, event_id=f"sec:{accession}", excerpts=tuple(excerpts),
                       body_status="excerpt", body_detail=detail), title[0]
    except (OSError, ValueError, TimeoutError) as exc:
        return replace(filing, body_status="unavailable",
                       body_detail=f"财报附件未核实（{_failure(exc)}）"), None


def enrich_earnings(filings, releases, user_agent, fetch: Fetch = http_get):
    """Keep SEC metadata and connect exact issuer headline matches to the same event."""
    updates = []
    linked_releases = list(releases)
    remaining = 2
    for filing in filings:
        if filing.subject != "NVDA" or not {"8-K 2.02", "8-K/A 2.02"}.intersection(filing.tags):
            updates.append(filing)
            continue
        if not remaining or not user_agent:
            updates.append(replace(filing, body_status="unavailable", body_detail="本轮未读取财报附件"))
            continue
        remaining -= 1
        item, title = _read_earnings(filing, user_agent, fetch)
        updates.append(item)
        if title:
            for index, release in enumerate(linked_releases):
                if (release.subject == filing.subject and release.title.casefold() == title.casefold()
                        and abs(release.published_at - filing.published_at) < timedelta(days=1)):
                    linked_releases[index] = replace(release, event_id=item.event_id)
    return tuple(updates), tuple(linked_releases)
