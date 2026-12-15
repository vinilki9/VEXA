
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import User
from app.organization_access_models import PlatformAdmin
from app.security import verify_password, _create_token, _decode_token
from app.login_guard import check_login_attempt


router = APIRouter(
    prefix="/api/v1/platform-admin/auth",
    tags=["Platform Admin Authentication"],
)

bearer = HTTPBearer(auto_error=False)


class PlatformAdminLogin(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class PlatformAdminTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class PlatformAdminMeResponse(BaseModel):
    id: UUID
    username: str


def create_platform_admin_access_token(user_id: UUID, db: Session) -> str:
    return _create_token(user_id, "platform_admin", db)


def get_current_platform_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Требуется авторизация главного администратора",
        headers={"WWW-Authenticate": "Bearer"},
    )

    user_id, token_type = _decode_token(credentials, db)
    if token_type != "platform_admin":
        raise unauthorized

    user = db.get(User, user_id)

    if user is None or not user.is_active:
        raise unauthorized

    admin = db.get(PlatformAdmin, user_id)

    if admin is None:
        raise unauthorized

    return user


@router.post(
    "/login",
    response_model=PlatformAdminTokenResponse,
)
def platform_admin_login(
    payload: PlatformAdminLogin,
    db: Session = Depends(get_db),
):
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Неверный логин или пароль",
    )

    username = payload.username.strip()
    check_login_attempt("platform_admin", username)

    user = db.scalar(
        select(User).where(User.username == username)
    )

    if user is None or not user.is_active:
        raise unauthorized

    if not user.password_hash:
        raise unauthorized

    if not verify_password(
        payload.password,
        user.password_hash,
    ):
        raise unauthorized

    admin = db.get(PlatformAdmin, user.id)

    if admin is None:
        raise unauthorized

    access_token = create_platform_admin_access_token(user.id, db)

    return PlatformAdminTokenResponse(
        access_token=access_token,
        expires_in=settings.access_token_minutes * 60,
    )


@router.get(
    "/me",
    response_model=PlatformAdminMeResponse,
)
def platform_admin_me(
    user: User = Depends(get_current_platform_admin),
):
    """Verify the platform-admin token and return the logged-in account."""
    return PlatformAdminMeResponse(id=user.id, username=user.username)
