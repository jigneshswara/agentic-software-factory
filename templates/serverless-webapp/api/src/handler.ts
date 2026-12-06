import type { APIGatewayProxyEventV2 } from 'aws-lambda';
import { buildRouter } from './routes.ts';
import { DynamoStore } from './store.ts';

const router = buildRouter(new DynamoStore(process.env.TABLE_NAME ?? ''));

export const handler = (event: APIGatewayProxyEventV2) => router.handle(event);
