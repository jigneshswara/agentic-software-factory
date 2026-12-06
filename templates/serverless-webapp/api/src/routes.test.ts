import assert from 'node:assert/strict';
import { test } from 'node:test';
import type { APIGatewayProxyEventV2 } from 'aws-lambda';
import { buildRouter } from './routes.ts';
import { MemoryStore } from './store.ts';

function event(method: string, path: string, body?: unknown): APIGatewayProxyEventV2 {
  return {
    rawPath: path,
    requestContext: { http: { method } },
    body: body === undefined ? undefined : JSON.stringify(body),
    isBase64Encoded: false,
  } as unknown as APIGatewayProxyEventV2;
}

async function call(router: ReturnType<typeof buildRouter>, method: string, path: string, body?: unknown) {
  const res = (await router.handle(event(method, path, body))) as { statusCode: number; body: string };
  return { status: res.statusCode, body: res.body ? JSON.parse(res.body) : undefined };
}

test('health check answers ok', async () => {
  const res = await call(buildRouter(new MemoryStore()), 'GET', '/health');
  assert.equal(res.status, 200);
  assert.equal(res.body.status, 'ok');
});

test('notes can be created, read, updated and deleted', async () => {
  const router = buildRouter(new MemoryStore());
  const created = await call(router, 'POST', '/notes', { title: 'First', text: 'hello' });
  assert.equal(created.status, 201);
  const id = created.body.id;
  assert.equal((await call(router, 'GET', `/notes/${id}`)).body.title, 'First');
  assert.equal((await call(router, 'PUT', `/notes/${id}`, { title: 'Renamed' })).body.title, 'Renamed');
  assert.equal((await call(router, 'GET', '/notes')).body.length, 1);
  assert.equal((await call(router, 'DELETE', `/notes/${id}`)).status, 204);
  assert.equal((await call(router, 'GET', `/notes/${id}`)).status, 404);
});

test('invalid input is rejected with 400', async () => {
  const router = buildRouter(new MemoryStore());
  assert.equal((await call(router, 'POST', '/notes', { title: '' })).status, 400);
  assert.equal((await call(router, 'POST', '/notes', 'not an object')).status, 400);
});

test('unknown paths and methods are 404 and 405', async () => {
  const router = buildRouter(new MemoryStore());
  assert.equal((await call(router, 'GET', '/nope')).status, 404);
  assert.equal((await call(router, 'PATCH', '/notes')).status, 405);
});
