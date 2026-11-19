from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.auth.models import User
from app.auth.permissions import Function, level_of
from app.auth.schemas import LoginIn, PermissionOut, SessionOut, UserOut
from app.auth.security import (
    COOKIE_NAME,
    create_token,
    decode_token,
    revoke_token,
    verify_password,
)
from app.config import settings
from app.db import get_db

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _session_of(user: User) -> SessionOut:
    return SessionOut(
        user=UserOut.model_validate(user),
        permissions=[
            PermissionOut(code=function.name, name=function.value, level=level_of(user.role, function).value)
            for function in Function
        ],
    )


@router.post("/login", response_model=SessionOut)
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)) -> SessionOut:
    user = db.scalar(select(User).where(User.username == body.username))
    if not verify_password(user.password_hash if user else None, body.password) or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Tên đăng nhập hoặc mật khẩu không đúng.")
    response.set_cookie(
        COOKIE_NAME,
        create_token(user.user_id),
        max_age=settings.session_hours * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )
    return _session_of(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE_NAME)
    claims = decode_token(token) if token else None
    if claims:
        revoke_token(claims)
    response.delete_cookie(COOKIE_NAME, path="/")


@router.get("/me", response_model=SessionOut)
def me(user: User = Depends(get_current_user)) -> SessionOut:
    return _session_of(user)
