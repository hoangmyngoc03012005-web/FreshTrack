"""F7.2 Manage User Role: only roles with level Sửa on F7 may use these routes."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import require
from app.auth.models import User
from app.auth.permissions import Function, Level, Role
from app.auth.schemas import UserCreate, UserOut, UserUpdate
from app.auth.security import hash_password
from app.db import get_db

router = APIRouter(
    prefix="/api/users", tags=["users"], dependencies=[Depends(require(Function.F7, Level.EDIT))]
)


def _next_user_id(db: Session) -> str:
    highest = db.scalar(select(func.max(User.user_id))) or "ND000"
    return f"ND{int(highest[2:]) + 1:03d}"


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db)) -> list[User]:
    return list(db.scalars(select(User).order_by(User.user_id)))


@router.get("/roles", response_model=list[Role])
def list_roles() -> list[Role]:
    return list(Role)


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, db: Session = Depends(get_db)) -> User:
    user = User(
        user_id=_next_user_id(db),
        username=body.username,
        display_name=body.display_name,
        password_hash=hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Tên đăng nhập đã tồn tại.") from None
    return user


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: str, body: UserUpdate, db: Session = Depends(get_db)) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy tài khoản.")
    if body.role is not None and body.role != user.role and user.role == Role.SYSTEM_ADMIN:
        admins = db.scalar(select(func.count()).select_from(User).where(User.role == Role.SYSTEM_ADMIN))
        if admins == 1:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Không thể đổi vai trò của Quản trị hệ thống cuối cùng."
            )
    if body.display_name is not None:
        user.display_name = body.display_name
    if body.role is not None:
        user.role = body.role
    if body.password is not None:
        user.password_hash = hash_password(body.password)
    db.commit()
    return user
