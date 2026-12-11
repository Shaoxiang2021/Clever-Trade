# Clever-Trade 进度交接（Claude，2026-12-11）

> 本文是 2026-12-11 发布 v0.2.0 之前的状态快照，不是实时状态页。开始新任务前，先读 `AGENTS.md`，再检查当前分支、工作区、远端 `dev` 和 `main`、开放的 PR、GitHub Actions 的运行结果，以及 AWS 上的 stack。
> 较早的快照：[2026-12-09 Claude 交接](2026-12-09-claude-progress-handoff.md)（v0.1.0 之前）、[Codex 交接](2026-12-09-codex-progress-handoff.md)、[项目启动记录](2026-12-09-codex-project-kickoff.md)。它们记录的“当前状态”都已过时。

## 1. 一句话现状
只读的个人股票信息助手：收集官方信息和行情，生成中文简报，发到邮箱，**从不下单**。本地可以完整运行；**AWS staging 已经上线**，合并到 `dev` 时由 GitHub Actions 自动部署；**prod 还没有部署**，`PROD_AUTO_DEPLOY=false`。

## 2. 文档地图
| 文档 | 内容 |
| --- | --- |
| `AGENTS.md`、`CLAUDE.md` | 审批、分支、逐步提交、AWS 边界、不下单规则（必须遵守） |
| `README.md` | 本地开发和检查、配置、`.env`、邮件、去重、数据来源、行情 |
| `docs/plans/2026-12-11-cloud-deployment-plan.md` | 上云方案、架构、费用估算 |
| `docs/deployment.md` | 环境、CI/CD、首次设置、SSM 密钥、部署和回滚 |
| `docs/security.md` | 安全检查、预期的 Access Analyzer 结果、已修复的问题、放行的 cdk-nag 规则 |
| `docs/reviews/2026-12-09-architecture-review.md` | 架构评审与决策表 R1–R14 |

## 3. 自 v0.1.0 以来合并到 `dev` 的内容
| PR | 内容 |
| --- | --- |
| #8（v0.1.0 已包含） | 邮件末尾附 ChatGPT 提示词 |
| #9（v0.1.0 已包含） | 价格背景：较昨收、开盘跳空、日内和 52 周区间，QQQ/SPY/SMH 基准与相对强弱 |
| #10（v0.1.0 已包含） | 云部署代码：S3 状态、SSM 密钥、Lambda 入口、SEC 8-K 和 Form 4 即时提醒、CDK |
| #12 | ChatGPT 提示词 v2：固定输出格式、重要性分级、价格异动联网搜索、Form 4 的 10b5-1 说明、不给买卖建议 |
| #13 | 云上测试环境改名为 **staging**；`CleverTrade-CICD`（GitHub OIDC 加部署角色）；CI、staging 自动部署、prod 部署受开关控制 |
| #14 | OIDC 信任条件改为 GitHub 带数字 ID 的 `sub` |
| #15 | 安全检查：gitleaks、bandit、pip-audit、npm audit、Trivy、cdk-nag 最小权限、defusedxml、只允许 https、ECR 推送扫描、Access Analyzer |
| #16、#17、#23 | Actions 升级（configure-aws-credentials v6、setup-python v7、setup-node v7）；Dependabot 忽略运行时和工具链的大版本升级 |
| #24 | TypeScript 5.6 → 5.9（Dependabot） |
| #25 | `scripts/check.sh`：全部检查在容器里运行，CI 调用同一个脚本 |

所有 PR 都用普通 merge，不 squash，各步骤的提交都可以单独追溯。Dependabot 的 #18–#22 已关闭，原因写在各自的 PR 评论里。

## 4. 环境
| 环境 | 位置 | 分支 | 部署方式 | 定时任务 |
| --- | --- | --- | --- | --- |
| local | 本机 `.venv`（uv 管理，只装 `requirements.txt`，可以随时重建） | `feature/*` | — | — |
| staging | `CleverTrade-Staging`，资源 `clever-trade-staging-*`，SSM `/clever-trade/staging/`（5 个参数已录入） | `dev` | push 到 `dev` 后自动部署：测试 → 安全检查 → 部署 → 冒烟测试 | **关闭**（会和 prod 共用免费 API 额度） |
| prod | `CleverTrade-Prod`（**尚未部署**），SSM `/clever-trade/prod/`（**尚未录入**） | `main` | 只有 `PROD_AUTO_DEPLOY=true` 或手动 Run workflow 时才部署 | 部署后开启 |

AWS：一个账号，区域 `eu-central-1`，账号 ID 见 GitHub 仓库变量 `AWS_ACCOUNT_ID`。现有 stack：`CDKToolkit`、`CleverTrade-CICD`、`CleverTrade-Staging`、`CleverTrade-AccountSecurity`。旧的 `CleverTrade-dev` 和它的桶已删除。本机管理员登录：`aws sso login --profile clever-trade-admin`（IAM Identity Center，没有长期密钥）。

staging 已经验证过：冒烟测试通过，真实发送过一封 `[STAGING]` 邮件，去重记录成功写入 S3。

## 5. 代码结构
- `clever_trade/`：采集（`sources.py` 行情和 RSS/Atom、`filings.py` SEC、`regulatory.py` BIS）、`models.py`、`reporting.py`（Markdown、HTML、JSON 和 ChatGPT 提示词）、`delivery.py`（邮件，非 prod 环境标题加 `[ENV]`）、`state.py`（去重：本地文件或 S3 条件写入）、`secrets.py`（SSM）、`alerts.py`（SEC 即时提醒）、`lambda_handler.py`（`brief`、`alert`）、`schedule.py`（交易所日历）、`__main__.py`（CLI）。
- `infra/`（TypeScript CDK）：`lib/stack.ts`（每个环境一个）、`lib/cicd-stack.ts`、`lib/account-security-stack.ts`；`bin/app.ts` 对所有 stack 运行 cdk-nag。
- `.github/workflows/`：`ci.yml`、`security.yml`、`deploy-staging.yml`、`deploy-prod.yml`；`.github/dependabot.yml`。
- `scripts/check.sh`（全部检查）、`scripts/smoke-test.sh`（部署后检查，不发信）、`Dockerfile`（Lambda 镜像，构建时升级到最新的 Amazon Linux 发布版本）。

## 6. 用户在 12-10 至 12-11 确认的决定
- 上云：Lambda 容器加 EventBridge Scheduler、S3、SSM、CloudWatch；不用 VPC、NAT 或 Secrets Manager；预算目标 €10/月，预计 €0.1–0.5。
- SEC 即时提醒覆盖 8-K 和 Form 4；美股交易日每 5 分钟检查一次，没有新文件不发信。
- 云上环境叫 **staging** 和 **prod**（`dev` 只指分支）；`dev` 合并后自动部署 staging；prod 自动部署先关闭，**由用户决定何时开启**。
- 安全检查**只用免费**的工具和 AWS 功能（不开 Security Hub、Inspector、GuardDuty）。
- 开发用本机 `.venv`，检查一律在容器里跑（`scripts/check.sh`）。
- ChatGPT 提示词允许联网搜索价格异动的原因，但不给买卖建议。
- 不用网页抓取代替付费行情（条款、稳定性、可核实性的原因）。

## 7. 踩过的坑（再次遇到时直接看这里）
- **仓库用 SHA-256 提交 ID**：`actions/checkout` 不能用，workflow 里手写了 SHA-256 版的拉取步骤；gitleaks 能正常工作。
- **GitHub OIDC 的 `sub` 带数字 ID**：`repo:Shaoxiang2021@88537773/Clever-Trade@1490348493:ref:refs/heads/<branch>`。被拒绝时，到 CloudTrail 的 `AssumeRoleWithWebIdentity` 事件里看实际的 `sub`。
- **SSM `GetParametersByPath` 按带斜杠的路径授权**：需要同时允许 `parameter/clever-trade/<env>` 和 `/*`。
- **没有 `ListBucket` 时，S3 对不存在的对象返回 AccessDenied** 而不是 NoSuchKey，第一次运行会误判成“去重记录无法读取”。
- **本机 `gh` 令牌没有 `workflow` 权限**：落后于 `dev` 的 Dependabot Actions PR 合并不了，需要另开分支做同样的改动（参考 #23）。
- 本机没有 pip。用 uv（snap `astral-uv --classic`）管理 `.venv`；检查用容器。
- AWS Lambda 基础镜像锁定在自己的 Amazon Linux 发布版本：`dnf upgrade --releasever=latest` 才能拿到安全修复，否则 Trivy 会报约 30 个高危漏洞。
- 本地用 RIE 测试镜像时，`docker run` 会一直运行，用完要按容器 ID 停掉。

## 8. 已知限制
- 免费行情没有盘前和盘后数据；成交量只覆盖部分交易所；西门子（SIE）没有行情。
- Form 4 较频繁（NVDA 一晚可能 5 份），会合并成一封邮件；嫌多可以把 `alerts.ALERT_FORMS` 改成只保留 8-K。
- prod 第一次运行时，S3 去重记录是空的：首次提醒会发出最近 24 小时的文件。可以先复制本地的 `data/state/seen.json` 到 S3（见 `docs/deployment.md`）。
- 一个账号里的 staging 和 prod 靠名字前缀和 IAM 隔离，共用 CDK bootstrap 角色，不是硬隔离。
- 每次 Python 代码变化都会往 CDK 的 ECR 仓库推一个新镜像，旧镜像不会自动删除，需要偶尔清理。
- `AGENTS.md` 和 `CLAUDE.md` 还没有提到 staging、CI/CD 和这份交接文档。它们是治理文件，修改需要用户单独授权。

## 9. 下一步候选（都需要用户先确认）
1. **部署 prod**：在 SSM 录入 `/clever-trade/prod/`；可选设置 GitHub secret `ALARM_EMAIL`；决定首次运行时是否复制去重记录；然后开启 `PROD_AUTO_DEPLOY`，或者手动 Run workflow。
2. 德国本地来源（R14），以及西门子的行情和官方信息。
3. 计划内的升级：cdk-nag 3、TypeScript 7、Lambda Python 版本（本地、CI、镜像一起升）。
4. ECR 旧镜像的生命周期规则。
5. 根据用户实际使用 ChatGPT 提示词的效果再调整。

## 10. 下一次会话检查清单
- [ ] 读 `AGENTS.md`；`git status`、`git log origin/dev -5`、`git log origin/main -3`
- [ ] `gh pr list`（包括 Dependabot）；`gh run list --limit 5`（看 staging 部署和每周的 Security 扫描）
- [ ] `aws sso login --profile clever-trade-admin`；`aws cloudformation list-stacks` 确认上面 4 个 stack
- [ ] 改代码前后运行 `scripts/check.sh`
