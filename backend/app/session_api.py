"""Users can inspect and revoke only their own sessions in the current role."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from app.database import get_db
from app.security import bearer, decode_session_token, get_current_driver, get_current_passenger, get_current_dispatcher
from app.platform_admin_auth import get_current_platform_admin
from app.access_sessions import active_sessions, revoke_sessions

router = APIRouter(prefix="/api/v1/auth/sessions", tags=["Access sessions"])

def owner(credentials: HTTPAuthorizationCredentials = Depends(bearer), db: Session = Depends(get_db)):
    user_id, role, session_id = decode_session_token(credentials, db)
    checker = {"driver": get_current_driver, "passenger": get_current_passenger,
               "dispatcher": get_current_dispatcher, "platform_admin": get_current_platform_admin}[role]
    checker(credentials, db)
    return user_id, role, session_id

@router.get("")
def list_sessions(response: Response, identity=Depends(owner), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "private, no-store"
    user_id, role, current_id = identity
    return {"sessions": [{"id": row.id, "created_at": row.created_at, "expires_at": row.expires_at,
                          "current": row.id == current_id} for row in active_sessions(db, user_id, role)]}

@router.post("/logout")
def logout(identity=Depends(owner), db: Session = Depends(get_db)):
    user_id, role, session_id = identity
    revoke_sessions(db, user_id, role, session_id)
    db.commit()
    return {"success": True}

@router.post("/revoke-all")
def revoke_all(identity=Depends(owner), db: Session = Depends(get_db)):
    user_id, role, _ = identity
    count = revoke_sessions(db, user_id, role)
    db.commit()
    return {"success": True, "revoked": count}

@router.delete("/{session_id}")
def revoke_one(session_id: UUID, identity=Depends(owner), db: Session = Depends(get_db)):
    user_id, role, _ = identity
    count = revoke_sessions(db, user_id, role, session_id)
    if not count:
        raise HTTPException(404, "Сессия не найдена")
    db.commit()
    return {"success": True}
