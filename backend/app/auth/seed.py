from sqlalchemy import func, select

from app.auth.models import User
from app.auth.permissions import Role
from app.auth.security import hash_password
from app.db import SessionLocal

# Fictional accounts for the demo only (NFR04): no real names or personal data.
DEMO_PASSWORD = "FreshTrack@2026"
DEMO_USERS = [
    ("ND001", "dieuphoi01", "Điều phối Demo", Role.COORDINATOR),
    ("ND002", "giamsat01", "Giám sát Demo", Role.COLD_CHAIN_MONITOR),
    ("ND003", "taixe01", "Tài xế Demo", Role.DRIVER),
    ("ND004", "quanly01", "Quản lý Demo", Role.OPERATIONS_MANAGER),
    ("ND005", "quantri01", "Quản trị Demo", Role.SYSTEM_ADMIN),
]


def seed_demo_users() -> None:
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(User)):
            return
        db.add_all(
            User(
                user_id=user_id,
                username=username,
                display_name=display_name,
                password_hash=hash_password(DEMO_PASSWORD),
                role=role,
            )
            for user_id, username, display_name, role in DEMO_USERS
        )
        db.commit()
