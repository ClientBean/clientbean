import secrets
import threading
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    AuthenticatedActor,
    auth_rate_limiter,
    client_ip,
    create_access_token,
    get_current_actor,
    hash_password,
    record_audit_log,
    verify_password,
)
from app.models.entities import User
from app.schemas.auth import (
    AuthStatusResponse,
    ChangePasswordRequest,
    LoginRequest,
    SetupRequest,
    TokenResponse,
    UserSummary,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.get("/status", response_model=AuthStatusResponse)
def auth_status(db: Session = Depends(get_db)):
    user_count = db.query(User).count()
    return AuthStatusResponse(needs_setup=user_count == 0, auth_enabled=True)


@router.post("/setup", response_model=TokenResponse, status_code=201)
def setup_initial_admin(
    payload: SetupRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    auth_rate_limiter.check(f"setup:{ip}")

    existing_count = db.query(User).count()
    if existing_count > 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Initial setup already completed. Please sign in.",
        )

    user = User(
        username=payload.username.strip().lower(),
        email=payload.email.lower() if payload.email else None,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role="admin",
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.flush()

    record_audit_log(
        db,
        actor=user.username,
        action="auth.initial_setup",
        resource_type="user",
        resource_id=user.id,
        ip_address=ip,
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(user.id, user.username, user.role)
    return TokenResponse(
        access_token=token,
        user=UserSummary(
            id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            created_at=user.created_at,
        ),
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    auth_rate_limiter.check(f"login:{ip}")

    username = payload.username.strip().lower()
    user = db.query(User).filter(User.username == username).first()

    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        record_audit_log(
            db,
            actor=username,
            action="auth.login_failed",
            resource_type="user",
            ip_address=ip,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    user.last_login_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        actor=user.username,
        action="auth.login",
        resource_type="user",
        resource_id=user.id,
        ip_address=ip,
    )
    db.commit()

    token = create_access_token(user.id, user.username, user.role)
    return TokenResponse(
        access_token=token,
        user=UserSummary(
            id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            role=user.role,
            created_at=user.created_at,
        ),
    )


@router.get("/me", response_model=UserSummary)
def get_me(
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    if actor.is_service or actor.user_id is None:
        return UserSummary(username=actor.username, role=actor.role, is_service=True)

    user = db.query(User).filter(User.id == actor.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return UserSummary(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        created_at=user.created_at,
    )


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    actor: AuthenticatedActor = Depends(get_current_actor),
    db: Session = Depends(get_db),
):
    if actor.is_service or actor.user_id is None:
        raise HTTPException(status_code=400, detail="Service actors cannot change password")

    user = db.query(User).filter(User.id == actor.user_id).first()
    if not user or not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Current password is incorrect")

    user.password_hash = hash_password(payload.new_password)
    record_audit_log(
        db,
        actor=user.username,
        action="auth.password_changed",
        resource_type="user",
        resource_id=user.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return {"message": "Password updated successfully"}


# --- Sign-in from the `clientbean` command -----------------------------------------------------
# The command proves itself with the service token from the user's own config file, gets a code
# that works once for 60 seconds, and opens the browser with it. No password to type.

_codes: dict[str, tuple[int, float]] = {}
_codes_lock = threading.Lock()


class CodeRequest(BaseModel):
    code: str = Field(min_length=10, max_length=100)


class PasswordReset(BaseModel):
    username: str = Field(min_length=3, max_length=100, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=72)


def _require_service(actor: AuthenticatedActor) -> None:
    if not actor.is_service:
        raise HTTPException(status_code=403, detail="Only the clientbean command can do this")


def _owner(db: Session) -> User:
    user = db.query(User).filter(User.is_active.is_(True)).order_by(User.id).first()
    if not user:
        user = User(username="owner", password_hash=hash_password(secrets.token_urlsafe(32)), role="admin", is_active=True)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


@router.post("/cli-code")
def cli_code(actor: AuthenticatedActor = Depends(get_current_actor), db: Session = Depends(get_db)):
    _require_service(actor)
    user = _owner(db)
    code, now = secrets.token_urlsafe(24), time.monotonic()
    with _codes_lock:
        for old in [c for c, (_, exp) in _codes.items() if exp < now]:
            _codes.pop(old)
        _codes[code] = (user.id, now + 60)
    return {"code": code}


@router.post("/exchange", response_model=TokenResponse)
def exchange_code(payload: CodeRequest, request: Request, db: Session = Depends(get_db)):
    auth_rate_limiter.check(f"exchange:{client_ip(request)}")
    with _codes_lock:
        user_id, expires = _codes.pop(payload.code, (None, 0))
    user = db.get(User, user_id) if user_id and expires >= time.monotonic() else None
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="This sign-in link has expired. Run clientbean again.")
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return TokenResponse(
        access_token=create_access_token(user.id, user.username, user.role),
        user=UserSummary(id=user.id, username=user.username, email=user.email, full_name=user.full_name,
                         role=user.role, created_at=user.created_at))


@router.post("/cli-password")
def cli_password(payload: PasswordReset, actor: AuthenticatedActor = Depends(get_current_actor), db: Session = Depends(get_db)):
    _require_service(actor)
    user = _owner(db)
    user.username, user.password_hash = payload.username.lower(), hash_password(payload.password)
    record_audit_log(db, actor="cli", action="auth.password_set", resource_type="user", resource_id=user.id)
    db.commit()
    return {"username": user.username}
