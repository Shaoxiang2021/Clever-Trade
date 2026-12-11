# 安全检查

只用免费的工具和 AWS 功能。**任何一项检查失败，staging 和 prod 都不会部署**：两个部署 workflow 都依赖 `Security` 和 `CI`。

## 代码和依赖（`scripts/check.sh`，GitHub Actions 的 `CI` 和 `Security` 都调用它）
本地运行和 CI 完全相同：`scripts/check.sh`（全部），或者 `scripts/check.sh secrets|python|node|image|test`。

运行时机：每个 PR、每次部署前，以及每周一在默认分支上扫描一次，用来发现新公布的漏洞。

| 检查 | 工具 | 失败条件 |
| --- | --- | --- |
| 提交历史里的密钥 | gitleaks（全部历史，输出隐藏具体值） | 发现任何疑似密钥 |
| Python 代码 | bandit | 任何问题（例外必须用 `# nosec <规则>` 标注，并在上一行写明理由） |
| Python 依赖 | pip-audit | 任何已知漏洞 |
| CDK 依赖 | npm audit | moderate 及以上 |
| Lambda 镜像 | Trivy | HIGH/CRITICAL，且已有修复版本 |
| AWS 基础设施 | cdk-nag（AwsSolutions 规则集，在 CDK 测试和每次 synth/deploy 时运行） | 任何没有写明理由的问题 |

供应链：第三方 Action 固定到具体提交（SHA），扫描工具的镜像固定到摘要（digest）。Dependabot 每周向 `dev` 提更新 PR，覆盖 pip、npm、Actions 和 Docker。以下大版本升级会被忽略，需要时作为单独任务处理：`@types/node`（要和 workflow 使用的 Node 22 保持一致）、`typescript`、`cdk-nag`、Lambda 基础镜像的 Python 版本（要和本地开发、CI 保持一致）。

合并 Dependabot PR 前，先核对固定的 Action SHA 确实对应官方仓库的版本标签：`gh api repos/<owner>/<action>/commits/<tag> -q .sha`。

## AWS 账号（`CleverTrade-AccountSecurity` stack）
- **ECR 推送时扫描**（BASIC，免费）：每个新镜像都会扫描，结果在 ECR 控制台的镜像详情里查看。
- **IAM Access Analyzer**（外部访问，免费）：列出账号外部可以使用的资源。下面 3 个是**预期**的结果：
  - `clever-trade-deploy-staging`、`clever-trade-deploy-prod`：由 GitHub OIDC 使用，只认带 ID 的仓库和对应分支；
  - `AWSReservedSSO_AdministratorAccess_*`：IAM Identity Center 登录时用的角色。

  其他任何新的结果，比如公开的 S3 桶，都要检查。查看：
  ```bash
  aws accessanalyzer list-findings-v2 --analyzer-arn \
    arn:aws:access-analyzer:eu-central-1:<账号 ID>:analyzer/clever-trade-external-access \
    --query 'findings[?status==`ACTIVE`].[resourceType,resource]'
  ```
- 没有开启的付费服务：Security Hub（需要 AWS Config）、Amazon Inspector、GuardDuty、ECR 增强扫描、Access Analyzer 未使用访问分析。

## 已经修复的问题（2026-12-11 首次扫描）
| 来源 | 问题 | 处理 |
| --- | --- | --- |
| bandit B314/B405 | 用 `xml.etree` 解析外部 RSS 和 XML，可能受到实体展开等 XML 攻击 | 改用 defusedxml |
| bandit B310 | `urlopen` 没有限制协议，可能被引向 `file:` 等 | `http_get` 只允许 https，重定向也必须是 https |
| Trivy | Lambda 基础镜像有 30 个高危系统包漏洞（glibc、sqlite、rpm、krb5…） | 构建时升级到最新的 Amazon Linux 发布版本 |
| npm audit | aws-cdk-lib 依赖的 minimatch（低危） | `npm audit fix` |
| cdk-nag | 权限过宽：S3 可删除和列出全部对象、托管日志策略、调用所有函数版本、部署角色使用通配符；SNS 没有强制 TLS | 收紧到具体的对象、日志组和函数；SNS 开启 enforceSSL |

## 写明理由后放行的 cdk-nag 规则
- `AwsSolutions-IAM5`：SSM `/clever-trade/<env>/*`（读取本环境路径下的参数）、`kms:Decrypt` 资源为 `*`（aws/ssm 密钥的 ARN 在部署前无法得知，已用条件限制为只能通过 SSM 解密）、本函数日志组下的日志流、`reports/*` 下带日期的存档文件。
- `AwsSolutions-S1`：数据桶没开访问日志（只有本 stack 的两个函数能访问；开日志要再建一个桶）。
