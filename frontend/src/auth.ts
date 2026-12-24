// Optional Google sign-in through Supabase, with plain fetch (no supabase-js).
// Only used when /api/health says auth_required (backend/app/auth.py, docs/LOGIN_AND_INBOX.md).
//
//   SignIn button ──▶ {SUPABASE_URL}/auth/v1/authorize?provider=google&redirect_to=<this page>
//                       └─ Google ─▶ Supabase ─▶ back here with  #access_token=...&expires_in=...
//   main.tsx: captureRedirect() reads that fragment ONCE, saves it to localStorage, cleans the URL
//   api.ts:   every request sends  Authorization: Bearer <access_token>
//             a token close to expiry is refreshed with the refresh_token first
//   Sign out: forget the token (and tell Supabase, best effort)

const KEY = "continuity.session";

type Session = { access_token: string; refresh_token: string; expires_at: number }; // expires_at: unix seconds

export type AuthConfig = { url: string; anonKey: string };
let config: AuthConfig | null = null; // set from /api/health by App

export function configure(c: AuthConfig | null) {
  config = c;
}

/** The public sign-in settings from /api/health, or null when the server has no SUPABASE_URL. */
export function authConfig(h: { supabase_url?: string; supabase_anon_key?: string }): AuthConfig | null {
  return h.supabase_url ? { url: h.supabase_url, anonKey: h.supabase_anon_key ?? "" } : null;
}

function load(): Session | null {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) ?? "null") as Session | null;
    return s?.access_token ? s : null;
  } catch {
    return null;
  }
}

function save(s: Session | null) {
  if (s) localStorage.setItem(KEY, JSON.stringify(s));
  else localStorage.removeItem(KEY);
}

const nowS = () => Math.floor(Date.now() / 1000);

/** The current access token, or null when signed out. */
export function token(): string | null {
  return load()?.access_token ?? null;
}

export function signedIn(): boolean {
  return token() !== null;
}

/** An error from the sign-in redirect (e.g. the user cancelled), shown on the sign-in page. */
export let redirectError: string | null = null;

/**
 * Supabase sends the user back with the session in the URL fragment. Our hash router also uses the
 * fragment, so this must run before the app renders: it saves the token and resets the hash to "#/".
 */
export function captureRedirect() {
  const hash = window.location.hash.replace(/^#/, "");
  if (hash.startsWith("/")) return; // one of our own routes, e.g. "#/loads/LD-1042"
  if (!hash.includes("access_token=") && !hash.includes("error=")) return;
  const p = new URLSearchParams(hash);
  const access = p.get("access_token");
  if (access) {
    const expiresIn = Number(p.get("expires_in") ?? "3600");
    save({ access_token: access, refresh_token: p.get("refresh_token") ?? "", expires_at: nowS() + expiresIn });
  } else {
    redirectError = p.get("error_description") ?? p.get("error");
  }
  window.history.replaceState(null, "", `${window.location.pathname}${window.location.search}#/`);
}

/**
 * Where the "Sign in with Google" button goes. Supabase is asked to send the user back to the site root
 * (the address on its allowed list), and site/js/site.js forwards "/#access_token=..." on to /app/.
 */
export function signInUrl(c: AuthConfig): string {
  const back = `${window.location.origin}/`;
  return `${c.url}/auth/v1/authorize?provider=google&redirect_to=${encodeURIComponent(back)}`;
}

/** Swap the refresh token for a new access token when the current one has under a minute left. */
async function refreshIfNeeded(): Promise<void> {
  const s = load();
  if (!s || !config || !s.refresh_token || s.expires_at - nowS() > 60) return;
  try {
    const res = await fetch(`${config.url}/auth/v1/token?grant_type=refresh_token`, {
      method: "POST",
      headers: { "Content-Type": "application/json", apikey: config.anonKey },
      body: JSON.stringify({ refresh_token: s.refresh_token }),
    });
    if (!res.ok) throw new Error(String(res.status));
    const body = await res.json();
    save({ access_token: body.access_token, refresh_token: body.refresh_token ?? "",
           expires_at: nowS() + Number(body.expires_in ?? 3600) });
  } catch {
    save(null); // refresh failed: the next request gets a 401 and the app shows the sign-in page
  }
}

/** Headers to add to an API request (empty when signed out or login is off). */
export async function authHeaders(): Promise<Record<string, string>> {
  await refreshIfNeeded();
  const t = token();
  return t ? { Authorization: `Bearer ${t}` } : {};
}

/** For plain links (document preview, packet PDF) that cannot send a header: ?access_token=... */
export function withToken(url: string): string {
  const t = token();
  return t ? `${url}${url.includes("?") ? "&" : "?"}access_token=${encodeURIComponent(t)}` : url;
}

/** Called when the server says 401: the token is gone or expired, so show the sign-in page again. */
export function forget() {
  save(null);
}

export async function signOut() {
  const t = token();
  save(null);
  if (t && config) {
    // Best effort: tell Supabase to end the session. The local token is already gone either way.
    await fetch(`${config.url}/auth/v1/logout`, {
      method: "POST",
      headers: { apikey: config.anonKey, Authorization: `Bearer ${t}` },
    }).catch(() => undefined);
  }
  window.location.reload();
}
