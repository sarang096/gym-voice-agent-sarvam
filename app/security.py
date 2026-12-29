import hashlib
import hmac
import logging
from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Header, HTTPException

from .config import settings

log = logging.getLogger("auth")

# Seconds this server's clock may differ from Supabase's. Without it, a server running even
# 2 seconds slow refuses every new sign-in, because the token looks issued in the future.
CLOCK_LEEWAY = 30


def matches(given: str | None, expected: str) -> None:
    if not expected:
        raise HTTPException(503, "This endpoint's secret is not set in .env")
    if not hmac.compare_digest((given or "").encode(), expected.encode()):
        raise HTTPException(401, "Bad secret")


def tool(authorization: str | None = Header(None)):
    """Sarvam sends the secret as a bearer token when the agent uses one of its functions."""
    scheme, _, token = (authorization or "").partition(" ")
    matches(token if scheme.lower() == "bearer" else None, settings.tool_secret)


def call_token(contact_id: str) -> str:
    """Goes out with a call and comes back with its result. Sarvam signs the results of campaigns but not of single
    calls, so this is how we know a result is real. It is different for every call and can't be guessed."""
    return hmac.new(settings.sarvam_webhook_secret.encode(), contact_id.encode(), hashlib.sha256).hexdigest()


def sarvam(result: dict) -> str:
    """Checks a call result and returns the contact_id it is proven to belong to."""
    if not settings.sarvam_webhook_secret:
        raise HTTPException(503, "SARVAM_WEBHOOK_SECRET is not set in .env")
    ours = (result.get("webhook_config") or {}).get("metadata") or {}
    contact_id = str(ours.get("contact_id") or "")
    matches(str(ours.get("token") or ""), call_token(contact_id))
    return contact_id


def whatsapp_signature(body: bytes, header: str | None) -> None:
    if not settings.whatsapp_app_secret:
        raise HTTPException(503, "WHATSAPP_APP_SECRET is not set in .env")
    good = "sha256=" + hmac.new(settings.whatsapp_app_secret.encode(), body, hashlib.sha256).hexdigest()
    matches(header, good)


# ------------------------------------------------------------ gym owner logins
@dataclass
class User:
    id: str  # Supabase Auth user id
    email: str


@lru_cache
def _signing_keys() -> jwt.PyJWKClient:
    """Supabase's public keys. Fetched once and cached; a rotated key is fetched when first seen."""
    return jwt.PyJWKClient(f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json",
                           cache_keys=True, lifespan=3600)


def owner(authorization: str | None = Header(None)) -> User:
    """The signed-in gym owner, from the Supabase access token the website sends.

    The backend never sees passwords: Supabase checks them and signs a short-lived token,
    and this only verifies the signature, the audience and the expiry."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Sign in first.")
    try:
        if settings.supabase_jwt_secret:  # projects still on Supabase's legacy shared secret
            claims = jwt.decode(token, settings.supabase_jwt_secret, algorithms=["HS256"], audience="authenticated",
                                leeway=CLOCK_LEEWAY)
        elif settings.supabase_url:
            key = _signing_keys().get_signing_key_from_jwt(token).key
            claims = jwt.decode(token, key, algorithms=["ES256", "RS256"], audience="authenticated",
                                issuer=f"{settings.supabase_url.rstrip('/')}/auth/v1", leeway=CLOCK_LEEWAY)
        else:
            raise HTTPException(503, "SUPABASE_URL is not set in .env")
    except (jwt.PyJWTError, jwt.PyJWKClientError) as e:
        # The reason, never the token. "did not contain any signing keys" means the project
        # still signs with the legacy secret: set SUPABASE_JWT_SECRET.
        log.info("Sign-in token refused: %s", e)
        raise HTTPException(401, "Your session has expired. Sign in again.")
    if not claims.get("sub"):  # the public anon key is a token too, but belongs to nobody
        raise HTTPException(401, "Sign in first.")
    return User(id=claims["sub"], email=claims.get("email") or "")
