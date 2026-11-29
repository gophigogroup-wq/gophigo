import os
import hashlib
from typing import Optional
from passlib.context import CryptContext
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from fastapi import Request, Response

# Pull secret key from Render Environment Variables (fallback only for local dev)
SECRET_KEY = os.getenv("SECRET_KEY", "gophigo-change-this-in-render-env-2026")
SESSION_MAX_AGE = 60 * 60 * 24 * 7  # 7 days in seconds

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
serializer = URLSafeTimedSerializer(SECRET_KEY)


def hash_password(plain_password: str) -> str:
    """Hash a new password using bcrypt."""
    return pwd_context.hash(plain_password)


def verify_and_upgrade_password(plain_password: str, stored_hash: str) -> tuple[bool, Optional[str]]:
    """
    Verify password against bcrypt OR legacy SHA-256.
    Returns (is_valid, new_bcrypt_hash_if_upgraded).
    """
    if not stored_hash:
        return False, None

    # Modern bcrypt hash
    if stored_hash.startswith("$2b$") or stored_hash.startswith("$2a$"):
        return pwd_context.verify(plain_password, stored_hash), None

    # Legacy SHA-256 hash: verify and automatically return a new bcrypt hash
    legacy_sha256 = hashlib.sha256(plain_password.encode()).hexdigest()
    if legacy_sha256 == stored_hash:
        return True, hash_password(plain_password)

    return False, None


def set_signed_cookie(response: Response, key: str, value: str) -> None:
    """Set an HttpOnly, cryptographically signed session cookie."""
    signed_token = serializer.dumps(value, salt=f"gophigo-{key}")
    response.set_cookie(
        key=key,
        value=signed_token,
        max_age=SESSION_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=os.getenv("RENDER", "") != "",  # Automatically True on Render HTTPS
    )


def get_signed_cookie(request: Request, key: str) -> Optional[str]:
    """Read and verify a signed cookie. Returns None if tampered or expired."""
    raw_token = request.cookies.get(key)
    if not raw_token:
        return None
    try:
        return serializer.loads(raw_token, salt=f"gophigo-{key}", max_age=SESSION_MAX_AGE)
    except (BadSignature, SignatureExpired):
        return None
