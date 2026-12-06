import * as fs from 'node:fs';
import * as path from 'node:path';
import * as cdk from 'aws-cdk-lib';
import { Construct } from 'constructs';
import * as agentcore from 'aws-cdk-lib/aws-bedrockagentcore';
import * as apigw from 'aws-cdk-lib/aws-apigatewayv2';
import { HttpJwtAuthorizer } from 'aws-cdk-lib/aws-apigatewayv2-authorizers';
import { HttpLambdaIntegration } from 'aws-cdk-lib/aws-apigatewayv2-integrations';
import * as cloudfront from 'aws-cdk-lib/aws-cloudfront';
import * as origins from 'aws-cdk-lib/aws-cloudfront-origins';
import * as codebuild from 'aws-cdk-lib/aws-codebuild';
import * as cognito from 'aws-cdk-lib/aws-cognito';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import { Platform } from 'aws-cdk-lib/aws-ecr-assets';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as lambda from 'aws-cdk-lib/aws-lambda';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as s3assets from 'aws-cdk-lib/aws-s3-assets';
import * as s3deploy from 'aws-cdk-lib/aws-s3-deployment';
import { RunPipeline } from './pipeline';

const REPO_ROOT = path.resolve(__dirname, '..', '..');
const SERVICES = path.join(REPO_ROOT, 'services');
const WEB_DIST = path.join(REPO_ROOT, 'web', 'dist');
/** CDK CLI used by the trusted deploy step. Keep in step with the app template's aws-cdk version. */
const CDK_CLI_VERSION = '2.1149.0';

export interface PlatformStackProps extends cdk.StackProps {
  /** Account that generated apps deploy to. Defaults to this stack's account. Must be CDK-bootstrapped and trust this account. */
  readonly targetAccount?: string;
  readonly targetRegion?: string;
  /** Let anyone with the URL create an account. Off by default: add users in Cognito. */
  readonly allowSelfSignUp?: boolean;
}

export class PlatformStack extends cdk.Stack {
  constructor(scope: Construct, id: string, props: PlatformStackProps = {}) {
    super(scope, id, props);
    const targetAccount = props.targetAccount || this.account;
    const targetRegion = props.targetRegion || this.region;

    // ---------- State ----------
    const runs = new dynamodb.TableV2(this, 'Runs', {
      partitionKey: { name: 'pk', type: dynamodb.AttributeType.STRING },
      sortKey: { name: 'sk', type: dynamodb.AttributeType.STRING },
      timeToLiveAttribute: 'expiresAt',
      globalSecondaryIndexes: [{
        indexName: 'gsi1',
        partitionKey: { name: 'gsi1pk', type: dynamodb.AttributeType.STRING },
        sortKey: { name: 'gsi1sk', type: dynamodb.AttributeType.STRING },
      }],
      pointInTimeRecoverySpecification: { pointInTimeRecoveryEnabled: true },
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    const artifacts = new s3.Bucket(this, 'Artifacts', {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      versioned: true,
      lifecycleRules: [{ noncurrentVersionExpiration: cdk.Duration.days(30) }],
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // ---------- Agent runtime (AgentCore) ----------
    const runtime = new agentcore.Runtime(this, 'AgentRuntime', {
      runtimeName: 'asf_agents',
      description: 'Agentic Software Factory agents: requirements, architect, developer, reviewer, fixer',
      agentRuntimeArtifact: agentcore.AgentRuntimeArtifact.fromAsset(REPO_ROOT, {
        file: 'services/Dockerfile',
        platform: Platform.LINUX_ARM64,
        exclude: ['**/node_modules', '**/cdk.out', '**/dist', '.venv', '.git', 'web', 'infra', 'services/tests'],
      }),
      environmentVariables: {
        RUNS_TABLE: runs.tableName,
        ARTIFACTS_BUCKET: artifacts.bucketName,
      },
      lifecycleConfiguration: {
        idleRuntimeSessionTimeout: cdk.Duration.minutes(15),
        maxLifetime: cdk.Duration.hours(8),
      },
    });
    runs.grantReadWriteData(runtime);
    artifacts.grantReadWrite(runtime, 'runs/*');
    runtime.addToRolePolicy(new iam.PolicyStatement({
      actions: ['bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream'],
      resources: [
        'arn:aws:bedrock:*::foundation-model/anthropic.claude-*',
        `arn:aws:bedrock:*:${this.account}:inference-profile/*anthropic.claude-*`,
      ],
    }));
    runtime.addToRolePolicy(new iam.PolicyStatement({
      actions: ['states:SendTaskSuccess', 'states:SendTaskFailure', 'states:SendTaskHeartbeat'],
      resources: ['*'], // task tokens are not scoped to a resource ARN
    }));

    // ---------- Lambda functions ----------
    const code = lambda.Code.fromAsset(SERVICES, {
      exclude: ['tests', 'Dockerfile', '*.egg-info', '**/__pycache__', '.pytest_cache', 'factory/cli.py', 'factory/runtime_app.py'],
    });
    const fn = (id: string, handler: string, extra: Partial<lambda.FunctionProps> = {}) =>
      new lambda.Function(this, id, {
        runtime: lambda.Runtime.PYTHON_3_13,
        architecture: lambda.Architecture.ARM_64,
        code,
        handler,
        memorySize: 256,
        timeout: cdk.Duration.seconds(30),
        environment: { RUNS_TABLE: runs.tableName, ARTIFACTS_BUCKET: artifacts.bucketName },
        logGroup: new logs.LogGroup(this, `${id}Logs`, { retention: logs.RetentionDays.ONE_MONTH }),
        ...extra,
      });

    const invokeStageFn = fn('InvokeStageFn', 'handlers.invoke_stage.handler', {
      environment: { AGENT_RUNTIME_ARN: runtime.agentRuntimeArn },
      timeout: cdk.Duration.seconds(60),
    });
    runtime.grantInvoke(invokeStageFn);

    const gateFn = fn('GateFn', 'handlers.gate.handler');
    const statusFn = fn('StatusFn', 'handlers.status.handler');
    const verifyFn = fn('VerifyFn', 'handlers.verify.handler', { timeout: cdk.Duration.minutes(3) });
    for (const f of [gateFn, statusFn, verifyFn]) runs.grantReadWriteData(f);
    artifacts.grantRead(verifyFn, 'runs/*');
    artifacts.grantPut(verifyFn, 'runs/*');

    // ---------- Build, test and deploy generated apps ----------
    // Agent-written code runs only in the build project, which has no AWS permissions: it reaches this
    // run's source, log and assembly through presigned URLs made by prepareBuildFn. The deploy project
    // holds the deploy credentials and never runs generated code: it checks the synthesized CDK assembly,
    // then deploys it.
    const prepareBuildFn = fn('PrepareBuildFn', 'handlers.prepare_build.handler', {
      memorySize: 1024,
      timeout: cdk.Duration.minutes(2),
    });
    artifacts.grantReadWrite(prepareBuildFn, 'runs/*');

    const buildImage = codebuild.LinuxArmBuildImage.AMAZON_LINUX_2023_STANDARD_3_0;
    const buildProject = new codebuild.Project(this, 'BuildGeneratedApp', {
      description: 'Sandbox: installs, builds, tests and synthesizes an agent-written app. No AWS permissions.',
      environment: { buildImage, computeType: codebuild.ComputeType.MEDIUM },
      timeout: cdk.Duration.minutes(30),
      environmentVariables: {
        TARGET_ACCOUNT: { value: targetAccount },
        TARGET_REGION: { value: targetRegion },
      },
      buildSpec: codebuild.BuildSpec.fromObject({
        version: '0.2',
        env: { shell: 'bash' },
        phases: {
          install: { 'runtime-versions': { nodejs: 22 } },
          build: {
            commands: [
              'set -o pipefail',
              'curl -fsS "$SOURCE_URL" -o source.zip && mkdir app && unzip -q source.zip -d app',
              'cd app',
              'export APP_STACK_NAME="asf-$RUN_ID" ASF_RUN_ID="$RUN_ID" ASF_TIER="$TIER" CDK_DEFAULT_ACCOUNT="$TARGET_ACCOUNT" CDK_DEFAULT_REGION="$TARGET_REGION"',
              'if [ "$TIER" = "prototype" ]; then export ASF_EXPIRES_AT="$(date -u -d "+7 days" +%Y-%m-%d)"; fi',
              '(npm install --no-audit --no-fund && npm run build && npm test && npx cdk synth -q -o ../cdk.out) 2>&1 | tee ../build.log',
              'cd ../cdk.out && zip -qr ../assembly.zip . && cd ..',
              'curl -fsS -X PUT --upload-file assembly.zip "$ASSEMBLY_URL"',
            ],
          },
          post_build: {
            commands: [
              'cd "$CODEBUILD_SRC_DIR"',
              'if [ -f build.log ]; then curl -fsS -X PUT --upload-file build.log "$LOG_URL"; fi',
            ],
          },
        },
      }),
      logging: {
        cloudWatch: { logGroup: new logs.LogGroup(this, 'BuildLogs', { retention: logs.RetentionDays.ONE_MONTH }) },
      },
    });

    const deployScripts = new s3assets.Asset(this, 'DeployScripts', { path: path.join(__dirname, '..', 'deploy-scripts') });
    const deployProject = new codebuild.Project(this, 'DeployGeneratedApp', {
      description: 'Trusted: checks a generated CDK assembly and deploys it. Runs no generated code.',
      source: codebuild.Source.s3({ bucket: deployScripts.bucket, path: deployScripts.s3ObjectKey }),
      environment: { buildImage, computeType: codebuild.ComputeType.SMALL },
      timeout: cdk.Duration.minutes(45),
      environmentVariables: {
        ARTIFACTS_BUCKET: { value: artifacts.bucketName },
        TARGET_ACCOUNT: { value: targetAccount },
        TARGET_REGION: { value: targetRegion },
      },
      buildSpec: codebuild.BuildSpec.fromObject({
        version: '0.2',
        env: { shell: 'bash' },
        phases: {
          install: { 'runtime-versions': { nodejs: 22 } },
          build: {
            commands: [
              'set -o pipefail',
              'RUN="s3://$ARTIFACTS_BUCKET/runs/$RUN_ID"',
              'aws s3 cp "$RUN/build/assembly.zip" assembly.zip --only-show-errors && mkdir cdk.out && unzip -q assembly.zip -d cdk.out',
              'python3 check_assembly.py cdk.out "asf-$RUN_ID" "$TARGET_ACCOUNT" "$TARGET_REGION" 2>&1 | tee deploy.log',
              `npx -y aws-cdk@${CDK_CLI_VERSION} deploy --app cdk.out --all --require-approval never --outputs-file outputs.json 2>&1 | tee -a deploy.log`,
            ],
          },
          post_build: {
            commands: [
              'RUN="s3://$ARTIFACTS_BUCKET/runs/$RUN_ID"',
              'if [ -f deploy.log ]; then aws s3 cp deploy.log "$RUN/workspace/logs/build.log" --only-show-errors; fi',
              'if [ -f outputs.json ]; then aws s3 cp outputs.json "$RUN/workspace/logs/outputs.json" --only-show-errors; fi',
            ],
          },
        },
      }),
      logging: {
        cloudWatch: { logGroup: new logs.LogGroup(this, 'DeployLogs', { retention: logs.RetentionDays.ONE_MONTH }) },
      },
    });
    artifacts.grantRead(deployProject, 'runs/*/build/assembly.zip');
    artifacts.grantPut(deployProject, 'runs/*/workspace/logs/*');
    // CDK deploys through the bootstrap roles of the target account (bootstrapped with --trust <this account>).
    deployProject.addToRolePolicy(new iam.PolicyStatement({
      actions: ['sts:AssumeRole'],
      resources: [`arn:aws:iam::${targetAccount}:role/cdk-hnb659fds-*`],
    }));

    // ---------- Workflow ----------
    const pipeline = new RunPipeline(this, 'RunPipeline', {
      invokeStageFn, gateFn, statusFn, verifyFn, prepareBuildFn, buildProject, deployProject,
    });

    // ---------- Users ----------
    const userPool = new cognito.UserPool(this, 'Users', {
      selfSignUpEnabled: props.allowSelfSignUp ?? false,
      signInAliases: { email: true },
      autoVerify: { email: true },
      passwordPolicy: { minLength: 12 },
      mfa: cognito.Mfa.OPTIONAL,
      mfaSecondFactor: { sms: false, otp: true },
      accountRecovery: cognito.AccountRecovery.EMAIL_ONLY,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });
    const domain = userPool.addDomain('Domain', {
      cognitoDomain: { domainPrefix: `asf-${cdk.Names.uniqueId(this).toLowerCase().slice(-12)}` },
      managedLoginVersion: cognito.ManagedLoginVersion.NEWER_MANAGED_LOGIN,
    });

    // ---------- Web UI hosting ----------
    const site = new s3.Bucket(this, 'Site', {
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
      autoDeleteObjects: true,
    });
    const distribution = new cloudfront.Distribution(this, 'SiteDistribution', {
      defaultBehavior: {
        origin: origins.S3BucketOrigin.withOriginAccessControl(site),
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
      },
      defaultRootObject: 'index.html',
      errorResponses: [403, 404].map((httpStatus) => ({
        httpStatus, responseHttpStatus: 200, responsePagePath: '/index.html', ttl: cdk.Duration.seconds(0),
      })),
    });
    const siteUrl = `https://${distribution.distributionDomainName}`;

    const client = userPool.addClient('WebClient', {
      generateSecret: false,
      authFlows: { userSrp: true },
      oAuth: {
        flows: { authorizationCodeGrant: true },
        scopes: [cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL, cognito.OAuthScope.PROFILE],
        callbackUrls: [`${siteUrl}/`, 'http://localhost:5173/'],
        logoutUrls: [`${siteUrl}/`, 'http://localhost:5173/'],
      },
      accessTokenValidity: cdk.Duration.hours(1),
      idTokenValidity: cdk.Duration.hours(1),
      refreshTokenValidity: cdk.Duration.days(30),
    });
    new cognito.CfnManagedLoginBranding(this, 'LoginBranding', {
      userPoolId: userPool.userPoolId,
      clientId: client.userPoolClientId,
      useCognitoProvidedValues: true,
    });

    // ---------- API ----------
    const apiFn = fn('ApiFn', 'handlers.api.handler', {
      environment: {
        RUNS_TABLE: runs.tableName,
        ARTIFACTS_BUCKET: artifacts.bucketName,
        STATE_MACHINE_ARN: pipeline.stateMachine.stateMachineArn,
      },
    });
    runs.grantReadWriteData(apiFn);
    artifacts.grantRead(apiFn, 'runs/*');
    pipeline.stateMachine.grantStartExecution(apiFn);
    pipeline.stateMachine.grantTaskResponse(apiFn);

    const api = new apigw.HttpApi(this, 'Api', {
      corsPreflight: {
        allowOrigins: [siteUrl, 'http://localhost:5173'],
        allowMethods: [apigw.CorsHttpMethod.GET, apigw.CorsHttpMethod.POST],
        allowHeaders: ['authorization', 'content-type'],
        maxAge: cdk.Duration.hours(1),
      },
      defaultAuthorizer: new HttpJwtAuthorizer('Jwt', userPool.userPoolProviderUrl, {
        jwtAudience: [client.userPoolClientId],
      }),
    });
    const integration = new HttpLambdaIntegration('ApiIntegration', apiFn);
    const routes: [apigw.HttpMethod, string][] = [
      [apigw.HttpMethod.POST, '/runs'],
      [apigw.HttpMethod.GET, '/runs'],
      [apigw.HttpMethod.GET, '/runs/{runId}'],
      [apigw.HttpMethod.GET, '/runs/{runId}/docs/{name}'],
      [apigw.HttpMethod.POST, '/runs/{runId}/approval'],
    ];
    for (const [method, routePath] of routes) api.addRoutes({ path: routePath, methods: [method], integration });

    new s3deploy.BucketDeployment(this, 'DeploySite', {
      destinationBucket: site,
      distribution,
      sources: [
        fs.existsSync(WEB_DIST)
          ? s3deploy.Source.asset(WEB_DIST)
          : s3deploy.Source.data('index.html', '<p>Build the web UI first: cd web && npm run build</p>'),
        s3deploy.Source.jsonData('config.json', {
          apiUrl: api.apiEndpoint,
          region: this.region,
          userPoolClientId: client.userPoolClientId,
          authDomain: `${domain.domainName}.auth.${this.region}.amazoncognito.com`,
        }),
      ],
    });

    new cdk.CfnOutput(this, 'WebUrl', { value: siteUrl });
    new cdk.CfnOutput(this, 'ApiUrl', { value: api.apiEndpoint });
    new cdk.CfnOutput(this, 'UserPoolId', { value: userPool.userPoolId });
    new cdk.CfnOutput(this, 'StateMachineArn', { value: pipeline.stateMachine.stateMachineArn });
    new cdk.CfnOutput(this, 'AgentRuntimeArn', { value: runtime.agentRuntimeArn });
  }
}
