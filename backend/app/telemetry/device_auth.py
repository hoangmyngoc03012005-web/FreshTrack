"""Authentication for devices posting temperature records over HTTP (NFR03)."""
import hmac
import secrets

from fastapi import Header, HTTPException, status

from app.config import PROJECT_ROOT, settings

KEY_FILE = PROJECT_ROOT / "database" / ".device_key"


def device_key() -> str:
    if settings.device_api_key:
        return settings.device_api_key
    if not KEY_FILE.exists():
        KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
        KEY_FILE.write_text(secrets.token_urlsafe(32), encoding="ascii")
    return KEY_FILE.read_text(encoding="ascii").strip()


def require_device(x_device_key: str | None = Header(default=None)) -> None:
    if not x_device_key or not hmac.compare_digest(x_device_key, device_key()):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Thiết bị chưa được xác thực.")
