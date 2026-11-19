from pydantic import BaseModel, ConfigDict, Field

from app.auth.permissions import Role

_USERNAME_PATTERN = r"^[a-zA-Z0-9_.-]+$"


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    username: str
    display_name: str
    role: Role


class PermissionOut(BaseModel):
    code: str
    name: str
    level: str


class SessionOut(BaseModel):
    user: UserOut
    permissions: list[PermissionOut]


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=_USERNAME_PATTERN)
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=8, max_length=128)
    role: Role


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    password: str | None = Field(default=None, min_length=8, max_length=128)
    role: Role | None = None
