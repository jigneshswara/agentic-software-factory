#!/usr/bin/env node
import * as cdk from 'aws-cdk-lib';
import { PlatformStack } from '../lib/platform-stack';

const app = new cdk.App();
new PlatformStack(app, 'AgenticSoftwareFactory', {
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION ?? 'us-east-1',
  },
  targetAccount: app.node.tryGetContext('targetAccount') || undefined,
  targetRegion: app.node.tryGetContext('targetRegion') || undefined,
  allowSelfSignUp: String(app.node.tryGetContext('allowSelfSignUp')) === 'true',
  description: 'Agentic Software Factory: turns a brief into a deployed, tested app on AWS',
});
