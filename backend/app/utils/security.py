"""Password hashing, JWT authentication, and secure token helpers."""

import base64
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken


def hash_password(password: str) -> str:
    """Hash a plain-text password using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain-text password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except ValueError:
        return False


def create_access_token(
    user_id: int,
    email: str,
    secret_key: str,
    algorithm: str = "HS256",
    expires_minutes: int = 60,
) -> Tuple[str, str, datetime]:
    """Create a signed JWT access token with unique jti and expiration."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=expires_minutes)
    jti = uuid.uuid4().hex
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, secret_key, algorithm=algorithm)
    return token, jti, expires_at


def decode_access_token(token: str, secret_key: str, algorithm: str = "HS256") -> Dict[str, Any]:
    """Decode and validate a signed JWT access token."""
    return jwt.decode(token, secret_key, algorithms=[algorithm])


def generate_integration_token() -> str:
    """Generate a high-entropy write-only product integration token."""
    return f"pm_{secrets.token_urlsafe(32)}"


def hash_integration_token(token: str) -> str:
    """Hash an integration token with SHA-256 for indexed database lookup."""
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def token_prefix(token: str) -> str:
    """Return a non-sensitive display prefix for an integration token."""
    clean = token.strip()
    if len(clean) <= 10:
        return f"{clean[:4]}..."
    return f"{clean[:10]}..."


def _fernet_from_secret(secret_key: str) -> Fernet:
    digest = hashlib.sha256(f"product-manager-token-key:{secret_key}".encode("utf-8")).digest()
    fernet_key = base64.urlsafe_b64encode(digest)
    return Fernet(fernet_key)


def encrypt_integration_token(token: str, secret_key: str) -> str:
    """Encrypt a product integration token so only the authenticated owner can retrieve it."""
    return _fernet_from_secret(secret_key).encrypt(token.encode("utf-8")).decode("utf-8")


def decrypt_integration_token(encrypted_token: str, secret_key: str) -> Optional[str]:
    """Decrypt a stored integration token; returns None if key rotation invalidated it."""
    try:
        return _fernet_from_secret(secret_key).decrypt(encrypted_token.encode("utf-8")).decode("utf-8")
    except InvalidToken:
        return None


def hash_content(text: str) -> str:
    """Compute a normalized SHA-256 digest of feedback text."""
    normalized = " ".join(text.strip().split()).lower()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

