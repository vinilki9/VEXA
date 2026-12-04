from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Branch,
    City,
    DispatcherAutomationChangeHistory,
    DispatcherAutomationSettings,
    DispatcherProfile,
    User,
)
from app.security import get_current_dispatcher


router = APIRouter(
    prefix="/api/v1/dispatch/automation",
    tags=["Dispatcher Automation"],
)


def _profile(db: Session, user: User) -> DispatcherProfile:
    profile = db.get(DispatcherProfile, user.id)
    if profile is None or not profile.is_active:
        raise HTTPException(403, "Доступ диспетчера запрещён")
    if profile.role == "dispatcher":
        branch = db.get(Branch, profile.branch_id) if profile.branch_id else None
        if branch is None or not branch.is_active:
            raise HTTPException(403, "Филиал диспетчера недоступен")
    elif profile.role != "chief_dispatcher":
        raise HTTPException(403, "Недостаточно прав")
    return profile


def _resolve_scope(
    db: Session,
    profile: DispatcherProfile,
    city_id: UUID | None,
    branch_id: UUID | None,
):
    if profile.role == "dispatcher":
        branch = db.get(Branch, profile.branch_id)
        if city_id is not None and city_id != branch.city_id:
            raise HTTPException(404, "Настройки автоматизации не найдены")
        if branch_id is not None and branch_id != branch.id:
            raise HTTPException(404, "Настройки автоматизации не найдены")
        city_id, branch_id = branch.city_id, branch.id
    elif city_id is None:
        raise HTTPException(422, "Необходимо указать city_id")

    city = db.get(City, city_id)
    if city is None or not city.is_active:
        raise HTTPException(404, "Город не найден или отключён")
    branch = None
    if branch_id is not None:
        branch = db.get(Branch, branch_id)
        if branch is None or not branch.is_active or branch.city_id != city.id:
            raise HTTPException(404, "Филиал не найден в указанном городе")
    return city, branch


def get_effective_dispatcher_automation(
    db: Session,
    city_id: UUID,
    branch_id: UUID | None,
) -> dict:
    if branch_id is not None:
        branch_setting = db.scalar(
            select(DispatcherAutomationSettings).where(
                DispatcherAutomationSettings.city_id == city_id,
                DispatcherAutomationSettings.branch_id == branch_id,
            )
        )
        if branch_setting is not None:
            return {
                "enabled": branch_setting.enabled,
                "settings_id": branch_setting.id,
                "scope": "branch",
                "inherited": False,
            }

    city_setting = db.scalar(
        select(DispatcherAutomationSettings).where(
            DispatcherAutomationSettings.city_id == city_id,
            DispatcherAutomationSettings.branch_id.is_(None),
        )
    )
    if city_setting is not None:
        return {
            "enabled": city_setting.enabled,
            "settings_id": city_setting.id,
            "scope": "city",
            "inherited": branch_id is not None,
        }

    # Backward-compatible default: preserve the existing automatic dispatch
    # and dynamic-pricing behavior until a chief dispatcher changes the mode.
    return {
        "enabled": True,
        "settings_id": None,
        "scope": "defaults",
        "inherited": True,
    }


class AutomationModeUpdate(BaseModel):
    enabled: bool


@router.get("")
def get_automation_mode(
    city_id: UUID | None = None,
    branch_id: UUID | None = None,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    city, branch = _resolve_scope(db, profile, city_id, branch_id)
    mode = get_effective_dispatcher_automation(
        db, city.id, branch.id if branch else None
    )
    return {
        **mode,
        "city_id": str(city.id),
        "branch_id": str(branch.id) if branch else None,
    }


@router.put("")
def update_automation_mode(
    payload: AutomationModeUpdate,
    city_id: UUID,
    branch_id: UUID | None = None,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    if profile.role != "chief_dispatcher":
        raise HTTPException(403, "Изменять режим автоматизации может только главный диспетчер")

    city, branch = _resolve_scope(db, profile, city_id, branch_id)
    resolved_branch_id = branch.id if branch else None

    # Serialize concurrent creation/update for both city and branch scopes.
    db.scalar(select(City).where(City.id == city.id).with_for_update())
    query = select(DispatcherAutomationSettings).where(
        DispatcherAutomationSettings.city_id == city.id,
        DispatcherAutomationSettings.branch_id == resolved_branch_id
        if resolved_branch_id is not None
        else DispatcherAutomationSettings.branch_id.is_(None),
    ).with_for_update()
    setting = db.scalar(query)
    now = datetime.now(timezone.utc)

    if setting is None:
        setting = DispatcherAutomationSettings(
            city_id=city.id,
            branch_id=resolved_branch_id,
            enabled=payload.enabled,
            created_at=now,
            updated_at=now,
        )
        db.add(setting)
        action = "created"
        old_values = None
    else:
        old_values = {"enabled": setting.enabled}
        setting.enabled = payload.enabled
        setting.updated_at = now
        action = "updated"

    db.flush()
    new_values = {"enabled": setting.enabled}
    db.add(
        DispatcherAutomationChangeHistory(
            settings_id=setting.id,
            city_id=city.id,
            branch_id=resolved_branch_id,
            changed_by_user_id=dispatcher.id,
            action=action,
            old_values=old_values,
            new_values=new_values,
            changed_at=now,
        )
    )
    db.commit()
    db.refresh(setting)
    return {
        "success": True,
        "message": "Режим автоматизации сохранён",
        "enabled": setting.enabled,
        "scope": "branch" if branch else "city",
        "inherited": False,
        "city_id": str(city.id),
        "branch_id": str(branch.id) if branch else None,
    }


@router.get("/history")
def get_automation_mode_history(
    city_id: UUID | None = None,
    branch_id: UUID | None = None,
    limit: int = 50,
    dispatcher: User = Depends(get_current_dispatcher),
    db: Session = Depends(get_db),
):
    profile = _profile(db, dispatcher)
    city, branch = _resolve_scope(db, profile, city_id, branch_id)
    query = select(DispatcherAutomationChangeHistory).where(
        DispatcherAutomationChangeHistory.city_id == city.id
    )
    if profile.role == "dispatcher":
        query = query.where(
            DispatcherAutomationChangeHistory.branch_id == branch.id
        )
    elif branch is not None:
        query = query.where(
            DispatcherAutomationChangeHistory.branch_id == branch.id
        )
    rows = db.scalars(
        query.order_by(DispatcherAutomationChangeHistory.changed_at.desc()).limit(
            max(1, min(limit, 100))
        )
    ).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "action": row.action,
                "old_values": row.old_values,
                "new_values": row.new_values,
                "changed_by_user_id": str(row.changed_by_user_id),
                "changed_at": row.changed_at.isoformat(),
                "scope": "branch" if row.branch_id else "city",
            }
            for row in rows
        ]
    }
