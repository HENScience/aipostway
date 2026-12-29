"""认证、加密与凭证哈希工具。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.fernet import Fernet

from app.core.config import get_settings

ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 260_000)
    return f"pbkdf2_sha256$260000${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt_b64, dk_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.b64decode(salt_b64), int(rounds)
        )
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except Exception:
        return False


def create_token(subject: str, token_type: str, extra: dict | None = None) -> tuple[str, datetime]:
    s = get_settings()
    now = datetime.now(timezone.utc)
    ttl = (
        timedelta(minutes=s.access_token_ttl_minutes)
        if token_type == ACCESS_TOKEN_TYPE
        else timedelta(days=s.refresh_token_ttl_days)
    )
    exp = now + ttl
    payload = {"sub": subject, "type": token_type, "iat": now, "exp": exp, "jti": secrets.token_hex(8)}
    if extra:
        payload.update(extra)
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), exp


def decode_token(token: str, expected_type: str) -> dict:
    s = get_settings()
    try:
        payload = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])
    except jwt.PyJWTError as exc:
        from app.core.errors import UnauthorizedError

        raise UnauthorizedError() from exc
    if payload.get("type") != expected_type:
        from app.core.errors import UnauthorizedError

        raise UnauthorizedError()
    return payload


def encrypt_secret(plaintext: str) -> str:
    return Fernet(get_settings().secret_key.encode()).encrypt(plaintext.encode()).decode()


def decrypt_secret(ciphertext: str) -> str:
    return Fernet(get_settings().secret_key.encode()).decrypt(ciphertext.encode()).decode()


def mask_secret(plaintext: str) -> str:
    if len(plaintext) <= 10:
        return "****"
    return f"{plaintext[:6]}****{plaintext[-4:]}"


def generate_api_key() -> tuple[str, str, str]:
    raw = "apik_" + secrets.token_urlsafe(32)
    prefix = raw[:12]
    return raw, prefix, hash_api_key(raw)


def hash_api_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()
