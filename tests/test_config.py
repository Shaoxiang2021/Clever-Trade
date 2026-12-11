import copy
import json
import tomllib
import unittest

from clever_trade.config import DEFAULT_PATH, ConfigError, load_config, parse_config, verify_sec_ciks


with DEFAULT_PATH.open("rb") as handle:
    REPO_CONFIG = tomllib.load(handle)


def variant(**changes):
    data = copy.deepcopy(REPO_CONFIG)
    for path, value in changes.items():
        target = data
        keys = path.split("__")
        for key in keys[:-1]:
            target = target[int(key)] if key.isdigit() else target[key]
        last = keys[-1]
        if value is ...:
            del target[last]
        else:
            target[last] = value
    return data


class RepoConfigTests(unittest.TestCase):
    def test_repository_watchlist_is_valid(self):
        config = load_config()
        self.assertEqual([item.symbol for item in config.watch], ["NVDA", "TSLA", "AAPL", "ANT", "SPCX", "SIE"])
        self.assertEqual(config.lookback, "auto")
        spacex = config.watch[-2]
        self.assertEqual((spacex.primary_market, spacex.sec_cik, spacex.quote_symbol, spacex.benchmark),
                         ("XNAS", 1181412, "SPCX", "QQQ"))
        siemens = config.watch[-1]
        self.assertEqual((siemens.primary_market, siemens.sec_cik, siemens.quote_symbol), ("XETR", None, None))
        self.assertIn("siemens.com", siemens.manual_disclosure_url)
        self.assertEqual(config.regulators[0].agency, "industry-and-security-bureau")
        self.assertEqual(config.symbol_keywords()["ANT"], ("Anthropic",))
        self.assertEqual([item.symbol for item in config.benchmarks], ["QQQ", "SPY", "SMH"])
        self.assertEqual({item.symbol: item.benchmark for item in config.watch},
                         {"NVDA": "SMH", "TSLA": "QQQ", "AAPL": "QQQ", "ANT": "QQQ", "SPCX": "QQQ", "SIE": None})


class ValidationTests(unittest.TestCase):
    def assertRejected(self, data, fragment):
        with self.assertRaises(ConfigError) as caught:
            parse_config(data)
        self.assertIn(fragment, str(caught.exception))

    def test_unknown_and_missing_keys(self):
        self.assertRejected(variant(watch__0__sec_ckk=1), "unknown key")
        self.assertRejected(variant(watch__0__primary_market=...), "missing key")

    def test_limits_and_duplicates(self):
        self.assertRejected(variant(max_primary=2), "exceed max_primary")
        data = variant()
        data["watch"].append(copy.deepcopy(data["watch"][0]))
        self.assertRejected(data, "duplicate symbol")
        data = variant(watch__1__sec_cik=1045810)
        self.assertRejected(data, "duplicate sec_cik")

    def test_field_formats(self):
        self.assertRejected(variant(watch__0__symbol="nvda"), "upper-case ticker")
        self.assertRejected(variant(watch__0__primary_market="NASDAQ"), "primary_market")
        self.assertRejected(variant(watch__0__sec_cik=True), "integer")
        self.assertRejected(variant(defaults__lookback=500), "1 to 168")
        self.assertRejected(variant(version=2), "version")
        self.assertRejected(variant(regulators__BIS__agency="BIS agency"), "agency slug")

    def test_feeds_must_be_pinned_https(self):
        feed = {"url": "http://example.test/rss", "publisher": "X", "link_prefix": "https://example.test/"}
        self.assertRejected(variant(watch__0__feeds=[feed]), "https://")
        feed = {"url": "https://example.test/rss", "publisher": "X", "link_prefix": "https://example.test"}
        self.assertRejected(variant(watch__0__feeds=[feed]), "must end with '/'")
        self.assertRejected(variant(watch__5__manual_disclosure_url="http://example.test/"), "https://")

    def test_benchmarks_must_exist_and_respect_rate_limit(self):
        self.assertRejected(variant(watch__0__benchmark="XLK"), "not listed in [market] benchmarks")
        data = variant()
        data["market"]["benchmarks"].append(dict(data["market"]["benchmarks"][0]))
        self.assertRejected(data, "duplicate symbol")
        data = variant()
        data["market"]["benchmarks"] += [{"symbol": "DIA", "name": "x"}, {"symbol": "IWM", "name": "y"}]
        self.assertRejected(data, "exceed the free limit of 8 per minute")
        self.assertRejected(variant(market=...), "not listed in [market] benchmarks")
        data = variant(market=...)
        for entry in data["watch"]:
            entry.pop("benchmark", None)
        self.assertEqual(parse_config(data).benchmarks, ())

    def test_numeric_lookback_is_accepted(self):
        self.assertEqual(parse_config(variant(defaults__lookback=72)).lookback, 72)


class VerifySecCikTests(unittest.TestCase):
    def test_reports_mismatch_and_unknown_ticker_only(self):
        sec_map = {
            "0": {"cik_str": 1045810, "ticker": "NVDA", "title": "x"},
            "1": {"cik_str": 999, "ticker": "TSLA", "title": "x"},
            "2": {"cik_str": 320193, "ticker": "AAPL", "title": "x"},
            "3": {"cik_str": 1181412, "ticker": "SPCX", "title": "x"},
        }
        seen = {}
        def fake_fetch(url, headers, max_bytes):
            seen["headers"] = headers
            return json.dumps(sec_map).encode()
        problems = verify_sec_ciks(load_config(), "test contact@example.test", fake_fetch)
        self.assertEqual(seen["headers"]["User-Agent"], "test contact@example.test")
        self.assertEqual(len(problems), 2)
        self.assertTrue(problems[0].startswith("TSLA: sec_cik 1318605 differs"))
        self.assertTrue(problems[1].startswith("ANT: ticker not in SEC map"))


if __name__ == "__main__":
    unittest.main()
