import { test } from "node:test";
import * as assert from "node:assert/strict";
import * as fs from "fs";
import * as os from "os";
import * as path from "path";
import { App } from "aws-cdk-lib";
import { Match, Template } from "aws-cdk-lib/assertions";
import { CleverTradeStack, CleverTradeStackProps } from "../lib/stack";

const env = { account: "123456789012", region: "eu-central-1" };

function synth(props: Omit<CleverTradeStackProps, "env">, outdir?: string) {
  const app = new App(outdir ? { outdir } : {});
  const stack = new CleverTradeStack(app, `CleverTrade-${props.envName}`, { env, ...props });
  return { app, template: Template.fromStack(stack) };
}

test("staging schedules are off by default; prod schedules are on", () => {
  const staging = synth({ envName: "staging", schedulesEnabled: false }).template;
  const prod = synth({ envName: "prod", schedulesEnabled: true }).template;
  staging.resourceCountIs("AWS::Scheduler::Schedule", 4);
  staging.allResourcesProperties("AWS::Scheduler::Schedule", { State: "DISABLED" });
  prod.allResourcesProperties("AWS::Scheduler::Schedule", { State: "ENABLED", FlexibleTimeWindow: { Mode: "OFF" } });
  prod.hasResourceProperties("AWS::Scheduler::Schedule", {
    Name: "clever-trade-prod-UsBeforeOpen",
    ScheduleExpression: "cron(0 9 ? * MON-FRI *)",
    ScheduleExpressionTimezone: "America/New_York",
    Target: Match.objectLike({ Input: JSON.stringify({ checkpoint: "us_before_open" }) }),
  });
  prod.hasResourceProperties("AWS::Scheduler::Schedule", {
    Name: "clever-trade-prod-XetraAfterOpen", ScheduleExpressionTimezone: "Europe/Berlin",
  });
});

test("two image functions, no retries, no VPC, two-week logs", () => {
  const { template } = synth({ envName: "prod", schedulesEnabled: true });
  template.resourceCountIs("AWS::Lambda::Function", 2);
  template.allResourcesProperties("AWS::Lambda::Function", { PackageType: "Image", Architectures: ["x86_64"] });
  template.hasResourceProperties("AWS::Lambda::Function", {
    FunctionName: "clever-trade-prod-alert",
    ImageConfig: { Command: ["clever_trade.lambda_handler.alert"] },
    Environment: { Variables: Match.objectLike({ SSM_PREFIX: "/clever-trade/prod/" }) },
  });
  template.allResourcesProperties("AWS::Lambda::EventInvokeConfig", { MaximumRetryAttempts: 0 });
  assert.equal(JSON.stringify(template.toJSON()).includes("VpcConfig"), false);
  template.resourceCountIs("AWS::EC2::NatGateway", 0);
  template.allResourcesProperties("AWS::Logs::LogGroup", { RetentionInDays: 14 });
});

test("bucket is private, versioned and kept when the stack is deleted", () => {
  const { template } = synth({ envName: "staging", schedulesEnabled: false });
  template.hasResource("AWS::S3::Bucket", {
    DeletionPolicy: "Retain",
    Properties: Match.objectLike({
      VersioningConfiguration: { Status: "Enabled" },
      PublicAccessBlockConfiguration: { BlockPublicAcls: true, BlockPublicPolicy: true, IgnorePublicAcls: true, RestrictPublicBuckets: true },
    }),
  });
});

test("SSM access is limited to the stack's own environment path", () => {
  const text = JSON.stringify(synth({ envName: "staging", schedulesEnabled: false }).template.toJSON());
  assert.ok(text.includes("parameter/clever-trade/staging\""));
  assert.ok(text.includes("parameter/clever-trade/staging/*"));
  assert.equal(text.includes("parameter/clever-trade/prod"), false);
});

test("budget and email subscriptions only when an alarm address is given", () => {
  const without = synth({ envName: "prod", schedulesEnabled: true, monthlyBudgetUsd: 2 }).template;
  without.resourceCountIs("AWS::Budgets::Budget", 0);
  without.resourceCountIs("AWS::SNS::Subscription", 0);
  without.resourceCountIs("AWS::CloudWatch::Alarm", 2);
  const withEmail = synth({ envName: "prod", schedulesEnabled: true, monthlyBudgetUsd: 2, alarmEmail: "ops@example.test" }).template;
  withEmail.resourceCountIs("AWS::Budgets::Budget", 1);
  withEmail.resourceCountIs("AWS::SNS::Subscription", 1);
  synth({ envName: "staging", schedulesEnabled: false, alarmEmail: "ops@example.test" }).template.resourceCountIs("AWS::Budgets::Budget", 0);
});

test("image build context holds only code and config, never .env or local data", () => {
  const outdir = fs.mkdtempSync(path.join(os.tmpdir(), "cdk-test-"));
  try {
    synth({ envName: "staging", schedulesEnabled: false }, outdir).app.synth();
    const assets = fs.readdirSync(outdir).filter((name) => name.startsWith("asset."));
    assert.equal(assets.length, 1, "both functions share one image");
    const files = fs.readdirSync(path.join(outdir, assets[0])).sort();
    assert.deepEqual(files.filter((name) => !name.startsWith(".dockerignore")),
      ["Dockerfile", "clever_trade", "config", "requirements.txt"]);
  } finally {
    fs.rmSync(outdir, { recursive: true, force: true });
  }
});
