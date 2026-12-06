import { useEffect, useState, type FormEvent } from 'react';
import { api } from './api.ts';

interface Note {
  id: string;
  title: string;
  text: string;
  createdAt: string;
}

export default function App() {
  const [notes, setNotes] = useState<Note[]>([]);
  const [title, setTitle] = useState('');
  const [error, setError] = useState('');

  const load = () => api<Note[]>('/notes').then(setNotes).catch((e: Error) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  async function add(e: FormEvent) {
    e.preventDefault();
    setError('');
    try {
      await api('/notes', { method: 'POST', body: JSON.stringify({ title }) });
      setTitle('');
      await load();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <main>
      <h1>Notes</h1>
      <form onSubmit={add}>
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="New note" aria-label="Note title" />
        <button type="submit" disabled={!title.trim()}>Add</button>
      </form>
      {error && <p role="alert" className="error">{error}</p>}
      <ul>
        {notes.map((n) => (
          <li key={n.id}>{n.title}</li>
        ))}
      </ul>
    </main>
  );
}
