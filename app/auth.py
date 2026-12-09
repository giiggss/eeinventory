"""Signed-cookie sessions and CSRF helpers (no user account system)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

from . import config


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def sign_session(payload: dict) -> str:
    body = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(
        config.APP_SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return body + "." + signature


def parse_session(cookie_value: str | None) -> dict | None:
    if not cookie_value or "." not in cookie_value:
        return None
    body, signature = cookie_value.rsplit(".", 1)
    expected = hmac.new(
        config.APP_SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected):
        return None
    try:
        payload = json.loads(_b64decode(body))
    except (ValueError, json.JSONDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    return payload


def new_session() -> dict:
    return {
        "role": "anon",
        "csrf": secrets.token_hex(16),
        "exp": int(time.time()) + config.SESSION_HOURS * 3600,
    }


def session_expiry_seconds() -> int:
    return config.SESSION_HOURS * 3600


def check_password(value: str) -> bool:
    return hmac.compare_digest((value or "").encode("utf-8"), config.ACCESS_PASSWORD.encode("utf-8"))
