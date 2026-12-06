// Routes for the app. The template ships one example resource, "notes"; replace or extend it.
import { HttpError, Router } from './router.ts';
import type { Store } from './store.ts';

export function buildRouter(store: Store): Router {
  const router = new Router();

  router.add('GET', '/health', () => ({ status: 200, body: { status: 'ok' } }));

  router.add('GET', '/notes', async () => ({ status: 200, body: await store.list('NOTE') }));

  router.add('GET', '/notes/{id}', async ({ params }) => {
    const note = await store.get('NOTE', params.id);
    if (!note) throw new HttpError(404, 'note not found');
    return { status: 200, body: note };
  });

  router.add('POST', '/notes', async ({ body }) => ({ status: 201, body: await store.put('NOTE', validateNote(body)) }));

  router.add('PUT', '/notes/{id}', async ({ params, body }) => {
    if (!(await store.get('NOTE', params.id))) throw new HttpError(404, 'note not found');
    return { status: 200, body: await store.put('NOTE', validateNote(body), params.id) };
  });

  router.add('DELETE', '/notes/{id}', async ({ params }) => {
    if (!(await store.remove('NOTE', params.id))) throw new HttpError(404, 'note not found');
    return { status: 204 };
  });

  return router;
}

export function validateNote(body: unknown): { title: string; text: string } {
  if (typeof body !== 'object' || body === null) throw new HttpError(400, 'body must be an object');
  const { title, text } = body as Record<string, unknown>;
  if (typeof title !== 'string' || !title.trim() || title.length > 200) {
    throw new HttpError(400, 'title is required (up to 200 characters)');
  }
  if (text !== undefined && (typeof text !== 'string' || text.length > 10_000)) {
    throw new HttpError(400, 'text must be a string up to 10,000 characters');
  }
  return { title: title.trim(), text: (text as string | undefined) ?? '' };
}
