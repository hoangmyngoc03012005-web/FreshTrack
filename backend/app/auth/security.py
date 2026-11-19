import secrets
import time
import uuid

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import PROJECT_ROOT, settings

COOKIE_NAME = "freshtrack_session"
_ALGORITHM = "HS256"
_SECRET_FILE = PROJECT_ROOT / "database" / ".jwt_secret"

_hasher = PasswordHasher()
# Verified when the username does not exist, so both failures take similar time.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))
_revoked: dict[str, int] = {}


def _load_secret() -> str:
    if settings.jwt_secret:
        return settings.jwt_secret
    if not _SECRET_FILE.exists():
        _SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
        _SECRET_FILE.write_text(secrets.token_urlsafe(48), encoding="ascii")
    return _SECRET_FILE.read_text(encoding="ascii").strip()


_SECRET = _load_secret()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def create_token(user_id: str) -> str:
    now = int(time.time())
    claims = {
        "sub": user_id,
        "jti": uuid.uuid4().hex,
        "iat": now,
        "exp": now + settings.session_hours * 3600,
    }
    return jwt.encode(claims, _SECRET, algorithm=_ALGORITHM)


def decode_token(token: str) -> dict | None:
    try:
        claims = jwt.decode(
            token, _SECRET, algorithms=[_ALGORITHM], options={"require": ["exp", "sub", "jti"]}
        )
    except jwt.PyJWTError:
        return None
    return None if claims["jti"] in _revoked else claims


def revoke_token(claims: dict) -> None:
    now = int(time.time())
    for jti in [jti for jti, expires in _revoked.items() if expires <= now]:
        del _revoked[jti]
    _revoked[claims["jti"]] = claims["exp"]
