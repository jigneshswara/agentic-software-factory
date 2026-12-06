import * as cdk from 'aws-cdk-lib';
import { AppStack } from './stack.ts';

const app = new cdk.App();
const stackName = process.env.APP_STACK_NAME ?? 'generated-app';

new AppStack(app, stackName, {
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION ?? 'us-east-1',
  },
  tags: {
    'asf:run-id': process.env.ASF_RUN_ID ?? 'local',
    'asf:tier': process.env.ASF_TIER ?? 'prototype',
    ...(process.env.ASF_EXPIRES_AT ? { 'asf:expires-at': process.env.ASF_EXPIRES_AT } : {}),
  },
});
