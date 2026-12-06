import assert from 'node:assert/strict';
import { test } from 'node:test';
import { stepStates } from './progress.ts';

test('a run in review has spec, architecture and code done', () => {
  assert.deepEqual(stepStates({ stage: 'review', status: 'RUNNING' }), [
    'done', 'done', 'done', 'active', 'todo', 'todo',
  ]);
});

test('an approval gate shows as waiting on its step', () => {
  assert.equal(stepStates({ stage: 'approve-spec', status: 'AWAITING_APPROVAL' })[0], 'waiting');
});

test('a failed build marks the build step failed', () => {
  assert.equal(stepStates({ stage: 'build', status: 'FAILED' })[4], 'failed');
});

test('a live app has every step done', () => {
  assert.ok(stepStates({ stage: 'done', status: 'SUCCEEDED' }).every((s) => s === 'done'));
});
