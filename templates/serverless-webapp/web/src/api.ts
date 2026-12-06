// API client. The API base URL comes from /config.json, written at deploy time.
let base: Promise<string> | undefined;

function apiBase(): Promise<string> {
  base ??= fetch('/config.json')
    .then((r) => r.json())
    .then((c: { apiUrl: string }) => c.apiUrl.replace(/\/$/, ''));
  return base;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${await apiBase()}${path}`, {
    ...init,
    headers: { 'content-type': 'application/json', ...(init.headers ?? {}) },
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : undefined;
  if (!res.ok) throw new Error(data?.error ?? `request failed (${res.status})`);
  return data as T;
}
