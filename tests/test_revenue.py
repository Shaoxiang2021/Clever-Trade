from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest import TestCase

from clever_trade.models import DisclosureExcerpt
from clever_trade.revenue import _comparisons, _fact_check
from test_earnings import NOW, ROOT, news


def earnings(days_ago=0, title_quarter="Second", guidance_quarter="third", guidance="32.5", actual=None):
    item = news()
    evidence = [
        DisclosureExcerpt("test:title", ROOT, "test", "Headline",
                          f"NVIDIA Announces Financial Results for {title_quarter} Quarter Fiscal 2025"),
        DisclosureExcerpt("test:outlook", ROOT, "test", "Outlook",
                          f"Outlook NVIDIA's outlook for the {guidance_quarter} quarter of fiscal 2025. "
                          f"Revenue is expected to be ${guidance} billion, plus or minus 2%."),
    ]
    if actual:
        evidence.extend((
            DisclosureExcerpt("test:actual", ROOT, "test", "GAAP Revenue",
                              f"Q2 Fiscal 2025 Summary GAAP ($ in millions) Q2 FY25 Revenue ${actual}"),
            DisclosureExcerpt("test:period-end", ROOT, "test", "Opening paragraph",
                              "reported revenue for the second quarter ended July 28, 2024"),
        ))
    return replace(item, published_at=NOW - timedelta(days=days_ago), excerpts=tuple(evidence))


class RevenueTests(TestCase):
    def test_selects_same_period_and_excludes_later_disclosures(self):
        older = earnings(98, "First", "second", "28")
        later = earnings(-1, "First", "second", "31")
        current = earnings(actual="30,040")
        q2, q3 = _comparisons(current, (older, later))
        self.assertEqual(q2.fiscal_period, "FY2025-Q2")
        self.assertEqual(q2.delta_from_prior_upper, Decimal("1480"))
        self.assertEqual(q2.prior_published_at, older.published_at)
        self.assertEqual(q3.fiscal_period, "FY2025-Q3")
        self.assertIsNone(q3.prior_excerpt)

    def test_revision_requires_a_comparable_prior_disclosure(self):
        prior = earnings(2, guidance="32.5")
        current = earnings(guidance="32.5")
        maintained, = _comparisons(current, (prior,))
        self.assertIn("一致", maintained.comparison_detail)
        revised, = _comparisons(earnings(guidance="33.0"), (prior,))
        self.assertEqual(revised.delta_from_prior_midpoint, Decimal("500"))
        self.assertIn("变化", revised.comparison_detail)

    def test_conflicting_period_in_summary_is_not_compared_as_actual(self):
        mismatched = earnings(title_quarter="First", actual="30,040")
        only_outlook, = _comparisons(mismatched, ())
        self.assertEqual(only_outlook.kind, "guidance")

    def test_company_facts_requires_available_quarterly_filing(self):
        current = earnings(actual="30,040")
        rows = [
            {"start": "2024-01-29", "end": "2024-07-28", "form": "10-Q", "accn": "accepted", "val": 56084000000},
            {"start": "2024-04-29", "end": "2024-07-28", "form": "10-Q", "accn": "accepted", "val": 30040000000},
            {"start": "2024-04-29", "end": "2024-07-28", "form": "10-Q", "accn": "future", "val": 31000000000},
        ]
        facts = {"Revenues": {"units": {"USD": rows}}}
        self.assertEqual(_fact_check(current, facts, {}).status, "unavailable")
        result = _fact_check(current, facts, {"accepted": NOW})
        self.assertEqual(result.status, "matched")
        self.assertEqual(result.value_usd, 30040000000)
        self.assertEqual(result.document_id, "accepted")
