import hashlib
import hmac

from fastapi import Header, HTTPException

from .config import settings


def matches(given: str | None, expected: str) -> None:
    if not expected:
        raise HTTPException(503, "This endpoint's secret is not set in .env")
    if not hmac.compare_digest((given or "").encode(), expected.encode()):
        raise HTTPException(401, "Bad secret")


def admin(x_admin_key: str | None = Header(None)):
    matches(x_admin_key, settings.admin_key)


def tool(x_api_secret: str | None = Header(None)):
    matches(x_api_secret, settings.tool_secret)


def bolna(x_webhook_secret: str | None = Header(None)):
    matches(x_webhook_secret, settings.bolna_webhook_secret)


def whatsapp_signature(body: bytes, header: str | None) -> None:
    if not settings.whatsapp_app_secret:
        raise HTTPException(503, "WHATSAPP_APP_SECRET is not set in .env")
    good = "sha256=" + hmac.new(settings.whatsapp_app_secret.encode(), body, hashlib.sha256).hexdigest()
    matches(header, good)
