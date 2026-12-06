import { useEffect, useState } from 'react';
import { listRuns, type Run } from './api.ts';
import { STATUS_LABEL } from './progress.ts';

export function RunList({ open }: { open: (runId: string) => void }) {
  const [runs, setRuns] = useState<Run[] | undefined>();
  const [error, setError] = useState('');

  useEffect(() => {
    listRuns().then(setRuns).catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (!runs) return <p className="muted">Loading your apps…</p>;
  if (!runs.length) return <p className="muted">No apps yet. Start one with a brief.</p>;
  return (
    <table className="runs">
      <thead>
        <tr><th>App</th><th>Tier</th><th>Status</th><th>Started</th></tr>
      </thead>
      <tbody>
        {runs.map((r) => (
          <tr key={r.runId} onClick={() => open(r.runId)} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && open(r.runId)}>
            <td>{r.name}</td>
            <td className="cap">{r.tier}</td>
            <td><span className={`badge ${r.status.toLowerCase()}`}>{STATUS_LABEL[r.status] ?? r.status}</span></td>
            <td>{new Date(r.createdAt).toLocaleString()}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
