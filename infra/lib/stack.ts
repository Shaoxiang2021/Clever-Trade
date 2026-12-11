import * as path from "path";
import {
  Duration, RemovalPolicy, Stack, StackProps, Tags,
  aws_budgets as budgets,
  aws_cloudwatch as cloudwatch,
  aws_cloudwatch_actions as actions,
  aws_ecr_assets as ecrAssets,
  aws_iam as iam,
  aws_lambda as lambda,
  aws_logs as logs,
  aws_s3 as s3,
  aws_scheduler as scheduler,
  aws_sns as sns,
  aws_sns_subscriptions as subscriptions,
} from "aws-cdk-lib";
import { NagSuppressions } from "cdk-nag";
import { Construct } from "constructs";

export interface CleverTradeStackProps extends StackProps {
  envName: "staging" | "prod";
  schedulesEnabled: boolean;
  alarmEmail?: string;
  monthlyBudgetUsd?: number;
}

/** Briefs at three checkpoints and SEC instant alerts. Read-only: no brokerage access. */
export const SCHEDULES = [
  // Briefs: the Lambda skips checkpoints the exchange calendar does not schedule (holidays).
  { id: "XetraAfterOpen", fn: "brief", cron: "cron(30 9 ? * MON-FRI *)", tz: "Europe/Berlin", input: { checkpoint: "xetra_after_open" } },
  { id: "UsBeforeOpen", fn: "brief", cron: "cron(0 9 ? * MON-FRI *)", tz: "America/New_York", input: { checkpoint: "us_before_open" } },
  { id: "UsAfterOpen", fn: "brief", cron: "cron(0 10 ? * MON-FRI *)", tz: "America/New_York", input: { checkpoint: "us_after_open" } },
  // SEC instant alerts every 5 minutes, 08:00-19:55 New York time (covers after-close 8-Ks).
  { id: "SecAlerts", fn: "alert", cron: "cron(0/5 8-19 ? * MON-FRI *)", tz: "America/New_York", input: {} },
] as const;

export class CleverTradeStack extends Stack {
  constructor(scope: Construct, id: string, props: CleverTradeStackProps) {
    super(scope, id, props);
    const name = `clever-trade-${props.envName}`;
    Tags.of(this).add("Project", "Clever-Trade");
    Tags.of(this).add("Env", props.envName);

    const bucket = new s3.Bucket(this, "Data", {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      versioned: true, // the sent-items record can be restored after a bad write
      removalPolicy: RemovalPolicy.RETAIN,
      lifecycleRules: [
        { prefix: "reports/", expiration: Duration.days(90) },
        { noncurrentVersionExpiration: Duration.days(30) },
      ],
    });
    NagSuppressions.addResourceSuppressions(bucket, [{
      id: "AwsSolutions-S1",
      reason: "Private bucket used only by this stack's two functions; access logs would need a second bucket for little value.",
    }]);

    const ssmPrefix = `/clever-trade/${props.envName}/`;
    const environment = {
      APP_ENV: props.envName,
      STATE_URI: `s3://${bucket.bucketName}/state/seen.json`,
      ARCHIVE_URI: `s3://${bucket.bucketName}/reports/`,
      SSM_PREFIX: ssmPrefix,
    };
    const repoRoot = path.join(__dirname, "..", "..", ".."); // dist/lib -> repository root
    const image = (handler: string) =>
      lambda.DockerImageCode.fromImageAsset(repoRoot, {
        cmd: [`clever_trade.lambda_handler.${handler}`],
        platform: ecrAssets.Platform.LINUX_AMD64,
      });

    const makeFunction = (handler: "brief" | "alert", memoryMb: number, timeout: Duration) => {
      const logGroup = new logs.LogGroup(this, `${handler}Logs`, {
        logGroupName: `/aws/lambda/${name}-${handler}`,
        retention: logs.RetentionDays.TWO_WEEKS,
        removalPolicy: RemovalPolicy.DESTROY,
      });
      // Own role instead of AWSLambdaBasicExecutionRole, which may write to any log group.
      const role = new iam.Role(this, `${handler}Role`, {
        assumedBy: new iam.ServicePrincipal("lambda.amazonaws.com"),
        description: `Clever-Trade ${props.envName} ${handler} function`,
      });
      logGroup.grantWrite(role);
      const fn = new lambda.DockerImageFunction(this, `${handler}Function`, {
        functionName: `${name}-${handler}`,
        code: image(handler),
        architecture: lambda.Architecture.X86_64,
        memorySize: memoryMb,
        timeout,
        environment,
        logGroup,
        role,
        retryAttempts: 0, // a retried run could send the same email twice
      });
      // S3: read and (conditionally) write the sent-items record, add archive files. No delete, no other keys.
      role.addToPolicy(new iam.PolicyStatement({
        actions: ["s3:GetObject", "s3:PutObject"],
        resources: [bucket.arnForObjects("state/seen.json")],
      }));
      role.addToPolicy(new iam.PolicyStatement({ actions: ["s3:PutObject"], resources: [bucket.arnForObjects("reports/*")] }));
      // Without ListBucket a missing record reads as AccessDenied instead of NoSuchKey (first run).
      role.addToPolicy(new iam.PolicyStatement({ actions: ["s3:ListBucket"], resources: [bucket.bucketArn] }));
      role.addToPolicy(new iam.PolicyStatement({
        actions: ["ssm:GetParametersByPath"],
        // SSM checks the path as requested ("/clever-trade/<env>/", trailing slash), so allow both forms.
        resources: [`clever-trade/${props.envName}`, `clever-trade/${props.envName}/*`].map((resourceName) =>
          this.formatArn({ service: "ssm", resource: "parameter", resourceName })),
      }));
      role.addToPolicy(new iam.PolicyStatement({
        actions: ["kms:Decrypt"],
        resources: ["*"],
        conditions: { StringEquals: { "kms:ViaService": `ssm.${this.region}.amazonaws.com` } },
      }));
      NagSuppressions.addResourceSuppressions(role, [
        { id: "AwsSolutions-IAM5", reason: "Log streams are created at run time under the function's own log group.",
          appliesTo: [{ regex: "/^Resource::<.*Logs.*\\.Arn>:\\*$/g" }] },
        { id: "AwsSolutions-IAM5", reason: "Archive files get dated names under reports/ only.",
          appliesTo: [{ regex: "/^Resource::<Data.*\\.Arn>\\/reports\\/\\*$/g" }] },
        { id: "AwsSolutions-IAM5", reason: "GetParametersByPath reads the parameters under this environment's own path only.",
          appliesTo: [`Resource::arn:<AWS::Partition>:ssm:${this.region}:${this.account}:parameter/clever-trade/${props.envName}/*`] },
        { id: "AwsSolutions-IAM5", reason: "The aws/ssm key ARN is unknown at synth time; Decrypt is limited by kms:ViaService to SSM in this region.",
          appliesTo: ["Resource::*"] },
      ], true);
      return fn;
    };
    const functions = {
      brief: makeFunction("brief", 1024, Duration.minutes(3)),
      alert: makeFunction("alert", 512, Duration.minutes(1)),
    };

    const schedulerRole = new iam.Role(this, "SchedulerRole", {
      assumedBy: new iam.ServicePrincipal("scheduler.amazonaws.com"),
    });
    // Invoke the functions themselves only (grantInvoke would also allow every version, "<arn>:*").
    schedulerRole.addToPolicy(new iam.PolicyStatement({
      actions: ["lambda:InvokeFunction"],
      resources: Object.values(functions).map((fn) => fn.functionArn),
    }));
    for (const item of SCHEDULES) {
      new scheduler.CfnSchedule(this, item.id, {
        name: `${name}-${item.id}`,
        scheduleExpression: item.cron,
        scheduleExpressionTimezone: item.tz,
        flexibleTimeWindow: { mode: "OFF" },
        state: props.schedulesEnabled ? "ENABLED" : "DISABLED",
        target: {
          arn: functions[item.fn].functionArn,
          roleArn: schedulerRole.roleArn,
          input: JSON.stringify(item.input),
          retryPolicy: { maximumRetryAttempts: 0, maximumEventAgeInSeconds: 300 },
        },
      });
    }

    const topic = new sns.Topic(this, "Alarms", { topicName: `${name}-alarms`, enforceSSL: true });
    if (props.alarmEmail) topic.addSubscription(new subscriptions.EmailSubscription(props.alarmEmail));
    const alarm = (id: string, fn: lambda.IFunction, period: Duration, periods: number, description: string) => {
      const created = new cloudwatch.Alarm(this, id, {
        alarmName: `${name}-${id}`,
        alarmDescription: description,
        metric: fn.metricErrors({ period, statistic: "Sum" }),
        threshold: 1,
        evaluationPeriods: periods,
        datapointsToAlarm: periods,
        comparisonOperator: cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
        treatMissingData: cloudwatch.TreatMissingData.NOT_BREACHING,
      });
      created.addAlarmAction(new actions.SnsAction(topic));
    };
    alarm("BriefFailed", functions.brief, Duration.hours(1), 1, "A brief failed: every source failed or the email could not be sent.");
    alarm("AlertsFailing", functions.alert, Duration.minutes(15), 3, "SEC alert checks have been failing for 45 minutes.");

    if (props.monthlyBudgetUsd && props.alarmEmail) {
      const subscribers = [{ subscriptionType: "EMAIL", address: props.alarmEmail }];
      new budgets.CfnBudget(this, "MonthlyBudget", {
        budget: {
          budgetName: "clever-trade-monthly",
          budgetType: "COST",
          timeUnit: "MONTHLY",
          budgetLimit: { amount: props.monthlyBudgetUsd, unit: "USD" },
        },
        notificationsWithSubscribers: [
          { notification: { notificationType: "ACTUAL", comparisonOperator: "GREATER_THAN", threshold: 80, thresholdType: "PERCENTAGE" }, subscribers },
          { notification: { notificationType: "FORECASTED", comparisonOperator: "GREATER_THAN", threshold: 100, thresholdType: "PERCENTAGE" }, subscribers },
        ],
      });
    }
  }
}
