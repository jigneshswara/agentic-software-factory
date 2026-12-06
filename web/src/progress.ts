import type { Run } from './api.ts';

export const STEPS = [
  { key: 'requirements', label: 'Spec' },
  { key: 'architecture', label: 'Architecture' },
  { key: 'develop', label: 'Code' },
  { key: 'review', label: 'Review' },
  { key: 'build', label: 'Build and deploy' },
  { key: 'verify', label: 'Live check' },
] as const;

const STAGE_TO_STEP: Record<string, number> = {
  queued: 0,
  requirements: 0,
  'approve-spec': 0,
  architecture: 1,
  'approve-architecture': 1,
  develop: 2,
  review: 3,
  fix: 3,
  'approve-deploy': 4,
  build: 4,
  verify: 5,
  done: 6,
};

export type StepState = 'done' | 'active' | 'waiting' | 'failed' | 'todo';

/** Where each step of the pipeline stands, for the progress bar. */
export function stepStates(run: Pick<Run, 'stage' | 'status'>): StepState[] {
  const current = run.status === 'SUCCEEDED' ? STEPS.length : STAGE_TO_STEP[run.stage] ?? 0;
  return STEPS.map((_, i) => {
    if (i < current) return 'done';
    if (i > current) return 'todo';
    if (run.status === 'FAILED') return 'failed';
    if (run.status === 'AWAITING_APPROVAL') return 'waiting';
    return 'active';
  });
}

export const TERMINAL = new Set(['SUCCEEDED', 'FAILED']);

export const GATE_DOC: Record<string, string> = {
  spec: 'spec.md',
  architecture: 'architecture.md',
  deploy: 'review-1.md',
};

export const STATUS_LABEL: Record<string, string> = {
  QUEUED: 'Queued',
  RUNNING: 'Working',
  AWAITING_APPROVAL: 'Needs your approval',
  DEPLOYING: 'Deploying',
  SUCCEEDED: 'Live',
  FAILED: 'Failed',
};
