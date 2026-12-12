"""Watchlist configuration: what to follow, loaded from TOML and strictly validated.

The file holds only public identifiers (tickers, SEC CIKs, official feed URLs).
Secrets never belong here; they come from the environment or a secret store.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from clever_trade.sources import Fetch, http_get


DEFAULT_PATH = Path(__file__).resolve().parent.parent / "config" / "watchlist.toml"
MARKETS = ("XNAS", "XNYS", "XETR")
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
QUOTE_REQUESTS_PER_MINUTE = 8  # Twelve Data free Basic limit

_SYMBOL = re.compile(r"^[A-Z][A-Z0-9.]{0,9}$")
_AGENCY = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Feed:
    url: str
    publisher: str
    link_prefix: str


@dataclass(frozen=True)
class Watch:
    symbol: str
    name: str
    primary_market: Literal["XNAS", "XNYS", "XETR"]
    sec_cik: int | None
    quote_symbol: str | None
    keywords: tuple[str, ...]
    feeds: tuple[Feed, ...]
    benchmark: str | None = None
    manual_disclosure_url: str | None = None


@dataclass(frozen=True)
class Benchmark:
    symbol: str
    name: str


@dataclass(frozen=True)
class Regulator:
    name: str
    agency: str
    keywords: tuple[str, ...]


@dataclass(frozen=True)
class AppConfig:
    lookback: Literal["auto"] | int
    max_primary: int
    watch: tuple[Watch, ...]
    regulators: tuple[Regulator, ...]
    benchmarks: tuple[Benchmark, ...] = ()

    def symbol_keywords(self) -> dict[str, tuple[str, ...]]:
        return {item.symbol: item.keywords for item in self.watch}


def _table(value: object, where: str, required: set[str], optional: set[str]) -> Mapping[str, object]:
    if not isinstance(value, dict):
        raise ConfigError(f"{where}: must be a table")
    unknown = set(value) - required - optional
    missing = required - set(value)
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
    if missing:
        raise ConfigError(f"{where}: missing key(s) {', '.join(sorted(missing))}")
    return value


def _text(value: object, where: str, limit: int = 200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise ConfigError(f"{where}: must be non-empty printable text up to {limit} characters")
    return value.strip()


def _https(value: object, where: str) -> str:
    text = _text(value, where, 500)
    if not text.startswith("https://") or " " in text:
        raise ConfigError(f"{where}: must be an https:// URL")
    return text


def _keywords(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ConfigError(f"{where}: must be a list")
    words = tuple(_text(word, f"{where}[]", 60) for word in value)
    if len(set(word.lower() for word in words)) != len(words):
        raise ConfigError(f"{where}: duplicate keyword")
    return words


def _int(value: object, where: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ConfigError(f"{where}: must be an integer from {low} to {high}")
    return value


def _feed(value: object, where: str) -> Feed:
    table = _table(value, where, {"url", "publisher", "link_prefix"}, set())
    feed = Feed(
        url=_https(table["url"], f"{where}.url"),
        publisher=_text(table["publisher"], f"{where}.publisher", 80),
        link_prefix=_https(table["link_prefix"], f"{where}.link_prefix"),
    )
    if not feed.link_prefix.endswith("/"):
        raise ConfigError(f"{where}.link_prefix: must end with '/' so it pins a host and path")
    return feed


def _watch(value: object, where: str) -> Watch:
    table = _table(
        value, where,
        {"symbol", "name", "primary_market", "keywords"},
        {"sec_cik", "quote_symbol", "feeds", "benchmark", "manual_disclosure_url"},
    )
    symbol = _text(table["symbol"], f"{where}.symbol", 10)
    if not _SYMBOL.match(symbol):
        raise ConfigError(f"{where}.symbol: must be an upper-case ticker")
    market = table["primary_market"]
    if market not in MARKETS:
        raise ConfigError(f"{where}.primary_market: must be one of {', '.join(MARKETS)}")
    quote_symbol = table.get("quote_symbol")
    if quote_symbol is not None and not _SYMBOL.match(_text(quote_symbol, f"{where}.quote_symbol", 10)):
        raise ConfigError(f"{where}.quote_symbol: must be an upper-case ticker")
    benchmark = table.get("benchmark")
    if benchmark is not None and not _SYMBOL.match(_text(benchmark, f"{where}.benchmark", 10)):
        raise ConfigError(f"{where}.benchmark: must be an upper-case ticker")
    feeds = table.get("feeds", [])
    if not isinstance(feeds, list):
        raise ConfigError(f"{where}.feeds: must be a list")
    return Watch(
        symbol=symbol,
        name=_text(table["name"], f"{where}.name", 80),
        primary_market=market,
        sec_cik=_int(table["sec_cik"], f"{where}.sec_cik", 1, 9_999_999_999) if "sec_cik" in table else None,
        quote_symbol=quote_symbol,
        keywords=_keywords(table["keywords"], f"{where}.keywords"),
        feeds=tuple(_feed(feed, f"{where}.feeds[{index}]") for index, feed in enumerate(feeds)),
        benchmark=benchmark,
        manual_disclosure_url=_https(table["manual_disclosure_url"], f"{where}.manual_disclosure_url")
        if "manual_disclosure_url" in table else None,
    )


def _benchmarks(value: object) -> tuple[Benchmark, ...]:
    table = _table(value, "market", {"benchmarks"}, set())
    if not isinstance(table["benchmarks"], list):
        raise ConfigError("market.benchmarks: must be a list")
    found = []
    for index, entry in enumerate(table["benchmarks"]):
        where = f"market.benchmarks[{index}]"
        item = _table(entry, where, {"symbol", "name"}, set())
        symbol = _text(item["symbol"], f"{where}.symbol", 10)
        if not _SYMBOL.match(symbol):
            raise ConfigError(f"{where}.symbol: must be an upper-case ticker")
        found.append(Benchmark(symbol, _text(item["name"], f"{where}.name", 80)))
    if len({item.symbol for item in found}) != len(found):
        raise ConfigError("market.benchmarks: duplicate symbol")
    return tuple(found)


def parse_config(data: Mapping[str, object]) -> AppConfig:
    root = _table(data, "config", {"version", "max_primary", "defaults", "watch"}, {"regulators", "market"})
    if root["version"] != 1:
        raise ConfigError("config.version: only version 1 is supported")
    max_primary = _int(root["max_primary"], "config.max_primary", 1, 50)
    defaults = _table(root["defaults"], "defaults", {"lookback"}, set())
    lookback = defaults["lookback"]
    if lookback != "auto":
        lookback = _int(lookback, "defaults.lookback", 1, 168)
    if not isinstance(root["watch"], list) or not root["watch"]:
        raise ConfigError("watch: at least one [[watch]] entry is required")
    watch = tuple(_watch(item, f"watch[{index}]") for index, item in enumerate(root["watch"]))
    if len(watch) > max_primary:
        raise ConfigError(f"watch: {len(watch)} entries exceed max_primary {max_primary}")
    for field in ("symbol", "sec_cik"):
        values = [getattr(item, field) for item in watch if getattr(item, field) is not None]
        if len(values) != len(set(values)):
            raise ConfigError(f"watch: duplicate {field}")
    regulators_table = root.get("regulators", {})
    if not isinstance(regulators_table, dict):
        raise ConfigError("regulators: must be a table")
    regulators = []
    for name, value in regulators_table.items():
        table = _table(value, f"regulators.{name}", {"agency", "keywords"}, set())
        agency = _text(table["agency"], f"regulators.{name}.agency", 100)
        if not _AGENCY.match(agency):
            raise ConfigError(f"regulators.{name}.agency: must be a Federal Register agency slug")
        regulators.append(Regulator(name, agency, _keywords(table["keywords"], f"regulators.{name}.keywords")))
    benchmarks = _benchmarks(root["market"]) if "market" in root else ()
    known = {item.symbol for item in benchmarks}
    for item in watch:
        if item.benchmark is not None and item.benchmark not in known:
            raise ConfigError(f"watch {item.symbol}: benchmark {item.benchmark} is not listed in [market] benchmarks")
    requests = sum(item.quote_symbol is not None for item in watch) + len(benchmarks)
    if requests > QUOTE_REQUESTS_PER_MINUTE:
        raise ConfigError(
            f"{requests} quote requests per run exceed the free limit of {QUOTE_REQUESTS_PER_MINUTE} per minute; "
            "remove some quote_symbol or benchmarks"
        )
    return AppConfig(lookback, max_primary, watch, tuple(regulators), benchmarks)


def load_config(path: Path = DEFAULT_PATH) -> AppConfig:
    try:
        with path.open("rb") as source:
            data = tomllib.load(source)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"{path}: invalid TOML ({exc})") from exc
    except OSError as exc:
        raise ConfigError(f"{path}: cannot read file") from exc
    return parse_config(data)


def verify_sec_ciks(config: AppConfig, user_agent: str, fetch: Fetch = http_get) -> tuple[str, ...]:
    """Compare configured CIKs with SEC's official ticker map. Returns human-readable problems."""
    payload = json.loads(fetch(SEC_TICKERS_URL, {"User-Agent": user_agent}, 10_000_000))
    if not isinstance(payload, dict):
        raise ValueError("unexpected SEC ticker map")
    by_ticker = {
        entry["ticker"]: entry["cik_str"]
        for entry in payload.values()
        if isinstance(entry, dict) and isinstance(entry.get("ticker"), str) and isinstance(entry.get("cik_str"), int)
    }
    problems = []
    for item in config.watch:
        if item.sec_cik is None:
            continue
        official = by_ticker.get(item.symbol)
        if official is None:
            problems.append(f"{item.symbol}: ticker not in SEC map; check sec_cik {item.sec_cik} manually")
        elif official != item.sec_cik:
            problems.append(f"{item.symbol}: sec_cik {item.sec_cik} differs from SEC map {official}")
    return tuple(problems)
