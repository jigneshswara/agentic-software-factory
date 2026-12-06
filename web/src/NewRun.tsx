import { useState, type FormEvent } from 'react';
import { createRun, type Tier } from './api.ts';

const TIERS: { value: Tier; title: string; detail: string }[] = [
  { value: 'prototype', title: 'Prototype', detail: 'Fast proof of the idea. Smoke tests, sandbox account, removed after 7 days.' },
  { value: 'demo', title: 'Demo', detail: 'Ready to show people. You approve the spec and architecture; unit and end-to-end tests.' },
  { value: 'production', title: 'Production', detail: 'Real users and data. Full tests, security review, and you approve the deploy.' },
];

export function NewRun({ onCreated }: { onCreated: (runId: string) => void }) {
  const [name, setName] = useState('');
  const [brief, setBrief] = useState('');
  const [tier, setTier] = useState<Tier>('prototype');
  const [reviewSpec, setReviewSpec] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const run = await createRun({ name, brief, tier, ...(tier === 'prototype' ? { requireSpecApproval: reviewSpec } : {}) });
      onCreated(run.runId);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="card new-run" onSubmit={submit}>
      <h2>Build a new app</h2>
      <label>
        Name
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Room booking" maxLength={80} required />
      </label>
      <label>
        Brief
        <textarea
          value={brief}
          onChange={(e) => setBrief(e.target.value)}
          rows={8}
          maxLength={20000}
          required
          placeholder="Describe what the app should do, who uses it, and anything it must or must not do."
        />
      </label>
      <fieldset>
        <legend>Quality tier</legend>
        <div className="tiers">
          {TIERS.map((t) => (
            <label key={t.value} className={`tier ${tier === t.value ? 'selected' : ''}`}>
              <input type="radio" name="tier" value={t.value} checked={tier === t.value} onChange={() => setTier(t.value)} />
              <strong>{t.title}</strong>
              <span>{t.detail}</span>
            </label>
          ))}
        </div>
      </fieldset>
      {tier === 'prototype' && (
        <label className="inline">
          <input type="checkbox" checked={reviewSpec} onChange={(e) => setReviewSpec(e.target.checked)} />
          Let me review the spec before the agents write code
        </label>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <button type="submit" disabled={busy || !brief.trim()}>{busy ? 'Starting…' : 'Start building'}</button>
    </form>
  );
}
