import { ArnFormat, CfnParameter, Duration, Stack, StackProps, Tags, aws_iam as iam } from "aws-cdk-lib";
import { NagSuppressions } from "cdk-nag";
import { Construct } from "constructs";

export interface CicdStackProps extends StackProps {
  /**
   * The repository as GitHub writes it in the OIDC subject claim. This repository's tokens use
   * immutable IDs, "owner@ownerId/name@repoId" (seen in CloudTrail), so a renamed or re-created
   * account or repository with the same name cannot assume the roles.
   */
  repo: string;
}

/** Which branch may deploy which stage. */
export const DEPLOY_BRANCHES = { staging: "dev", prod: "main" } as const;

/**
 * GitHub Actions deploys through OIDC: no AWS keys are stored in GitHub. Each role can only be
 * assumed by a workflow running on its own branch, may only use the CDK bootstrap roles to
 * deploy, and may only invoke its own stage's functions for smoke tests.
 */
export class CicdStack extends Stack {
  constructor(scope: Construct, id: string, props: CicdStackProps) {
    super(scope, id, props);
    Tags.of(this).add("Project", "Clever-Trade");
    Tags.of(this).add("Env", "cicd");

    const provider = new iam.CfnOIDCProvider(this, "GitHubOidc", {
      url: "https://token.actions.githubusercontent.com",
      clientIdList: ["sts.amazonaws.com"],
    });

    const cdkRoles = ["deploy", "file-publishing", "image-publishing", "lookup"].map(
      (kind) => `arn:${this.partition}:iam::${this.account}:role/cdk-hnb659fds-${kind}-role-${this.account}-${this.region}`,
    );
    for (const [stage, branch] of Object.entries(DEPLOY_BRANCHES)) {
      const role = new iam.Role(this, `${stage}DeployRole`, {
        roleName: `clever-trade-deploy-${stage}`,
        description: `GitHub Actions on ${props.repo}@${branch} deploys CleverTrade ${stage}`,
        maxSessionDuration: Duration.hours(1),
        assumedBy: new iam.WebIdentityPrincipal(provider.attrArn, {
          StringEquals: {
            "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
            "token.actions.githubusercontent.com:sub": `repo:${props.repo}:ref:refs/heads/${branch}`,
          },
        }),
      });
      role.addToPolicy(new iam.PolicyStatement({ actions: ["sts:AssumeRole", "sts:TagSession"], resources: cdkRoles }));
      role.addToPolicy(new iam.PolicyStatement({
        actions: ["lambda:InvokeFunction"], // smoke tests of this stage only
        resources: ["brief", "alert"].map((handler) => this.formatArn({
          service: "lambda", resource: "function", resourceName: `clever-trade-${stage}-${handler}`, arnFormat: ArnFormat.COLON_RESOURCE_NAME,
        })),
      }));
    }

    const auditRole = new iam.Role(this, "StagingAuditRole", {
      roleName: "clever-trade-audit-staging",
      description: "Read-only access to the staging configuration used by Prowler",
      maxSessionDuration: Duration.hours(1),
      assumedBy: new iam.WebIdentityPrincipal(provider.attrArn, {
        StringEquals: {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": `repo:${props.repo}:ref:refs/heads/dev`,
        },
      }),
    });
    const stagingStackArn = this.formatArn({
      service: "cloudformation", resource: "stack", resourceName: "CleverTrade-Staging/*",
    });
    const auditBucket = new CfnParameter(this, "StagingAuditBucketName", {
      type: "String",
      allowedPattern: "[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]",
      description: "Physical name of the data bucket in the deployed CleverTrade-Staging stack",
    });
    const bucketArn = this.formatArn({
      service: "s3", region: "", account: "", resource: auditBucket.valueAsString,
    });
    auditRole.addToPolicy(new iam.PolicyStatement({
      actions: ["cloudformation:ListStackResources"],
      resources: [stagingStackArn],
    }));
    auditRole.addToPolicy(new iam.PolicyStatement({
      actions: ["s3:GetBucketPublicAccessBlock", "s3:GetEncryptionConfiguration"],
      resources: [bucketArn],
      conditions: { StringEquals: { "s3:ResourceAccount": this.account } },
    }));
    auditRole.addToPolicy(new iam.PolicyStatement({
      actions: ["lambda:GetFunctionConcurrency", "lambda:GetPolicy", "lambda:GetFunctionUrlConfig"],
      resources: ["brief", "alert"].map((handler) => this.formatArn({
        service: "lambda", resource: "function", resourceName: `clever-trade-staging-${handler}`,
        arnFormat: ArnFormat.COLON_RESOURCE_NAME,
      })),
    }));
    NagSuppressions.addResourceSuppressions(auditRole, [
      { id: "AwsSolutions-IAM5", reason: "The wildcard is the CloudFormation-generated stack ID for CleverTrade-Staging only.",
        appliesTo: [`Resource::arn:<AWS::Partition>:cloudformation:${this.region}:${this.account}:stack/CleverTrade-Staging/*`] },
    ], true);
  }
}
