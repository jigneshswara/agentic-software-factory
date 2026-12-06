import assert from 'node:assert/strict';
import { test } from 'node:test';
import { base64Url, challengeFor, randomString } from './pkce.ts';

test('challenge matches the RFC 7636 example', async () => {
  // Appendix B of RFC 7636.
  assert.equal(
    await challengeFor('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'),
    'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
  );
});

test('random strings are url safe and unique', () => {
  const a = randomString();
  assert.match(a, /^[A-Za-z0-9_-]{43}$/);
  assert.notEqual(a, randomString());
  assert.equal(base64Url(new Uint8Array([251, 255])), '-_8');
});
