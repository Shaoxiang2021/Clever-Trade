#!/usr/bin/env node
/**
 * Two independent stacks in one account: CleverTrade-dev (schedules off unless
 * -c dev_schedules=true) and CleverTrade-prod. Deploy one at a time, e.g.
 *   npx cdk deploy CleverTrade-dev -c alarm_email=you@example.com
 * The alarm address is passed at deploy time and never stored in the repository.
 */
import { App } from "aws-cdk-lib";
import { CleverTradeStack } from "../lib/stack";

const app = new App();
const alarmEmail = app.node.tryGetContext("alarm_email") as string | undefined;
const env = { account: process.env.CDK_DEFAULT_ACCOUNT, region: "eu-central-1" };

new CleverTradeStack(app, "CleverTrade-dev", {
  env,
  envName: "dev",
  schedulesEnabled: app.node.tryGetContext("dev_schedules") === "true",
  alarmEmail,
});
new CleverTradeStack(app, "CleverTrade-prod", {
  env,
  envName: "prod",
  schedulesEnabled: true,
  alarmEmail,
  monthlyBudgetUsd: 2,
});
