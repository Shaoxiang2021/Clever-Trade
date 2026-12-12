import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from clever_trade.__main__ import _collect_section, fixture_report
from clever_trade.config import load_config
from clever_trade.models import SourceResult
from clever_trade.reporting import render_evidence_json, render_html, render_markdown


class ManualDisclosureTests(unittest.TestCase):
    def test_siemens_official_reference_is_reported_as_unverified(self):
        watch = next(item for item in load_config().watch if item.symbol == "SIE")
        fixture = fixture_report()
        status = SourceResult("Siemens RSS", "ok", "No article in window", fixture.generated_at)
        with patch("clever_trade.__main__.collect_feed", return_value=((), status)) as collect:
            section = _collect_section(watch, fixture.generated_at, fixture.lookback_start, None, None)
        collect.assert_called_once()  # The existing RSS is the only requested source.
        self.assertEqual(section.release_statuses, (status,))
        self.assertEqual(section.manual_disclosure_status.status, "unavailable")
        report = replace(fixture, sections=(section,))
        model = json.loads(render_evidence_json(report))["sections"][0]["manual_disclosure_status"]
        self.assertEqual(model["source_url"], watch.manual_disclosure_url)
        self.assertIn("本轮未覆盖", model["detail"])
        self.assertIn(f"<{watch.manual_disclosure_url}>", render_markdown(report))
        self.assertIn(f'href="{watch.manual_disclosure_url}"', render_html(report))
