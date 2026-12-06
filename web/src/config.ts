export interface Config {
  apiUrl: string;
  region: string;
  userPoolClientId: string;
  authDomain: string;
}

let cached: Promise<Config> | undefined;

export function loadConfig(): Promise<Config> {
  cached ??= fetch('/config.json').then((r) => {
    if (!r.ok) throw new Error('config.json is missing; deploy the platform or create public/config.json');
    return r.json();
  });
  return cached;
}
