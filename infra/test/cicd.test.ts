import { test } from "node:test";
import * as assert from "node:assert/strict";
import { App } from "aws-cdk-lib";
import { Template } from "aws-cdk-lib/assertions";
import { CicdStack } from "../lib/cicd-stack";

const template = Template.fromStack(new CicdStack(new App(), "CleverTrade-CICD", {
  env: { account: "123456789012", region: "eu-central-1" }, repo: "owner@1/repo@2",
}));
const roles = template.findResources("AWS::IAM::Role");
const roleNamed = (name: string) => Object.values(roles).find((role: any) => role.Properties.RoleName === name) as any;

test("one GitHub OIDC provider and two deploy roles", () => {
  template.resourceCountIs("AWS::IAM::OIDCProvider", 1);
  template.hasResourceProperties("AWS::IAM::OIDCProvider", { Url: "https://token.actions.githubusercontent.com", ClientIdList: ["sts.amazonaws.com"] });
  assert.equal(Object.keys(roles).length, 2);
});

test("each role trusts only its own branch of the repository", () => {
  for (const [stage, branch] of [["staging", "dev"], ["prod", "main"]]) {
    const condition = roleNamed(`clever-trade-deploy-${stage}`).Properties.AssumeRolePolicyDocument.Statement[0].Condition;
    assert.deepEqual(condition.StringEquals, {
      "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
      "token.actions.githubusercontent.com:sub": `repo:owner@1/repo@2:ref:refs/heads/${branch}`,
    });
  }
});

test("roles get no managed or admin policies; invoke only their own stage", () => {
  const text = JSON.stringify(template.toJSON());
  assert.equal(text.includes("ManagedPolicyArns"), false);
  assert.equal(text.includes("AdministratorAccess"), false);
  assert.equal(text.includes('"Action":"*"'), false);
  const policies = Object.values(template.findResources("AWS::IAM::Policy")) as any[];
  const invoke = (stage: string) => JSON.stringify(policies.find((policy) =>
    JSON.stringify(policy.Properties.Roles).includes(`${stage}DeployRole`)));
  assert.ok(invoke("staging").includes("function:clever-trade-staging-brief"));
  assert.ok(invoke("staging").includes("function:clever-trade-staging-alert"));
  assert.equal(invoke("staging").includes("clever-trade-prod-"), false);
  assert.equal(invoke("staging").includes("*"), false);
  assert.ok(invoke("prod").includes("function:clever-trade-prod-brief"));
});
