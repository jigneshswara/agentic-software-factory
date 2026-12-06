import { useEffect, useState } from 'react';
import { completeSignIn, idToken, signIn, signOut, userEmail } from './auth.ts';
import { NewRun } from './NewRun.tsx';
import { RunList } from './RunList.tsx';
import { RunView } from './RunView.tsx';

function useHashRoute(): [string, (to: string) => void] {
  const [hash, setHash] = useState(window.location.hash || '#/');
  useEffect(() => {
    const onChange = () => setHash(window.location.hash || '#/');
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return [hash, (to) => (window.location.hash = to)];
}

export default function App() {
  const [ready, setReady] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const [error, setError] = useState('');
  const [route, go] = useHashRoute();

  useEffect(() => {
    completeSignIn()
      .then(idToken)
      .then((t) => setSignedIn(Boolean(t)))
      .catch((e: Error) => setError(e.message))
      .finally(() => setReady(true));
  }, []);

  if (!ready) return null;

  const runMatch = route.match(/^#\/runs\/([a-z0-9]+)$/);
  return (
    <>
      <nav className="top">
        <a href="#/" className="brand">Agentic Software Factory</a>
        {signedIn && (
          <div className="nav-right">
            <a href="#/new" className="button">New app</a>
            <span className="muted">{userEmail()}</span>
            <button className="link" onClick={signOut}>Sign out</button>
          </div>
        )}
      </nav>
      <main>
        {error && <p className="error" role="alert">{error}</p>}
        {!signedIn ? (
          <div className="card hero">
            <h1>From brief to a running app on AWS</h1>
            <p>Describe what you need. AI agents write the spec, design the architecture, write and review the code, test it and deploy it to your AWS account.</p>
            <button onClick={signIn}>Sign in</button>
          </div>
        ) : runMatch ? (
          <RunView runId={runMatch[1]} />
        ) : route === '#/new' ? (
          <NewRun onCreated={(id) => go(`#/runs/${id}`)} />
        ) : (
          <>
            <h2>Your apps</h2>
            <RunList open={(id) => go(`#/runs/${id}`)} />
          </>
        )}
      </main>
    </>
  );
}
