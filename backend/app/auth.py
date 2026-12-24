"""Optional login with Supabase (Google sign-in). OFF unless SUPABASE_JWT_SECRET is set in .env.

    browser ── signs in with Google at Supabase ──▶ gets an access token (a JWT)
    browser ── GET /api/loads   Authorization: Bearer <jwt> ──▶ require_user()
                                                                 ├─ login off (no secret)   → let it through
                                                                 ├─ /api/health, /api/inbox/*, /api/twilio/*,
                                                                 │  /api/integrations/*     → let it through
                                                                 │  (they have their own shared secrets)
                                                                 ├─ no / bad / expired token → 401
                                                                 ├─ email not in ALLOWED_EMAILS → 403
                                                                 └─ ok → request.state.user = {"email", "sub"}

A JWT is three base64 parts: header.payload.signature. Supabase signs it with the project's JWT
secret (HS256). We check the signature with the same secret, then "exp" (not expired) and
"aud" == "authenticated" (a signed-in user, not the public anon key).

Plain <a href> links (document preview, packet PDF) cannot send a header, so GET requests may
also pass the token as ?access_token=<jwt>.
"""

from __future__ import annotations

from typing import Annotated

import jwt
from fastapi import Header, HTTPException, Request

from app import config

OPEN_PATHS = ("/api/health",)
OPEN_PREFIXES = ("/api/inbox/", "/api/integrations/", "/api/twilio/")  # server-to-server, own secret or signature
AUDIENCE = "authenticated"


def _cfg(key: str) -> str:
    """One setting from .env (tests replace this function)."""
    return config.get(key)


def auth_required() -> bool:
    """Fail closed: the JWT secret alone switches login on, even if SUPABASE_URL is missing."""
    return bool(_cfg("SUPABASE_JWT_SECRET"))


def public_config() -> dict:
    """What the browser needs to start a sign-in. The anon key is public by design (it is in every
    Supabase web page); the JWT secret is never sent anywhere."""
    out: dict = {"auth_required": auth_required()}
    if out["auth_required"] and _cfg("SUPABASE_URL"):
        out["supabase_url"] = _cfg("SUPABASE_URL").rstrip("/")
        out["supabase_anon_key"] = _cfg("SUPABASE_ANON_KEY")
    return out


def allowed_emails() -> set[str]:
    return {e.strip().lower() for e in _cfg("ALLOWED_EMAILS").split(",") if e.strip()}


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def verify(token: str) -> dict:
    """Check a Supabase access token. Returns its claims, or raises 401/403."""
    try:
        claims = jwt.decode(token, _cfg("SUPABASE_JWT_SECRET"), algorithms=["HS256"], audience=AUDIENCE,
                            options={"require": ["exp", "aud", "sub"]})
    except jwt.ExpiredSignatureError as e:
        raise _unauthorized("sign-in expired, please sign in again") from e
    except jwt.InvalidTokenError as e:
        raise _unauthorized("invalid sign-in token") from e
    allow = allowed_emails()
    email = str(claims.get("email", "")).lower()
    if allow and email not in allow:
        raise HTTPException(403, "this account is not invited")
    return claims


def _token(request: Request, authorization: str | None) -> str:
    if authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            return value.strip()
    if request.method == "GET":
        return request.query_params.get("access_token", "")
    return ""


def require_user(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    """FastAPI dependency on the /api router (app/main.py). Does nothing while login is off."""
    path = request.url.path
    if not auth_required() or path in OPEN_PATHS or path.startswith(OPEN_PREFIXES):
        return
    token = _token(request, authorization)
    if not token:
        raise _unauthorized("sign in required")
    claims = verify(token)
    request.state.user = {"email": claims.get("email"), "sub": claims.get("sub")}
