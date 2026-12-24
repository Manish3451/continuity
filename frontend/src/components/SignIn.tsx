// Sign-in page, shown only when the backend has login switched on (health.auth_required).
// One button: Google sign-in through Supabase (src/auth.ts). Invite-only is enforced by the backend.

import { authConfig, redirectError, signInUrl } from "../auth";
import { useData } from "../data";

export default function SignIn() {
  const { health } = useData();
  const config = health ? authConfig(health) : null;
  return (
    <main className="page signin">
      <section className="panel" aria-labelledby="signin-title">
        <div className="vstack">
          <h1 id="signin-title">Sign in to Continuity</h1>
          <p className="muted">This desk is invite-only. Use the Google account your admin added.</p>
          {redirectError && <div className="notice err" role="alert">Sign-in failed: {redirectError}</div>}
          {config ? (
            <a className="pill go" href={signInUrl(config)}>Sign in with Google</a>
          ) : (
            <div className="notice err" role="alert">
              Login is on, but SUPABASE_URL is not set on the server. See docs/LOGIN_AND_INBOX.md.
            </div>
          )}
        </div>
      </section>
    </main>
  );
}
