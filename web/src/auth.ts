// Sign-in with Cognito managed login (authorization code + PKCE). Tokens live in sessionStorage.
import { loadConfig } from './config.ts';
import { challengeFor, randomString } from './pkce.ts';

interface Tokens {
  idToken: string;
  refreshToken?: string;
  expiresAt: number;
}

const KEY = 'asf.tokens';
const redirectUri = () => `${window.location.origin}/`;

function saved(): Tokens | undefined {
  const raw = sessionStorage.getItem(KEY);
  return raw ? (JSON.parse(raw) as Tokens) : undefined;
}

function save(t: Tokens) {
  sessionStorage.setItem(KEY, JSON.stringify(t));
}

export async function signIn(): Promise<void> {
  const cfg = await loadConfig();
  const verifier = randomString(48);
  const state = randomString(16);
  sessionStorage.setItem('asf.pkce', JSON.stringify({ verifier, state }));
  const params = new URLSearchParams({
    response_type: 'code',
    client_id: cfg.userPoolClientId,
    redirect_uri: redirectUri(),
    scope: 'openid email profile',
    state,
    code_challenge_method: 'S256',
    code_challenge: await challengeFor(verifier),
  });
  window.location.assign(`https://${cfg.authDomain}/oauth2/authorize?${params}`);
}

export async function signOut(): Promise<void> {
  const cfg = await loadConfig();
  sessionStorage.removeItem(KEY);
  const params = new URLSearchParams({ client_id: cfg.userPoolClientId, logout_uri: redirectUri() });
  window.location.assign(`https://${cfg.authDomain}/logout?${params}`);
}

async function tokenRequest(body: Record<string, string>): Promise<Tokens> {
  const cfg = await loadConfig();
  const res = await fetch(`https://${cfg.authDomain}/oauth2/token`, {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ client_id: cfg.userPoolClientId, ...body }),
  });
  if (!res.ok) throw new Error('sign-in failed; please try again');
  const data = await res.json();
  return {
    idToken: data.id_token,
    refreshToken: data.refresh_token ?? body.refresh_token,
    expiresAt: Date.now() + (data.expires_in - 60) * 1000,
  };
}

/** Finish a redirect from the login page, if this page load is one. */
export async function completeSignIn(): Promise<void> {
  const url = new URL(window.location.href);
  const code = url.searchParams.get('code');
  if (!code) return;
  const pkce = JSON.parse(sessionStorage.getItem('asf.pkce') ?? '{}');
  sessionStorage.removeItem('asf.pkce');
  window.history.replaceState({}, '', url.pathname);
  if (pkce.state !== url.searchParams.get('state')) throw new Error('sign-in state did not match; please try again');
  save(await tokenRequest({ grant_type: 'authorization_code', code, redirect_uri: redirectUri(), code_verifier: pkce.verifier }));
}

export async function idToken(): Promise<string | undefined> {
  const t = saved();
  if (!t) return undefined;
  if (Date.now() < t.expiresAt) return t.idToken;
  if (!t.refreshToken) return undefined;
  try {
    const fresh = await tokenRequest({ grant_type: 'refresh_token', refresh_token: t.refreshToken });
    save(fresh);
    return fresh.idToken;
  } catch {
    sessionStorage.removeItem(KEY);
    return undefined;
  }
}

export function userEmail(): string | undefined {
  const t = saved();
  if (!t) return undefined;
  try {
    const payload = JSON.parse(atob(t.idToken.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return payload.email;
  } catch {
    return undefined;
  }
}
