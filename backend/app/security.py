
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import settings
from app.access_sessions import ROLES, new_session, session_valid
from app.database import get_db
from app.models import (
    DispatcherProfile,
    DriverProfile,
    PassengerProfile,
    User,
)


pwd_context = CryptContext(
    schemes=["bcrypt"],
    deprecated="auto",
)

bearer = HTTPBearer(auto_error=False)
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return pwd_context.verify(password, password_hash)
    except (ValueError, TypeError):
        return False


def _create_token(user_id: UUID, token_type: str, db: Session) -> str:
    now = datetime.now(timezone.utc)
    expires = now + timedelta(minutes=settings.access_token_minutes)
    row = new_session(db, user_id, token_type, expires)
    payload = {"sub": str(user_id), "exp": expires, "iat": now,
               "jti": str(row.id), "iss": "vexa", "aud": "vexa-api",
               "token_type": token_type}
    token = jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)
    db.commit()
    return token


def create_access_token(user_id: UUID, db: Session) -> str:
    return _create_token(user_id, "dispatcher", db)


def create_passenger_access_token(user_id: UUID, db: Session) -> str:
    return _create_token(user_id, "passenger", db)


def create_driver_access_token(user_id: UUID, db: Session) -> str:
    return _create_token(user_id, "driver", db)


def decode_session_token(credentials, db: Session):
    unauthorized = HTTPException(status_code=401, detail="Требуется авторизация",
                                 headers={"WWW-Authenticate": "Bearer"})
    if credentials is None or credentials.scheme.lower() != "bearer" or len(credentials.credentials) > 4096:
        raise unauthorized
    try:
        payload = jwt.decode(credentials.credentials, settings.secret_key,
            algorithms=[ALGORITHM], issuer="vexa", audience="vexa-api",
            options={"require_exp": True, "require_iat": True, "require_jti": True,
                     "require_iss": True, "require_aud": True, "require_sub": True})
        user_id, session_id = UUID(payload["sub"]), UUID(payload["jti"])
        role = payload.get("token_type")
        if not isinstance(role, str) or role not in ROLES:
            raise unauthorized
    except (JWTError, ValueError, TypeError, KeyError, AttributeError):
        raise unauthorized
    if not session_valid(db, session_id, user_id, role):
        raise unauthorized
    return user_id, role, session_id


def _decode_token(credentials, db: Session):
    user_id, role, _ = decode_session_token(credentials, db)
    return user_id, role


def get_current_dispatcher(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Требуется авторизация диспетчера",
        headers={"WWW-Authenticate": "Bearer"},
    )

    user_id, token_type = _decode_token(credentials, db)

    db.info.pop("vexa_platform_dispatch_actor", None)
    if token_type not in {"dispatcher", "platform_admin"}:
        raise unauthorized

    user = db.get(User, user_id)

    if user is None or not user.is_active:
        raise unauthorized

    if token_type == "platform_admin":
        from app.organization_access_models import PlatformAdmin
        if db.get(PlatformAdmin, user_id) is None:
            raise unauthorized
        db.info["vexa_platform_dispatch_actor"] = user_id
        return user

    profile = db.get(DispatcherProfile, user_id)

    if profile is None or not profile.is_active:
        raise unauthorized

    return user


def get_current_passenger(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Требуется авторизация пассажира",
        headers={"WWW-Authenticate": "Bearer"},
    )

    user_id, token_type = _decode_token(credentials, db)

    if token_type != "passenger":
        raise unauthorized

    user = db.get(User, user_id)

    if user is None or not user.is_active:
        raise unauthorized

    profile = db.get(PassengerProfile, user_id)

    if profile is None or not profile.is_active:
        raise unauthorized

    return user


def get_current_driver(
    credentials: HTTPAuthorizationCredentials = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Требуется авторизация водителя",
        headers={"WWW-Authenticate": "Bearer"},
    )

    user_id, token_type = _decode_token(credentials, db)

    if token_type != "driver":
        raise unauthorized

    user = db.get(User, user_id)

    if user is None or not user.is_active:
        raise unauthorized

    profile = db.get(DriverProfile, user_id)

    if profile is None or not profile.is_active:
        raise unauthorized

    return user


def dispatch_scope_profile(db: Session, user_id: UUID):
    """Request-local scope, never creates a persistent dispatcher role."""
    if db.info.get("vexa_platform_dispatch_actor") == user_id:
        from app.organization_access_models import PlatformAdmin
        user = db.get(User, user_id, populate_existing=True)
        if user is None or not user.is_active or db.get(PlatformAdmin, user_id, populate_existing=True) is None:
            raise HTTPException(403, "Доступ администратора отозван")
        return SimpleNamespace(user_id=user_id, role="chief_dispatcher", branch_id=None, is_active=True)
    return db.get(DispatcherProfile, user_id)


def get_strict_dispatcher(credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)):
    _, role = _decode_token(credentials, db)
    if role != "dispatcher":
        raise HTTPException(403, "Требуется роль сотрудника поддержки")
    return get_current_dispatcher(credentials, db)
