# Agentic Software Factory

An AI platform on AWS that turns a written brief into a deployed, tested application. Pick a quality
tier (prototype, demo or production), describe the app, and a team of agents writes the spec, designs the
architecture, writes and reviews the code, fixes problems, runs the tests and deploys the app to your AWS
account. You approve the spec, the architecture and production deploys along the way.

Plan and architecture: [Agentic Software Factory on AWS](https://claude.ai/artifact/3f6vahcXXF22E8BdVeCxDf).

## How a run works

1. **Requirements agent** turns the brief into a spec with user stories and acceptance criteria.
2. *Spec gate* (demo and production, optional for prototype): you approve or ask for changes.
3. **Architect agent** writes the architecture, design and deployment documents.
4. *Architecture gate* (demo and production).
5. **Developer agent** builds the app on a fixed template stack (React, API Gateway, Lambda, DynamoDB, CDK).
6. **Reviewer agent** reviews the code; the **fixer agent** fixes blocker and major findings, up to the tier's round limit.
7. *Deploy gate* (production).
8. **Sandboxed build** (CodeBuild with no AWS permissions) installs, builds, tests and synthesizes the app's CDK assembly. It reaches only this run's files, through short-lived presigned URLs.
9. **Trusted deploy** (a separate CodeBuild project that runs no generated code) checks the assembly (one stack, allowed resource types, no broad or IAM-granting policies, no Docker assets) and deploys it to the target account. Build, check and deploy failures go back to the fixer with the log.
10. **Smoke test** checks the live web app, the API health route and the web config, then writes a delivery report.

Step Functions runs each brief as one execution. Agents run in Amazon Bedrock AgentCore Runtime with
Claude models on Bedrock, and report back to Step Functions with a task token, so a stage can run for
up to two hours.

| Tier | Gates | Fix rounds | Tests | Lifetime |
| --- | --- | --- | --- | --- |
| Prototype | spec (optional) | 2 | smoke tests | tagged to expire after 7 days |
| Demo | spec, architecture | 3 | unit and end-to-end | kept |
| Production | spec, architecture, deploy | 4 | unit, integration, end-to-end, 80% coverage target | kept |

## Repository layout

| Path | What it is |
| --- | --- |
| `services/factory/` | Agents (Strands), stages, tier policies, workspace, AgentCore entrypoint, local CLI |
| `services/handlers/` | Lambda functions: HTTP API, stage invoker, approval gate, status, smoke test |
| `templates/serverless-webapp/` | The app template the developer agent builds on |
| `infra/` | CDK app for the platform (TypeScript) |
| `web/` | Web UI (React + Vite) |

## Deploy the platform

You need an AWS account with access to Anthropic Claude models in Amazon Bedrock (us-east-1), Node.js 22,
Python 3.13 and Docker with arm64 build support (the agent image is linux/arm64).

```bash
# 1. Bootstrap CDK. Generated apps deploy to the same account unless you pass targetAccount.
npx cdk bootstrap aws://<ACCOUNT_ID>/us-east-1

# 2. Build the web UI, then deploy the platform.
(cd web && npm ci && npm run build)
(cd infra && npm ci && npx cdk deploy)

# 3. Create your user (self sign-up is off by default).
aws cognito-idp admin-create-user --user-pool-id <UserPoolId output> \
  --username you@example.com --user-attributes Name=email,Value=you@example.com Name=email_verified,Value=true
```

Open the `WebUrl` output, sign in, and start an app.

**Where generated apps deploy:** use a separate sandbox account for generated apps where you can.
Create the scoped policy in [`infra/target-execution-policy.json`](infra/target-execution-policy.json)
in that account (it allows the template's services and IAM roles named `asf-*` only), then bootstrap it:

```bash
aws iam create-policy --policy-name asf-cfn-execution --policy-document file://infra/target-execution-policy.json
npx cdk bootstrap aws://<TARGET>/us-east-1 --trust <PLATFORM_ACCOUNT> \
  --cloudformation-execution-policies arn:aws:iam::<TARGET>:policy/asf-cfn-execution
(cd infra && npx cdk deploy -c targetAccount=<TARGET>)
```

**Models:** defaults are Claude Opus 5.5 for the architect and reviewer, and Claude Sonnet 5.5 for the
others. Override any role with an environment variable on the runtime, such as
`ASF_MODEL_DEVELOPER=global.anthropic.claude-opus-5-5`.

## Run the agents locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e "services[dev]"
cd services && python -m factory.cli "A room booking app for a small office" --tier prototype
```

This uses your local AWS credentials to call Bedrock and writes the documents and app source to
`services/out/<run-id>/`. Deploy the result with `npm install && npm run build && npm test && npx cdk deploy`
in its `app/` folder.

## Tests

```bash
(cd services && pytest -q)                                   # agents, stages, handlers (fake model)
(cd infra && npm test)                                       # CDK assertions
(cd web && npm test)                                         # UI logic
(cd templates/serverless-webapp && npm run build && npm test) # template app
```

## Phase 1 limits

- The UI polls for progress every 4 seconds; live updates over WebSocket come later.
- Prototype stacks are tagged `asf:expires-at`, but automatic teardown is not built yet.
- One template stack. Container and relational-database templates come in a later phase.
- AgentCore Gateway, Memory, Policy and Evaluations are planned for the demo and production phases.
