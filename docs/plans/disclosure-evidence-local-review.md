# 披露证据包本地验收

验收分支为 `feature/disclosure-evidence-preview`。以 `dev` 上的方案为起点，汇入单独的功能分支。此处保留待审变更的复现步骤和覆盖边界。

| 分支 | 验收内容 |
| --- | --- |
| `feature/sec-earnings-evidence` | 从 NVIDIA 财报 8-K 的附件索引找到 99.1，保存证据编号、原文节选和定位。完全匹配的官方新闻稿与 SEC 文件共用事件编号。附件不可用时仍保留申报元数据。 |
| `feature/sec-guidance-comparisons` | 对同一目标财季比较实际营收或指引，保留前次出处。在信息截止点之前已有接受时间的 10-Q/K，才可用于 Company Facts 核对。 |
| `feature/disclosure-timing-and-bis` | 区分 SEC 接收时间、只精确到日的发布日期、修订、已发送时间和可追溯的首次观测。BIS 的官方摘要、文件编号和可得生效日进入 JSON。 |
| `feature/siemens-adhoc-coverage` | 在 JSON 和报告中显示西门子法定 Ad-hoc 披露的官方入口与人工核查状态。直接自动采集所需的使用权限尚未验证。 |
| `feature/concise-brief-prompt` | 附带提示词要求先看整份关注清单，优先报告一件，最多三件，并为关键结论附原文入口。 |

首次观测时间来自有记录的成功发信轮次，历史未保存的时间继续留空。本地预览使用模拟截止时间，展示窗口限定在已采集的历史材料。NVIDIA 营收解析仅覆盖支持的英文季度财报格式，无法可靠识别的指标或历史参照留空。

## 在本地复现

```bash
scripts/check.sh
MAIL_FROM=preview@example.invalid MAIL_TO=preview@example.invalid \
  .venv/bin/python -m experiments.disclosure_preview
```

预览输出位于 `reports/disclosure-evidence-preview/`。该目录下的 `samples/` 存放这次验收使用的公开 SEC 和 Federal Register 响应。重放使用这些素材，生成 Markdown、JSON 和 EML。样本和输出均为本地文件。

## 手动查看

1. 用 `nvda-2024-08-28.json` 和同名 Markdown 末尾的提示词试一次 ChatGPT。重点看是否简明地指出 FY2025 Q2 实际营收相对公司指引上限的变化，以及能否点到两份原文。预览截止于 21:00 UTC，随后 21:05:08 UTC 才被 SEC 接收的 10-Q 不参与结构化核对。
2. 打开 `bis-2024-12-04.json`，核对监管公告只用发布日期，摘要带原文链接，且 SIE 仍显示官方入口待人工核查。
3. 报告或证据包有问题时，记下具体输出和证据编号，按对应功能分支定位。是否纳入 `dev` 由本地验收后决定。
