#!/usr/bin/env node
/**
 * Stacks in one account, separated by name prefix and IAM scope:
 *   CleverTrade-Staging  cloud test environment; deployed from the dev branch; schedules off
 *                        unless -c staging_schedules=true (they would share API quotas with prod)
 *   CleverTrade-Prod     production; deployed from main; schedules on
 *   CleverTrade-CICD     GitHub OIDC, two deploy roles and the staging configuration audit role
 *   CleverTrade-AccountSecurity  free account-wide findings: ECR scan on push, IAM Access Analyzer
 * The alarm address is passed with -c alarm_email=... at deploy time, never stored in the repository.
 */
import { App, Aspects } from "aws-cdk-lib";
import { AwsSolutionsChecks } from "cdk-nag";
import { AccountSecurityStack } from "../lib/account-security-stack";
import { CicdStack } from "../lib/cicd-stack";
import { CleverTradeStack } from "../lib/stack";

const app = new App();
const alarmEmail = app.node.tryGetContext("alarm_email") as string | undefined;
const env = { account: process.env.CDK_DEFAULT_ACCOUNT, region: "eu-central-1" };

new CleverTradeStack(app, "CleverTrade-Staging", {
  env,
  envName: "staging",
  schedulesEnabled: app.node.tryGetContext("staging_schedules") === "true",
  alarmEmail,
});
new CleverTradeStack(app, "CleverTrade-Prod", {
  env,
  envName: "prod",
  schedulesEnabled: true,
  alarmEmail,
  monthlyBudgetUsd: 2,
});
// GitHub IDs: owner 88537773, repository 1490348493 (gh api repos/Shaoxiang2021/Clever-Trade).
new CicdStack(app, "CleverTrade-CICD", { env, repo: "Shaoxiang2021@88537773/Clever-Trade@1490348493" });

new AccountSecurityStack(app, "CleverTrade-AccountSecurity", { env });

// AWS Solutions security rules: any unsuppressed finding fails synth, and therefore every deploy.
Aspects.of(app).add(new AwsSolutionsChecks({ verbose: true }));
