# 云部署手册（AWS CDK）

设计和费用见 [docs/plans/2026-12-11-cloud-deployment-plan.md](plans/2026-12-11-cloud-deployment-plan.md)。
**每一次部署（dev 和 prod 分开）都要先得到用户的明确批准。**

区域：`eu-central-1`（法兰克福）。两个 stack：`CleverTrade-dev`、`CleverTrade-prod`，资源名分别以 `clever-trade-dev-`、`clever-trade-prod-` 开头。

## 0. 前提
- 本机已有：AWS CLI v2、Node.js 22、Docker（用于构建 Lambda 镜像）。
- CDK 代码在 `infra/`（TypeScript）；Lambda 代码是仓库里的 Python 包 `clever_trade/`。
- 本地检查（不连接 AWS）：
  ```bash
  cd infra && npm ci && npm test          # 基础设施测试
  cd .. && .venv/bin/python -m unittest discover -s tests
  ```

## 1. 登录 AWS（推荐 IAM Identity Center，不建长期密钥）
```bash
aws configure sso --profile clever-trade     # 按提示在浏览器登录
aws sts get-caller-identity --profile clever-trade
export AWS_PROFILE=clever-trade
```
以后登录过期了，运行 `aws sso login --profile clever-trade`。

## 2. CDK bootstrap（每个账号和区域只做一次）
```bash
cd infra && npm ci && npm run build
npx cdk bootstrap aws://<账号 ID>/eu-central-1
```
它会创建一个 `CDKToolkit` stack（一个 S3 桶和一个 ECR 仓库，用来放部署文件和镜像），每月几美分。

## 3. 录入密钥到 SSM（dev 和 prod 各一套）
变量名和本地 `.env` 相同，路径为 `/clever-trade/<env>/<变量名>`。用下面的方式输入，值**不会**留在 shell 历史里，也不要贴到聊天中：
```bash
ENV=dev
for NAME in SEC_USER_AGENT TWELVE_DATA_API_KEY SMTP_USER SMTP_APP_PASSWORD MAIL_TO; do
  read -rsp "$NAME: " VALUE; echo
  aws ssm put-parameter --name "/clever-trade/$ENV/$NAME" --type SecureString --value "$VALUE" --overwrite >/dev/null
done
unset VALUE
```
可选：`MAIL_FROM`、`SMTP_HOST`、`SMTP_PORT`。查看已录入的变量名（不显示值）：
```bash
aws ssm get-parameters-by-path --path /clever-trade/dev/ --query 'Parameters[].Name'
```

## 4. 部署 dev（需批准）
```bash
cd infra
npx cdk diff CleverTrade-dev -c alarm_email=<告警邮箱>
npx cdk deploy CleverTrade-dev -c alarm_email=<告警邮箱>
```
- 告警邮箱只在命令行传入，不写进仓库。部署后 AWS 会发一封订阅确认邮件，需要点确认。
- dev 的定时任务默认**关闭**。要临时打开：加 `-c dev_schedules=true` 再部署一次。

## 5. 在 dev 上测试
```bash
invoke() { aws lambda invoke --function-name "$1" --cli-binary-format raw-in-base64-out --payload "$2" /dev/stdout; echo; }
invoke clever-trade-dev-brief '{"demo": true}'     # 虚构数据，不联网、不发信
invoke clever-trade-dev-brief '{"dry_run": true}'  # 真实数据，只生成 .eml 预览，存到 S3 reports/
invoke clever-trade-dev-alert '{"dry_run": true}'  # SEC 即时提醒预览
invoke clever-trade-dev-brief '{}'                 # 真实发送一封（需批准）
```
日志：`aws logs tail /aws/lambda/clever-trade-dev-brief --since 1h`。
生成的文件：`aws s3 ls s3://<桶名>/reports/ --recursive`（桶名见 `cdk deploy` 的输出或 S3 控制台）。

## 6. 部署 prod（需批准，且只从 `main` 部署）
```bash
git switch main && git pull
cd infra && npm ci && npx cdk deploy CleverTrade-prod -c alarm_email=<告警邮箱>
```
prod 的定时任务立即生效，并创建月预算告警（USD 2；实际费用超过 80% 或预测超过 100% 时发邮件）。

**第一次运行**：新的 S3 去重记录是空的，所以第一次 SEC 提醒会把最近 24 小时的 8-K 和 Form 4 都当作新文件发一次，第一封简报也会把窗口内所有条目当作新条目。想避免，可以先把本地记录复制上去：
```bash
aws s3 cp data/state/seen.json s3://<prod 桶名>/state/seen.json
```

## 7. 暂停、回滚、删除
- **立即停止发信**：EventBridge 控制台 → Scheduler → Schedules → 选中 `clever-trade-prod-*` → Disable。
- **回滚代码**：切到上一个版本的提交，重新 `npx cdk deploy`。
- **删除**：`npx cdk destroy CleverTrade-dev`。S3 桶设为保留，不会被删除（去重记录和历史报告都在）；确实不要了，再到 S3 控制台手动清空并删除。

## 告警说明
- `clever-trade-<env>-BriefFailed`：简报运行失败（所有来源都失败，或者邮件发不出去）。
- `clever-trade-<env>-AlertsFailing`：SEC 提醒连续 45 分钟失败。
- 告警只在状态变化时发邮件，不会每 5 分钟重复。
