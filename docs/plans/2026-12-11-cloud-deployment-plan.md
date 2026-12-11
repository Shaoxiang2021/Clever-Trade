# 上云方案：Lambda 容器 + EventBridge Scheduler（2026-12-11）

状态：用户已批准方案和实现（2026-12-11）。同日决定：云上测试环境改名为 **staging**（`dev` 只指分支），并加入 CI/CD，见 [docs/deployment.md](../deployment.md)。
分支：`feature/cloud-cdk`（从 `dev` 开出，PR 合回 `dev`）。

## 目标
- 电脑不开机也能每天在三个时间点自动发简报。
- SEC 8-K / Form 4 即时提醒：美股交易日每 5 分钟检查一次，有新文件才发信。
- 每月费用远低于 €10（预计 €0.1–0.5）。

## 架构
```
EventBridge Scheduler
  ├─ xetra_after_open   09:30 Europe/Berlin    周一至周五 ─┐
  ├─ us_before_open     09:00 America/New_York 周一至周五 ─┼→ Lambda「brief」→ Gmail SMTP
  ├─ us_after_open      10:00 America/New_York 周一至周五 ─┘
  └─ 每 5 分钟 08:00–19:55 America/New_York 周一至周五  → Lambda「alert」→ Gmail SMTP
                         │
     S3（每个环境一个桶）：state/seen.json（去重记录）、reports/（简报和 JSON 证据包，90 天后删除）
     SSM Parameter Store：/clever-trade/<env>/<变量名>，SecureString，免费的 aws/ssm 密钥
     CloudWatch Logs（保留 14 天）、告警 → SNS 邮件；AWS Budgets 月费用告警
```
- 美股时间点按纽约时区排期，夏令时切换（欧美不同步的那几周）也不会错。
- 节假日和提前收盘：调度器每个工作日都会触发，`brief` 用现有 `schedule.py`（exchange-calendars）判断当天该时间点是否存在，休市就直接跳过，不发信。
- 同一个镜像，两个 Lambda 函数（入口不同）。镜像基于 `public.ecr.aws/lambda/python:3.12`，里面自带 boto3。
- **不用 VPC、不用 NAT Gateway、不用 Secrets Manager**：它们是主要的费用来源。

## 代码改动
1. **状态存储可替换**：`state.py` 支持本地文件和 `s3://bucket/key`。写 S3 时用条件写入（If-Match / If-None-Match）；简报和提醒同时写时，冲突的一方重新读取、合并后重试。
2. **密钥**：Lambda 启动时从 SSM `/clever-trade/<env>/` 读取允许的变量（与 `.env.example` 同名），不覆盖已有环境变量。本地仍读 `.env`。
3. **Lambda 入口** `clever_trade/lambda_handler.py`：
   - `brief`：事件 `{"checkpoint": "us_after_open"}`；可选 `"dry_run": true`（只生成 .eml 预览，不发信）。生成的文件上传到 `reports/`。
   - `alert`：检查最近 24 小时的 8-K、8-K/A、Form 4；已报告过的（包括简报里的）跳过。新文件合并成一封短邮件，发送成功后写入去重记录。
   - 运行结果为“全部来源失败”或“发信失败”时，Lambda 以错误结束，触发告警。
4. **CDK**（`infra/`，TypeScript；本机有 Node 但没有 pip，CDK 原生就是 TypeScript。Lambda 代码仍是 Python）：`CleverTrade-Staging` 和 `CleverTrade-Prod` 两个独立的 stack，资源名和标签都带环境名。staging 的定时任务默认**关闭**（否则会和 prod 抢同一个免费 API 额度），只手动或在 CI 里做冒烟测试。另有 `CleverTrade-CICD`：GitHub OIDC 和两个部署角色。

## 费用估算（eu-central-1）
| 资源 | 用量/月 | 费用 |
| --- | --- | --- |
| Lambda | 约 3,300 次调用，约 5,000 GB 秒 | 0（永久免费额度：100 万次、40 万 GB 秒） |
| EventBridge Scheduler | 约 3,300 次触发 | 0（1,400 万次免费） |
| S3 | < 50 MB | 约 €0.01 |
| ECR 镜像 | 约 0.3–0.5 GB × 2 | 约 €0.05–0.10 |
| SSM 标准参数 | 5–6 个 | 0 |
| CloudWatch 日志和告警 | < 100 MB，≤ 4 个告警 | 0（5 GB、10 个告警免费） |
| SNS 邮件 | 偶尔 | 0 |
| **合计** | | **约 €0.1–0.5** |

prod stack 创建一个 AWS Budgets 月预算（USD 2），超过 80% 发邮件。

## 部署前提和安全
- 用户本机已有 AWS CLI；登录推荐 IAM Identity Center（`aws configure sso`），不建长期密钥。
- 密钥由用户在 AWS 控制台或 CLI 录入 SSM，不进仓库、不经过聊天。
- 告警邮箱在部署时用 `-c alarm_email=...` 传入，不写入仓库。
- 部署顺序：合并到 `dev` → GitHub Actions 自动部署 staging 并做冒烟测试 → 合并到 `main` → 仓库变量 `PROD_AUTO_DEPLOY` 为 `true` 时自动部署 prod（默认关闭，由用户决定何时开启）。
- 第一次运行：新的 S3 去重记录是空的，首次提醒会把最近 24 小时的文件发一次；可先把本地 `data/state/seen.json` 复制到 S3 避免。
- Form 4 较频繁（NVDA 一晚可能 5 份），每次检查只合并成一封邮件；如果嫌多，可以把 `alerts.ALERT_FORMS` 改成只保留 8-K。
- 操作步骤见 [docs/deployment.md](../deployment.md)。
- 回滚：`cdk deploy` 上一版本；或者在控制台关闭 Scheduler（立即停止发信）。S3 桶保留（RETAIN），删除 stack 不会丢去重记录。
