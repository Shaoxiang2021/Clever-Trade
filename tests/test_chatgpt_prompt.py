import json
import re
import unittest

from clever_trade.__main__ import fixture_report
from clever_trade.reporting import CHATGPT_PROMPT, render_evidence_json, render_html, render_markdown


def json_keys(value, found=None):
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, child in value.items():
            found.add(key)
            json_keys(child, found)
    elif isinstance(value, list):
        for child in value:
            json_keys(child, found)
    return found


class ChatGptPromptTests(unittest.TestCase):
    def test_every_field_named_in_the_prompt_exists_in_the_evidence_json(self):
        keys = json_keys(json.loads(render_evidence_json(fixture_report())))
        named = set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b|\b(?:sections|releases|filings|quote|regulatory|tags|status|url)\b", "\n".join(CHATGPT_PROMPT)))
        self.assertTrue(named)
        self.assertEqual(named - keys - {"possibly_relevant"}, set())

    def test_prompt_is_at_the_end_of_markdown_and_html(self):
        report = fixture_report()
        markdown = render_markdown(report)
        self.assertIn("## 交给 ChatGPT 分析（可选）", markdown)
        self.assertLess(markdown.index("## 数据源状态"), markdown.index("## 交给 ChatGPT 分析"))
        self.assertIn("\n".join(CHATGPT_PROMPT), markdown)
        html = render_html(report)
        self.assertIn("<h2>交给 ChatGPT 分析（可选）</h2>", html)
        self.assertIn("这是你的推断，请标明", html)
        self.assertIn("AI 的解读也可能出错", html)

    def test_prompt_covers_format_quiet_days_price_moves_and_limits(self):
        text = "\n".join(CHATGPT_PROMPT)
        for phrase in ("一句话结论", "今天没有需要特别注意的新消息", "无新条目", "高、中、低", "未读原文",
                       "10b5-1", "1.5 个百分点", "联网搜索", "注明来源", "换算成德国时间",
                       "不要给出买入或卖出建议", "不要编造信息"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
