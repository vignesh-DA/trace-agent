"""Clerk session verification and owner checks for personal accounts."""

import os
import re
from functools import lru_cache

import jwt
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from src.core.store import db


def enabled():
    return os.getenv("CLERK_ENABLED", "false").lower() == "true"


@lru_cache(maxsize=1)
def verifier():
    issuer = os.environ["CLERK_ISSUER"].rstrip("/")
    jwks = os.environ["CLERK_JWKS_URL"]
    parties = {value.strip() for value in os.environ["CLERK_AUTHORIZED_PARTIES"].split(",") if value.strip()}
    if not issuer.startswith("https://") or not jwks.startswith("https://") or not parties:
        raise RuntimeError("Clerk issuer, JWKS URL and authorized parties are required")
    return issuer, jwt.PyJWKClient(jwks, timeout=5), parties


def current_user(request: Request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Clerk session required")
    try:
        issuer, keys, parties = verifier()
        key = keys.get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], issuer=issuer,
                            options={"require": ["exp", "iat", "sub", "iss"], "verify_aud": False})
        owner = claims["sub"]
        if claims.get("azp") not in parties or not isinstance(owner, str) or not owner.startswith("user_"):
            raise ValueError("Invalid session")
        return owner
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, "Invalid Clerk session") from None


async def enforce_owner(request: Request, call_next):
    if not enabled():
        return await call_next(request)
    path = request.url.path.rstrip("/")
    # GitHub verifies its own signature.
    if request.method == "POST" and path == "/api/v1/github/webhook":
        return await call_next(request)
    if request.method == "POST" and re.fullmatch(r"/api/v1/webhooks/gcp/[0-9a-f-]{36}", path):
        return await call_next(request)
    try:
        owner = current_user(request)
        request.state.owner = owner
        if (request.method, path) in {("GET", "/api/v1/github"),
                                     ("POST", "/api/v1/github/select"),
                                     ("POST", "/api/v1/github/dry-run"),
                                     ("POST", "/api/v1/connections/github/verify")}:
            if owner != os.getenv("GITHUB_TRACE_OWNER_USER_ID"):
                if os.getenv("GITHUB_TRACE_OWNER_USER_ID") or not os.getenv("GITHUB_ACCOUNT_ID", "").isdecimal():
                    return JSONResponse({"detail": "GitHub workspace is not linked to this account"}, status_code=404)
                with db() as conn:
                    linked = conn.execute("SELECT 1 FROM github_connections WHERE owner_user_id=%s AND account=%s",
                                          (owner, int(os.getenv("GITHUB_ACCOUNT_ID") or 0))).fetchone()
                if not linked:
                    return JSONResponse({"detail": "GitHub workspace is not linked to this account"}, status_code=404)
            return await call_next(request)
        base = "/api/v1/incidents"
        if (request.method, path) == ("GET", "/api/v1/me"):
            with db() as conn:
                conn.execute("INSERT INTO user_profiles(owner_user_id) VALUES (%s) ON CONFLICT DO NOTHING", (owner,))
            return JSONResponse({"owner_user_id": owner})
        if (request.method, path) in {("GET", base), ("POST", base + "/intake"),
            ("GET", "/api/v1/connections/status"), ("GET", "/api/v1/connections/gcp/projects"),
            ("POST", "/api/v1/connections/github/start"), ("POST", "/api/v1/connections/github/callback"),
            ("GET", "/api/v1/connections/gcp"), ("POST", "/api/v1/connections/gcp"),
            ("POST", "/api/v1/connections/gcp/verify")}:
            return await call_next(request)
        match = re.fullmatch(re.escape(base) + r"/([^/]+)(/review|/events)?", path)
        evidence = re.fullmatch(r"/api/v1/evidence/([^/]+)", path)
        if match and ((request.method == "GET" and match[2] in (None, "/events"))
                      or (request.method == "POST" and match[2] == "/review")):
            with db() as conn:
                exists = conn.execute("SELECT 1 FROM incidents WHERE id=%s AND owner_user_id=%s",
                                      (match[1], owner)).fetchone()
        elif evidence and request.method == "GET":
            with db() as conn:
                exists = conn.execute("""SELECT 1 FROM evidence_items e JOIN incidents i ON i.id=e.incident_id
                    WHERE e.evidence_id=%s AND i.owner_user_id=%s""", (evidence[1], owner)).fetchone()
        else:
            return JSONResponse({"detail": "Route unavailable in personal mode"}, status_code=404)
        if not exists:
            return JSONResponse({"detail": "Resource unavailable"}, status_code=404)
        return await call_next(request)
    except HTTPException as exc:
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
