import { idToken } from './auth.ts';
import { loadConfig } from './config.ts';

export type Tier = 'prototype' | 'demo' | 'production';
export type Status = 'QUEUED' | 'RUNNING' | 'AWAITING_APPROVAL' | 'DEPLOYING' | 'SUCCEEDED' | 'FAILED';

export interface Run {
  runId: string;
  name: string;
  brief: string;
  tier: Tier;
  status: Status;
  stage: string;
  gate?: string;
  createdAt: string;
  updatedAt: string;
  webUrl?: string;
  apiUrl?: string;
  error?: string;
}

export interface RunEvent {
  ts: string;
  stage: string;
  message: string;
  level: 'info' | 'error';
}

export interface RunDetail extends Run {
  events: RunEvent[];
  docs: string[];
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const [cfg, token] = await Promise.all([loadConfig(), idToken()]);
  if (!token) throw new Error('Your session has ended. Sign in again.');
  const res = await fetch(`${cfg.apiUrl.replace(/\/$/, '')}${path}`, {
    ...init,
    headers: { 'content-type': 'application/json', authorization: `Bearer ${token}`, ...(init.headers ?? {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error ?? `Request failed (${res.status})`);
  return data as T;
}

export const listRuns = () => call<{ runs: Run[] }>('/runs').then((r) => r.runs);
export const getRun = (id: string) => call<RunDetail>(`/runs/${id}`);
export const getDoc = (id: string, name: string) =>
  call<{ markdown: string }>(`/runs/${id}/docs/${name}`).then((d) => d.markdown);
export const createRun = (body: { name: string; brief: string; tier: Tier; requireSpecApproval?: boolean }) =>
  call<Run>('/runs', { method: 'POST', body: JSON.stringify(body) });
export const answerGate = (id: string, approved: boolean, feedback = '') =>
  call<{ ok: boolean }>(`/runs/${id}/approval`, { method: 'POST', body: JSON.stringify({ approved, feedback }) });
