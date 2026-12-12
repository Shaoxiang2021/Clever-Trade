import json
import re
import unittest
from html import escape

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
        prompt = "\n".join(CHATGPT_PROMPT)
        markdown = render_markdown(report)
        self.assertIn("## 交给 ChatGPT 分析（可选）", markdown)
        self.assertLess(markdown.index("## 数据源状态"), markdown.index("## 交给 ChatGPT 分析"))
        self.assertIn(prompt, markdown)
        html = render_html(report)
        self.assertIn("<h2>交给 ChatGPT 分析（可选）</h2>", html)
        self.assertIn(escape(prompt), html)
        self.assertIn("AI 的解读也可能出错", html)

    def test_prompt_limits_the_brief_across_the_whole_watchlist(self):
        text = "\n".join(CHATGPT_PROMPT)
        for phrase in ("250 字", "整个关注清单", "首句直接写", "整份最多三件", "每件一到两句",
                       "只有另有重要事件", "用一句话交代即可", "省略例行动态、逐股概览和重复总结",
                       "重要异动计入三件上限"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_prompt_keeps_sources_price_context_and_uncertainty(self):
        text = "\n".join(CHATGPT_PROMPT)
        for phrase in ("原文链接", "未读原文", "标明是推断", "市场一致预期", "空值不代表首次公开",
                       "检查失败或不可用表示覆盖未知", "10b5-1", "1.5 个百分点", "联网搜索",
                       "注明来源", "换算成德国时间", "只有日期时保留日期精度",
                       "不要给出买入或卖出建议", "不要编造信息"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)


if __name__ == "__main__":
    unittest.main()
