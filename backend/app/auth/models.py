from sqlalchemy import Enum as SqlEnum
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.auth.permissions import Role
from app.db import Base


class User(Base):
    """Data store D8: exactly these five fields, no real personal data (NFR04)."""

    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(
        SqlEnum(Role, native_enum=False, length=30, values_callable=lambda e: [m.value for m in e])
    )
