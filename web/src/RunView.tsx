import { useCallback, useEffect, useState } from 'react';
import { answerGate, getDoc, getRun, type RunDetail } from './api.ts';
import { Markdown } from './Markdown.tsx';
import { GATE_DOC, STATUS_LABEL, STEPS, TERMINAL, stepStates } from './progress.ts';

const POLL_MS = 4000;

export function RunView({ runId }: { runId: string }) {
  const [run, setRun] = useState<RunDetail>();
  const [error, setError] = useState('');
  const [doc, setDoc] = useState<{ name: string; markdown: string }>();

  const refresh = useCallback(() => getRun(runId).then(setRun).catch((e: Error) => setError(e.message)), [runId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (!run || TERMINAL.has(run.status)) return;
    const t = setTimeout(refresh, POLL_MS);
    return () => clearTimeout(t);
  }, [run, refresh]);

  const openDoc = useCallback(
    (name: string) => getDoc(runId, name).then((markdown) => setDoc({ name, markdown })).catch((e: Error) => setError(e.message)),
    [runId],
  );

  // When a gate opens, show the document being approved.
  useEffect(() => {
    if (run?.status === 'AWAITING_APPROVAL' && run.gate && GATE_DOC[run.gate] && run.docs.includes(GATE_DOC[run.gate])) {
      openDoc(GATE_DOC[run.gate]);
    }
  }, [run?.status, run?.gate, run?.docs, openDoc]);

  if (error && !run) return <p className="error" role="alert">{error}</p>;
  if (!run) return <p className="muted">Loading…</p>;
  const states = stepStates(run);

  return (
    <div className="run">
      <header className="run-head">
        <div>
          <h2>{run.name}</h2>
          <p className="muted"><span className="cap">{run.tier}</span> · started {new Date(run.createdAt).toLocaleString()}</p>
        </div>
        <span className={`badge ${run.status.toLowerCase()}`}>{STATUS_LABEL[run.status] ?? run.status}</span>
      </header>

      <ol className="steps">
        {STEPS.map((s, i) => (
          <li key={s.key} className={states[i]}>{s.label}</li>
        ))}
      </ol>

      {run.status === 'SUCCEEDED' && run.webUrl && (
        <div className="card live">
          Your app is live: <a href={run.webUrl} target="_blank" rel="noreferrer">{run.webUrl}</a>
        </div>
      )}
      {run.status === 'FAILED' && <div className="card failed-box">{run.error ? 'The run failed. Details are in the log below.' : 'The run failed.'}</div>}
      {run.status === 'AWAITING_APPROVAL' && run.gate && <Gate runId={runId} gate={run.gate} onAnswered={refresh} />}

      <div className="columns">
        <section className="card">
          <h3>Documents</h3>
          {run.docs.length ? (
            <ul className="docs">
              {run.docs.map((d) => (
                <li key={d}><button className={`link ${doc?.name === d ? 'current' : ''}`} onClick={() => openDoc(d)}>{d}</button></li>
              ))}
            </ul>
          ) : (
            <p className="muted">Documents appear here as the agents write them.</p>
          )}
          <h3>Activity</h3>
          <ul className="events">
            {run.events.map((e) => (
              <li key={e.ts + e.message} className={e.level}>
                <time>{new Date(e.ts).toLocaleTimeString()}</time> {e.message}
              </li>
            ))}
          </ul>
        </section>
        <section className="card doc">
          {doc ? <Markdown source={doc.markdown} /> : <p className="muted">Pick a document to read it.</p>}
        </section>
      </div>
    </div>
  );
}

function Gate({ runId, gate, onAnswered }: { runId: string; gate: string; onAnswered: () => void }) {
  const [feedback, setFeedback] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function answer(approved: boolean) {
    setBusy(true);
    setError('');
    try {
      await answerGate(runId, approved, feedback);
      setFeedback('');
      onAnswered();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card gate">
      <h3>Approve the {gate}</h3>
      <p>Read the {gate} on the right. Approve it to continue, or say what to change and the agents will revise it.</p>
      <textarea rows={3} value={feedback} onChange={(e) => setFeedback(e.target.value)} placeholder="What should change? (needed to request changes)" />
      {error && <p className="error" role="alert">{error}</p>}
      <div className="actions">
        <button onClick={() => answer(true)} disabled={busy}>Approve</button>
        <button className="secondary" onClick={() => answer(false)} disabled={busy || !feedback.trim()}>Request changes</button>
      </div>
    </div>
  );
}
