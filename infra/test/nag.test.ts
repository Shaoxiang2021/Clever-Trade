import { test } from "node:test";
import * as assert from "node:assert/strict";
import { App, Aspects, Stack } from "aws-cdk-lib";
import { Annotations, Match, Template } from "aws-cdk-lib/assertions";
import { AwsSolutionsChecks } from "cdk-nag";
import { AccountSecurityStack } from "../lib/account-security-stack";
import { CicdStack } from "../lib/cicd-stack";
import { CleverTradeStack } from "../lib/stack";

const env = { account: "123456789012", region: "eu-central-1" };

function findings(stack: Stack) {
  const annotations = Annotations.fromStack(stack);
  return [...annotations.findError("*", Match.stringLikeRegexp("AwsSolutions-.*")),
          ...annotations.findWarning("*", Match.stringLikeRegexp("AwsSolutions-.*"))]
    .map((finding) => `${finding.id}: ${String(finding.entry.data).split("\n")[0]}`);
}

test("no unsuppressed AWS Solutions (cdk-nag) findings in any stack", () => {
  const app = new App();
  const stacks = [
    new CleverTradeStack(app, "Staging", { env, envName: "staging", schedulesEnabled: false }),
    new CleverTradeStack(app, "Prod", { env, envName: "prod", schedulesEnabled: true, alarmEmail: "ops@example.test", monthlyBudgetUsd: 2 }),
    new CicdStack(app, "Cicd", { env, repo: "owner@1/repo@2" }),
    new AccountSecurityStack(app, "Account", { env }),
  ];
  Aspects.of(app).add(new AwsSolutionsChecks());
  for (const stack of stacks) assert.deepEqual(findings(stack), [], stack.stackName);
});

test("functions may not delete objects or use the broad managed logging policy", () => {
  const stack = new CleverTradeStack(new App(), "Prod", { env, envName: "prod", schedulesEnabled: true });
  const template = JSON.stringify(Template.fromStack(stack).toJSON());
  assert.equal(template.includes("s3:DeleteObject"), false);
  assert.equal(template.includes("AWSLambdaBasicExecutionRole"), false);
  assert.ok(template.includes("state/seen.json"));
});

test("account security uses only the free options", () => {
  const template = Template.fromStack(new AccountSecurityStack(new App(), "Account", { env }));
  template.hasResourceProperties("AWS::ECR::RegistryScanningConfiguration", { ScanType: "BASIC" });
  template.hasResourceProperties("AWS::AccessAnalyzer::Analyzer", { Type: "ACCOUNT" });
  assert.equal(JSON.stringify(template.toJSON()).includes("ENHANCED"), false);
  assert.equal(JSON.stringify(template.toJSON()).includes("UNUSED_ACCESS"), false); // paid analyzer type
});
