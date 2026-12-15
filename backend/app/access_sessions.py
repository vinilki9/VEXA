"""Server-side revocable bearer sessions. Never store bearer tokens."""
from datetime import datetime, timezone
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, Index, String, Uuid, select, update, delete
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base

ROLES = frozenset({"driver", "passenger", "dispatcher", "platform_admin"})

def utcnow():
    return datetime.now(timezone.utc)

def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

class AccessSession(Base):
    __tablename__ = "access_sessions"
    __table_args__ = (Index("ix_access_sessions_owner", "user_id", "role", "expires_at"),)
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

def new_session(db, user_id, role, expires_at):
    now = utcnow()
    if role not in ROLES or utc(expires_at) <= now:
        raise ValueError("Invalid session")
    row = AccessSession(id=uuid4(), user_id=user_id, role=role, created_at=now, expires_at=expires_at)
    db.add(row)
    db.flush()
    return row

def session_valid(db, session_id, user_id, role):
    row = db.scalar(select(AccessSession).where(AccessSession.id == session_id,
        AccessSession.user_id == user_id, AccessSession.role == role,
        AccessSession.revoked_at.is_(None), AccessSession.expires_at > utcnow())
        .execution_options(populate_existing=True))
    return row is not None

def active_sessions(db, user_id, role):
    return db.scalars(select(AccessSession).where(AccessSession.user_id == user_id,
        AccessSession.role == role, AccessSession.revoked_at.is_(None),
        AccessSession.expires_at > utcnow()).order_by(AccessSession.created_at.desc()).limit(100)).all()

def revoke_sessions(db, user_id, role, session_id=None):
    stmt = update(AccessSession).where(AccessSession.user_id == user_id,
        AccessSession.role == role, AccessSession.revoked_at.is_(None))
    if session_id is not None:
        stmt = stmt.where(AccessSession.id == session_id)
    result = db.execute(stmt.values(revoked_at=utcnow()))
    return result.rowcount


def prune_expired_sessions(db, before):
    """Keep a retention interval chosen by the operator; never remove a live session."""
    if utc(before) > utcnow():
        raise ValueError("Cutoff must be in the past")
    return db.execute(delete(AccessSession).where(AccessSession.expires_at < before)).rowcount
