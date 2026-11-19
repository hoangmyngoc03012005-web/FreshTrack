from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.models import User
from app.auth.permissions import DEMAND_EDITORS, Function, Level, level_of
from app.auth.security import COOKIE_NAME, decode_token
from app.db import get_db

_NOT_LOGGED_IN = "Bạn cần đăng nhập để sử dụng chức năng này."
_FORBIDDEN = "Bạn không có quyền thực hiện thao tác này."


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    claims = decode_token(token) if token else None
    # The role is always read from the database, never from the token.
    user = db.get(User, claims["sub"]) if claims else None
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, _NOT_LOGGED_IN)
    return user


def require(function: Function, *allowed: Level) -> Callable[..., User]:
    """Allow a route only for roles whose matrix level on `function` is in `allowed`."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        if level_of(user.role, function) not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, _FORBIDDEN)
        return user

    return dependency


def require_demand_editor(user: User = Depends(require(Function.F1, Level.EDIT))) -> User:
    if user.role not in DEMAND_EDITORS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, _FORBIDDEN)
    return user
