import * as cdk from 'aws-cdk-lib';
import { Construct } from 'constructs';
import * as codebuild from 'aws-cdk-lib/aws-codebuild';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as sfn from 'aws-cdk-lib/aws-stepfunctions';
import * as tasks from 'aws-cdk-lib/aws-stepfunctions-tasks';

export interface PipelineProps {
  invokeStageFn: lambda.IFunction;
  gateFn: lambda.IFunction;
  statusFn: lambda.IFunction;
  verifyFn: lambda.IFunction;
  prepareBuildFn: lambda.IFunction;
  /** Sandbox with no AWS permissions: runs agent-written code (install, build, test, synth). */
  buildProject: codebuild.IProject;
  /** Trusted: checks the synthesized assembly and deploys it; runs no generated code. */
  deployProject: codebuild.IProject;
}

const JP = sfn.JsonPath;

/**
 * The run workflow: one execution per brief.
 *
 * requirements -> [spec gate] -> architecture -> [architecture gate] -> develop
 *   -> review <-> fix (up to maxFixRounds) -> [deploy gate]
 *   -> build+test+synth (sandbox) -> check+deploy (trusted) <-> fix
 *   -> verify -> succeeded
 *
 * Agent stages run on AgentCore Runtime and report back with the task token, so a stage can run
 * far longer than a Lambda function could wait.
 */
export class RunPipeline extends Construct {
  readonly stateMachine: sfn.StateMachine;

  constructor(scope: Construct, id: string, props: PipelineProps) {
    super(scope, id);

    const status = (sid: string, fields: Record<string, unknown>) =>
      new tasks.LambdaInvoke(this, sid, {
        lambdaFunction: props.statusFn,
        payload: sfn.TaskInput.fromObject({ runId: JP.stringAt('$.runId'), ...fields }),
        resultPath: JP.DISCARD,
      });

    const markFailed = status('MarkFailed', {
      status: 'FAILED',
      stage: 'failed',
      message: 'The run stopped because a step failed. See the error for details.',
      error: JP.stringAt('$.error.Cause'),
    }).next(new sfn.Fail(this, 'RunFailed', { error: 'RunFailed' }));

    const stage = (sid: string, name: string, params: Record<string, unknown>, resultPath: string) => {
      const task = new tasks.LambdaInvoke(this, sid, {
        lambdaFunction: props.invokeStageFn,
        integrationPattern: sfn.IntegrationPattern.WAIT_FOR_TASK_TOKEN,
        payload: sfn.TaskInput.fromObject({
          stage: name,
          runId: JP.stringAt('$.runId'),
          taskToken: JP.taskToken,
          params,
        }),
        resultPath,
        taskTimeout: sfn.Timeout.duration(cdk.Duration.hours(2)),
      });
      // One retry covers model throttling and transient runtime errors.
      task.addRetry({ errors: ['States.ALL'], maxAttempts: 1, interval: cdk.Duration.seconds(60) });
      task.addCatch(markFailed, { resultPath: '$.error' });
      return task;
    };

    const gate = (sid: string, name: string) => {
      const task = new tasks.LambdaInvoke(this, sid, {
        lambdaFunction: props.gateFn,
        integrationPattern: sfn.IntegrationPattern.WAIT_FOR_TASK_TOKEN,
        payload: sfn.TaskInput.fromObject({ runId: JP.stringAt('$.runId'), gate: name, taskToken: JP.taskToken }),
        resultPath: '$.approval',
        taskTimeout: sfn.Timeout.duration(cdk.Duration.days(7)),
      });
      task.addCatch(markFailed, { resultPath: '$.error' });
      return task;
    };

    const clearFeedback = (sid: string) =>
      new sfn.Pass(this, sid, { result: sfn.Result.fromString(''), resultPath: '$.feedback' });
    const takeFeedback = (sid: string) =>
      new sfn.Pass(this, sid, { inputPath: '$.approval.feedback', resultPath: '$.feedback' });

    // Planning
    const start = status('MarkStarted', { status: 'RUNNING', stage: 'requirements', message: 'Agents started work' });
    const requirements = stage('Requirements', 'requirements', { 'feedback.$': '$.feedback' }, '$.last');
    const architecture = stage('Architecture', 'architecture', { 'feedback.$': '$.feedback' }, '$.last');
    const develop = stage('Develop', 'develop', {}, '$.last');

    const specGate = gate('ApproveSpec', 'spec');
    const archGate = gate('ApproveArchitecture', 'architecture');

    const toArchitecture = clearFeedback('ClearSpecFeedback').next(architecture);
    const toDevelop = clearFeedback('ClearArchitectureFeedback').next(develop);

    requirements.next(
      new sfn.Choice(this, 'SpecGateOn?')
        .when(sfn.Condition.booleanEquals('$.gates.spec', true),
          specGate.next(
            new sfn.Choice(this, 'SpecApproved?')
              .when(sfn.Condition.booleanEquals('$.approval.approved', true), toArchitecture)
              .otherwise(takeFeedback('SpecFeedback').next(requirements)),
          ))
        .otherwise(toArchitecture),
    );

    architecture.next(
      new sfn.Choice(this, 'ArchitectureGateOn?')
        .when(sfn.Condition.booleanEquals('$.gates.architecture', true),
          archGate.next(
            new sfn.Choice(this, 'ArchitectureApproved?')
              .when(sfn.Condition.booleanEquals('$.approval.approved', true), toDevelop)
              .otherwise(takeFeedback('ArchitectureFeedback').next(architecture)),
          ))
        .otherwise(toDevelop),
    );

    // Review and fix loop
    const firstReview = new sfn.Pass(this, 'FirstReviewRound', { result: sfn.Result.fromObject({ n: 1 }), resultPath: '$.round' });
    const review = stage('Review', 'review', { 'round.$': '$.round.n' }, '$.review');
    const fixReview = stage('FixReviewFindings', 'fix', { 'round.$': '$.round.n', reason: 'review' }, '$.last');
    const nextReview = new sfn.Pass(this, 'NextReviewRound', {
      parameters: { 'n.$': 'States.MathAdd($.round.n, 1)' },
      resultPath: '$.round',
    });

    // Deploy, with build failures fed back to the fixer
    const deployGate = gate('ApproveDeploy', 'deploy');
    const firstBuild = new sfn.Pass(this, 'FirstBuildRound', { result: sfn.Result.fromObject({ n: 1 }), resultPath: '$.buildRound' });
    const markDeploying = status('MarkDeploying', { status: 'DEPLOYING', stage: 'build', message: 'Building, testing and deploying the app' });
    const prepareBuild = new tasks.LambdaInvoke(this, 'PrepareBuild', {
      lambdaFunction: props.prepareBuildFn,
      payloadResponseOnly: true,
      payload: sfn.TaskInput.fromObject({ runId: JP.stringAt('$.runId') }),
      resultPath: '$.buildUrls',
    });
    const plain = (value: string) => ({ type: codebuild.BuildEnvironmentVariableType.PLAINTEXT, value });
    const build = new tasks.CodeBuildStartBuild(this, 'BuildAndTest', {
      project: props.buildProject,
      integrationPattern: sfn.IntegrationPattern.RUN_JOB,
      environmentVariablesOverride: {
        RUN_ID: plain(JP.stringAt('$.runId')),
        TIER: plain(JP.stringAt('$.tier')),
        SOURCE_URL: plain(JP.stringAt('$.buildUrls.sourceUrl')),
        ASSEMBLY_URL: plain(JP.stringAt('$.buildUrls.assemblyUrl')),
        LOG_URL: plain(JP.stringAt('$.buildUrls.logUrl')),
      },
      resultPath: JP.DISCARD,
    });
    const deployApp = new tasks.CodeBuildStartBuild(this, 'CheckAndDeploy', {
      project: props.deployProject,
      integrationPattern: sfn.IntegrationPattern.RUN_JOB,
      environmentVariablesOverride: { RUN_ID: plain(JP.stringAt('$.runId')) },
      resultPath: JP.DISCARD,
    });
    const fixBuild = stage('FixBuildFailure', 'fix', { 'round.$': '$.buildRound.n', reason: 'build' }, '$.last');
    const nextBuild = new sfn.Pass(this, 'NextBuildRound', {
      parameters: { 'n.$': 'States.MathAdd($.buildRound.n, 1)' },
      resultPath: '$.buildRound',
    });
    // A failed build, test, assembly check or deploy goes back to the fixer with its log.
    // Round n has had n-1 fixes, so "n <= maxFixRounds" allows exactly maxFixRounds fixes.
    const retryBuild = new sfn.Choice(this, 'RetryBuild?')
      .when(sfn.Condition.numberLessThanEqualsJsonPath('$.buildRound.n', '$.maxFixRounds'), fixBuild.next(nextBuild).next(markDeploying))
      .otherwise(markFailed);
    build.addCatch(retryBuild, { resultPath: '$.error' });
    deployApp.addCatch(retryBuild, { resultPath: '$.error' });
    prepareBuild.addCatch(markFailed, { resultPath: '$.error' });

    const verify = new tasks.LambdaInvoke(this, 'SmokeTest', {
      lambdaFunction: props.verifyFn,
      payloadResponseOnly: true,
      payload: sfn.TaskInput.fromObject({ runId: JP.stringAt('$.runId') }),
      resultPath: '$.verify',
    });
    verify.addCatch(markFailed, { resultPath: '$.error' });

    const succeeded = status('MarkSucceeded', {
      status: 'SUCCEEDED',
      stage: 'done',
      message: JP.format('Your app is live at {}', JP.stringAt('$.verify.webUrl')),
    }).next(new sfn.Succeed(this, 'RunSucceeded'));
    const smokeFailed = status('MarkSmokeTestFailed', {
      status: 'FAILED',
      stage: 'verify',
      message: 'The app deployed but its smoke tests failed. See the delivery report.',
    }).next(new sfn.Fail(this, 'SmokeTestFailed', { error: 'SmokeTestFailed' }));

    const deploy = firstBuild.next(markDeploying);
    markDeploying.next(prepareBuild).next(build).next(deployApp).next(verify);
    verify.next(
      new sfn.Choice(this, 'SmokeTestsPassed?')
        .when(sfn.Condition.booleanEquals('$.verify.passed', true), succeeded)
        .otherwise(smokeFailed),
    );

    const rejected = status('MarkDeployRejected', { status: 'FAILED', stage: 'approve-deploy', message: 'You declined the deploy' })
      .next(new sfn.Fail(this, 'DeployRejected', { error: 'DeployRejected' }));

    const afterReview = new sfn.Choice(this, 'DeployGateOn?')
      .when(sfn.Condition.booleanEquals('$.gates.deploy', true),
        deployGate.next(
          new sfn.Choice(this, 'DeployApproved?')
            .when(sfn.Condition.booleanEquals('$.approval.approved', true), deploy)
            .otherwise(rejected),
        ))
      .otherwise(deploy);

    develop.next(firstReview).next(review);
    review.next(
      new sfn.Choice(this, 'ReviewPassed?')
        .when(sfn.Condition.booleanEquals('$.review.passed', true), afterReview)
        // Round n follows n-1 fixes, so "n <= maxFixRounds" allows exactly maxFixRounds fixes.
        .when(sfn.Condition.numberLessThanEqualsJsonPath('$.round.n', '$.maxFixRounds'), fixReview.next(nextReview).next(review))
        // Out of fix rounds: let the build and tests decide rather than stall the run.
        .otherwise(afterReview),
    );

    this.stateMachine = new sfn.StateMachine(this, 'StateMachine', {
      definitionBody: sfn.DefinitionBody.fromChainable(start.next(requirements)),
      timeout: cdk.Duration.days(8),
      tracingEnabled: true,
      logs: {
        destination: new logs.LogGroup(this, 'Logs', { retention: logs.RetentionDays.THREE_MONTHS }),
        level: sfn.LogLevel.ERROR,
      },
    });
  }
}
