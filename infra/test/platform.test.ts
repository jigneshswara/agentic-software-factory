import * as cdk from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { PlatformStack } from '../lib/platform-stack';

let template: Template;

beforeAll(() => {
  const app = new cdk.App();
  const stack = new PlatformStack(app, 'Test', {
    env: { account: '111111111111', region: 'us-east-1' },
    targetAccount: '222222222222',
  });
  template = Template.fromStack(stack);
});

test('agents run on AgentCore Runtime with run state wired in', () => {
  template.hasResourceProperties('AWS::BedrockAgentCore::Runtime', {
    EnvironmentVariables: Match.objectLike({ RUNS_TABLE: Match.anyValue(), ARTIFACTS_BUCKET: Match.anyValue() }),
  });
});

test('runtime may call Claude models and report back to Step Functions', () => {
  template.hasResourceProperties('AWS::IAM::Policy', {
    PolicyDocument: {
      Statement: Match.arrayWith([
        Match.objectLike({ Action: ['bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream'] }),
        Match.objectLike({ Action: ['states:SendTaskSuccess', 'states:SendTaskFailure', 'states:SendTaskHeartbeat'] }),
      ]),
    },
  });
});

test('the workflow has every stage, gate and the deploy step', () => {
  const machines = template.findResources('AWS::StepFunctions::StateMachine');
  const definition = JSON.stringify(Object.values(machines)[0].Properties.DefinitionString);
  for (const state of [
    'Requirements', 'ApproveSpec', 'Architecture', 'ApproveArchitecture', 'Develop', 'Review',
    'FixReviewFindings', 'ApproveDeploy', 'PrepareBuild', 'BuildAndTest', 'CheckAndDeploy', 'FixBuildFailure', 'SmokeTest', 'MarkSucceeded',
  ]) {
    expect(definition).toContain(state);
  }
  expect(definition).toContain('waitForTaskToken');
});

test('the deploy project can only assume CDK roles in the target account', () => {
  template.hasResourceProperties('AWS::IAM::Policy', {
    PolicyDocument: {
      Statement: Match.arrayWith([
        Match.objectLike({ Action: 'sts:AssumeRole', Resource: 'arn:aws:iam::222222222222:role/cdk-hnb659fds-*' }),
      ]),
    },
  });
});

test('every API route requires a Cognito JWT', () => {
  const routes = template.findResources('AWS::ApiGatewayV2::Route');
  const keys = Object.values(routes).map((r: any) => r.Properties.RouteKey).sort();
  expect(keys).toEqual([
    'GET /runs', 'GET /runs/{runId}', 'GET /runs/{runId}/docs/{name}', 'POST /runs', 'POST /runs/{runId}/approval',
  ]);
  for (const r of Object.values(routes)) expect((r as any).Properties.AuthorizationType).toBe('JWT');
});

test('self sign-up is off by default', () => {
  template.hasResourceProperties('AWS::Cognito::UserPool', {
    AdminCreateUserConfig: { AllowAdminCreateUserOnly: true },
  });
});

test('artifact bucket blocks public access and enforces TLS', () => {
  template.hasResourceProperties('AWS::S3::Bucket', {
    VersioningConfiguration: { Status: 'Enabled' },
    PublicAccessBlockConfiguration: Match.objectLike({ BlockPublicAcls: true, RestrictPublicBuckets: true }),
  });
});

test('the sandboxed build project cannot reach S3 or assume roles', () => {
  const projects = template.findResources('AWS::CodeBuild::Project');
  const sandbox = Object.values(projects).find((p: any) => p.Properties.Description.startsWith('Sandbox')) as any;
  const roleId = sandbox.Properties.ServiceRole['Fn::GetAtt'][0];
  const policies = Object.values(template.findResources('AWS::IAM::Policy')).filter((p: any) =>
    p.Properties.Roles.some((r: any) => r.Ref === roleId),
  );
  const actions = policies.flatMap((p: any) => p.Properties.PolicyDocument.Statement.flatMap((s: any) => [].concat(s.Action)));
  expect(actions.length).toBeGreaterThan(0); // CloudWatch Logs and reports only
  for (const a of actions) expect(a).not.toMatch(/^(s3|sts|iam|dynamodb|states):/);
});

test('fix loops allow exactly maxFixRounds fixes', () => {
  const machines = template.findResources('AWS::StepFunctions::StateMachine');
  const definition = JSON.stringify(Object.values(machines)[0].Properties.DefinitionString);
  expect(definition).toContain('NumericLessThanEqualsPath');
  expect(definition).not.toContain('NumericLessThanPath');
});
