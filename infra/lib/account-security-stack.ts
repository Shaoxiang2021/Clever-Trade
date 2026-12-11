import { Stack, StackProps, Tags, aws_accessanalyzer as accessanalyzer, aws_ecr as ecr } from "aws-cdk-lib";
import { Construct } from "constructs";

/**
 * Free, account-wide security findings (no paid services):
 * - ECR BASIC scan on push for every repository, including the CDK image repository
 *   (ENHANCED scanning would enable paid Amazon Inspector, so it is not used).
 * - IAM Access Analyzer, external-access type (free): reports resources such as buckets or
 *   roles that principals outside the account can use. The two GitHub deploy roles are
 *   expected findings, since GitHub's OIDC identities are outside the account.
 */
export class AccountSecurityStack extends Stack {
  constructor(scope: Construct, id: string, props?: StackProps) {
    super(scope, id, props);
    Tags.of(this).add("Project", "Clever-Trade");
    Tags.of(this).add("Env", "account");

    new ecr.CfnRegistryScanningConfiguration(this, "EcrScanOnPush", {
      scanType: "BASIC",
      rules: [{ scanFrequency: "SCAN_ON_PUSH", repositoryFilters: [{ filter: "*", filterType: "WILDCARD" }] }],
    });

    new accessanalyzer.CfnAnalyzer(this, "ExternalAccessAnalyzer", {
      analyzerName: "clever-trade-external-access",
      type: "ACCOUNT",
    });
  }
}
