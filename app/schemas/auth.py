from datetime import datetime
from pydantic import BaseModel, EmailStr, Field


class SetupRequest(BaseModel):
    username: str = Field(min_length=3, max_length=100, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=72)
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, max_length=255)


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=72)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=8, max_length=72)


class UserSummary(BaseModel):
    id: int | None = None
    username: str
    email: str | None = None
    full_name: str | None = None
    role: str
    is_service: bool = False
    created_at: datetime | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary


class AuthStatusResponse(BaseModel):
    needs_setup: bool
    auth_enabled: bool = True
