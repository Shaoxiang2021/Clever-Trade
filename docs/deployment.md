# 云部署手册（AWS CDK + GitHub Actions）

设计和费用见 [docs/plans/2026-12-11-cloud-deployment-plan.md](plans/2026-12-11-cloud-deployment-plan.md)。

## 环境
一个 AWS 账号（区域 `eu-central-1`），靠名字前缀和 IAM 权限隔离：

| 环境 | 在哪里 | 对应分支 | 部署方式 | 定时任务 |
| --- | --- | --- | --- | --- |
| local | 自己的电脑 | `feature/*` | — | — |
| staging | `CleverTrade-Staging`，资源 `clever-trade-staging-*`，密钥 `/clever-trade/staging/` | `dev` | 自动部署、冒烟测试和 Prowler 配置检查 | **关闭**（会和 prod 抢同一个免费 API 额度） |
| prod | `CleverTrade-Prod`，资源 `clever-trade-prod-*`，密钥 `/clever-trade/prod/` | `main` | 合并到 `main` 后，**仅当仓库变量 `PROD_AUTO_DEPLOY=true` 时**自动部署；默认关闭 | 开启 |

`CleverTrade-CICD` 管理 GitHub OIDC。部署角色分别绑定 `dev` 和 `main`。Prowler 的独立只读角色 `clever-trade-audit-staging` 绑定 `dev`。工作流使用短期凭据。

staging 发出的邮件标题带 `[STAGING]`。

## GitHub Actions
| Workflow | 触发 | 做什么 |
| --- | --- | --- |
| `CI` | 每个 PR | Python 测试、CDK 测试（不连接 AWS，包括 cdk-nag） |
| `Security` | 每个 PR、每次部署前、每周一 | gitleaks、bandit、pip-audit、npm audit、Trivy，详见 [docs/security.md](security.md) |
| `Deploy staging` | push 到 `dev`（也就是 PR 合并后） | 测试和安全检查 → 部署 staging → `scripts/smoke-test.sh staging` → Prowler |
| `Deploy prod` | push 到 `main` | 只有 `PROD_AUTO_DEPLOY` 为 `true` 时才运行：测试和安全检查 → 部署 prod → 冒烟测试。在 `main` 上手动点 “Run workflow” 也会部署 |

冒烟测试依次运行：demo、真实数据 dry run、SEC 提醒 dry run。**它们不发邮件**，SSM 里缺密钥时会失败。

仓库设置（Settings → Secrets and variables → Actions）：
- 变量 `AWS_ACCOUNT_ID`：AWS 账号 ID。
- 变量 `PROD_AUTO_DEPLOY`：`false`（默认）或 `true`。开启 prod 自动部署：`gh variable set PROD_AUTO_DEPLOY --body true`。
- Secret `ALARM_EMAIL`（可选）：prod 告警和预算告警的收件邮箱。不设置就不会建邮件订阅和预算告警。

## 首次设置（只做一次，用管理员身份在本机运行）
```bash
aws sso login --profile clever-trade-admin
export AWS_PROFILE=clever-trade-admin
cd infra && npm ci && npm run build
npx cdk bootstrap aws://<账号 ID>/eu-central-1        # 已完成
npx cdk deploy CleverTrade-AccountSecurity             # ECR 推送扫描、Access Analyzer（免费）
gh variable set AWS_ACCOUNT_ID --body <账号 ID>
gh variable set PROD_AUTO_DEPLOY --body false
```

### 初始化 Prowler 的只读角色

第一次设置时，先按下文手动部署 staging，取得已部署数据桶的物理名称。对已有 staging 的账号，在合并启用扫描的 PR 前，用管理员身份更新 `CleverTrade-CICD`。仅接受同一账号、法兰克福区域的 `CleverTrade-Staging` stack 中唯一的 S3 桶。

```bash
aws cloudformation list-stack-resources \
  --region eu-central-1 --stack-name CleverTrade-Staging \
  --query "StackResourceSummaries[?ResourceType=='AWS::S3::Bucket'].PhysicalResourceId" \
  --output text
```

将核对过的物理名称作为 `StagingAuditBucketName` 参数更新 `CleverTrade-CICD`。若 staging 桶被替换，按同样步骤更新角色的桶权限。缺少角色或桶权限时，冒烟测试后的扫描会标记失败。实际部署需单独审批。

## 录入密钥（每个环境一套）
变量：`SEC_USER_AGENT`、`TWELVE_DATA_API_KEY`、`SMTP_USER`、`SMTP_APP_PASSWORD`、`MAIL_TO`，可选 `MAIL_FROM`、`SMTP_HOST`、`SMTP_PORT`。值和本地 `.env` 相同。

**用 Console**：区域选法兰克福 → Systems Manager → Parameter Store → Create parameter：
- Name 填 `/clever-trade/<staging|prod>/<变量名>`；
- Tier 选 Standard，Type 选 SecureString，Data type 选 text，KMS key 用默认的 `alias/aws/ssm`；
- 值两边不要加引号。

**用命令行**（值不会显示，也不会留在命令历史里）：
```bash
ENV=staging
for NAME in SEC_USER_AGENT TWELVE_DATA_API_KEY SMTP_USER SMTP_APP_PASSWORD MAIL_TO; do
  read -rsp "$NAME: " VALUE; echo
  aws ssm put-parameter --name "/clever-trade/$ENV/$NAME" --type SecureString --value "$VALUE" --overwrite >/dev/null && echo "  saved"
done
unset VALUE
aws ssm get-parameters-by-path --path "/clever-trade/$ENV/" --query 'Parameters[].Name'   # 只列名字
```

## 手动部署和测试（本机，管理员身份）
```bash
cd infra
npx cdk diff CleverTrade-Staging
npx cdk deploy CleverTrade-Staging
cd .. && scripts/smoke-test.sh staging        # 不发信
aws lambda invoke --function-name clever-trade-staging-brief --cli-binary-format raw-in-base64-out \
  --payload '{}' /dev/stdout                  # 真实发一封（带 [STAGING]）
```
日志：`aws logs tail /aws/lambda/clever-trade-staging-brief --since 1h`。
生成的文件在该环境 S3 桶的 `reports/年/月/日/` 下。

## prod
- 只从 `main` 部署：可以开启 `PROD_AUTO_DEPLOY` 自动部署，或者在 GitHub 上手动 Run workflow，或者本机运行 `npx cdk deploy CleverTrade-Prod -c alarm_email=<邮箱>`。
- **第一次运行**：新的 S3 去重记录是空的，所以第一次 SEC 提醒会把最近 24 小时的 8-K 和 Form 4 都发一次。想避免，可以先复制本地记录：`aws s3 cp data/state/seen.json s3://<prod 桶名>/state/seen.json`。

## 暂停、回滚、删除
- **立即停止发信**：EventBridge 控制台 → Scheduler → Schedules → 选中 `clever-trade-prod-*` → Disable。
- **停止自动部署**：`gh variable set PROD_AUTO_DEPLOY --body false`。
- **回滚**：revert 有问题的提交并合并；或者本机切到上一个版本，再运行 `npx cdk deploy`。
- **删除**：`npx cdk destroy CleverTrade-Staging`。S3 桶设为保留，不会被删除；确实不要了，到 S3 控制台手动清空并删除。

## 费用和清理
- 云资源费用沿用原估算每月 €0.1–0.5。Prowler 使用现有 GitHub runner 和 AWS 只读配置读取。公开仓库的标准 GitHub-hosted runner 分钟免费。[GitHub Actions 计费说明](https://docs.github.com/en/actions/concepts/billing-and-usage)
- 每次 Python 代码变化都会往 CDK 的 ECR 仓库推一个新镜像，旧镜像不会自动删除。偶尔用 ECR 控制台删掉旧镜像，或者设一条生命周期规则，比如只保留最近 10 个。

## 告警
- `clever-trade-<env>-BriefFailed`：简报运行失败（所有来源都失败，或者邮件发不出去）。
- `clever-trade-<env>-AlertsFailing`：SEC 提醒连续 45 分钟失败。
- 告警只在状态变化时发邮件。
