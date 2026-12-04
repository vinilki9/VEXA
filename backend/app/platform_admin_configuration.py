from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (
    Branch, City, DynamicPricingChangeHistory, DynamicPricingSettings,
    DispatcherAutomationChangeHistory, DispatcherAutomationSettings,
    DynamicPricingApproval, User,
)
from app.platform_admin_auth import get_current_platform_admin


router = APIRouter(
    prefix="/api/v1/platform-admin/configuration",
    tags=["Platform Admin Configuration"],
    dependencies=[Depends(get_current_platform_admin)],
)


def _settings_item(settings: DynamicPricingSettings, city: City, branch_name: str | None, history_count: int) -> dict:
    return {
        "id": str(settings.id),
        "city_id": str(city.id),
        "city_code": city.code,
        "city_name": city.name,
        "branch_id": str(settings.branch_id) if settings.branch_id else None,
        "branch_name": branch_name,
        "scope": "branch" if settings.branch_id else "city",
        "is_active": settings.is_active,
        "max_multiplier": str(settings.max_multiplier),
        "driver_radius_km": str(settings.driver_radius_km),
        "driver_distance_start_multiplier": str(settings.driver_distance_start_multiplier),
        "driver_distance_threshold_km": str(settings.driver_distance_threshold_km),
        "driver_distance_threshold_multiplier": str(settings.driver_distance_threshold_multiplier),
        "driver_distance_step_km": str(settings.driver_distance_step_km),
        "driver_distance_step_multiplier": str(settings.driver_distance_step_multiplier),
        "weather_enabled": settings.weather_enabled,
        "weather_addition": str(settings.weather_addition),
        "traffic_enabled": settings.traffic_enabled,
        "traffic_addition": str(settings.traffic_addition),
        "demand_enabled": settings.demand_enabled,
        "demand_addition": str(settings.demand_addition),
        "other_enabled": settings.other_enabled,
        "other_addition": str(settings.other_addition),
        "created_at": settings.created_at.isoformat(),
        "updated_at": settings.updated_at.isoformat(),
        "history_count": history_count,
    }


@router.get("/dynamic-pricing")
def get_dynamic_pricing_configuration_audit(
    db: Session = Depends(get_db),
):
    """Read-only platform-wide view of persisted dynamic pricing settings and their audit history."""
    cities = db.scalars(select(City).where(City.is_active.is_(True)).order_by(City.name)).all()
    rows = db.execute(
        select(DynamicPricingSettings, City, Branch.name)
        .join(City, City.id == DynamicPricingSettings.city_id)
        .outerjoin(Branch, Branch.id == DynamicPricingSettings.branch_id)
        .where(City.is_active.is_(True))
        .order_by(City.name, Branch.name)
    ).all()

    counts = {
        (city_id, branch_id): int(count)
        for city_id, branch_id, count in db.execute(
            select(
                DynamicPricingChangeHistory.city_id,
                DynamicPricingChangeHistory.branch_id,
                func.count(DynamicPricingChangeHistory.id),
            ).group_by(
                DynamicPricingChangeHistory.city_id,
                DynamicPricingChangeHistory.branch_id,
            )
        ).all()
    }

    items = [
        _settings_item(
            settings,
            city,
            branch_name,
            int(counts.get((settings.city_id, settings.branch_id), 0)),
        )
        for settings, city, branch_name in rows
    ]

    forecast_rows = db.execute(
        text(
            """
            WITH latest_scope AS (
                SELECT city_id, branch_id, MAX(generated_at) AS generated_at
                FROM demand_forecast_snapshots
                GROUP BY city_id, branch_id
            )
            SELECT
                c.id AS city_id,
                c.code AS city_code,
                c.name AS city_name,
                c.timezone AS timezone,
                s.branch_id AS branch_id,
                b.name AS branch_name,
                MAX(s.generated_at) AS generated_at,
                SUM(s.forecast_orders) AS forecast_orders,
                MAX(s.forecast_shortage) AS peak_shortage,
                SUM(CASE WHEN s.forecast_shortage > 0 THEN 1 ELSE 0 END) AS shortage_hours,
                AVG(CASE WHEN s.actual_orders IS NOT NULL
                    THEN ABS(s.forecast_orders - s.actual_orders) END) AS mae_orders,
                AVG(CASE WHEN s.actual_drivers_available IS NOT NULL
                    THEN ABS(s.forecast_drivers_available - s.actual_drivers_available) END) AS mae_drivers,
                SUM(CASE WHEN s.actual_orders IS NOT NULL THEN 1 ELSE 0 END) AS evaluated_hours
            FROM latest_scope latest
            JOIN demand_forecast_snapshots s
              ON s.city_id = latest.city_id
             AND (
                 s.branch_id = latest.branch_id
                 OR (s.branch_id IS NULL AND latest.branch_id IS NULL)
             )
             AND s.generated_at = latest.generated_at
            JOIN cities c ON c.id = s.city_id
            LEFT JOIN branches b ON b.id = s.branch_id
            WHERE c.is_active IS TRUE
            GROUP BY c.id, c.code, c.name, c.timezone, s.branch_id, b.name
            ORDER BY c.name, b.name
            """
        )
    ).mappings().all()
    forecast_summary = [
        {
            "city_id": str(row["city_id"]),
            "city_code": row["city_code"],
            "city_name": row["city_name"],
            "timezone": row["timezone"],
            "branch_id": str(row["branch_id"]) if row["branch_id"] else None,
            "branch_name": row["branch_name"],
            "generated_at": row["generated_at"].isoformat(),
            "forecast_orders": float(row["forecast_orders"] or 0),
            "peak_shortage": int(row["peak_shortage"] or 0),
            "shortage_hours": int(row["shortage_hours"] or 0),
            "mae_orders": float(row["mae_orders"]) if row["mae_orders"] is not None else None,
            "mae_drivers": float(row["mae_drivers"]) if row["mae_drivers"] is not None else None,
            "evaluated_hours": int(row["evaluated_hours"] or 0),
        }
        for row in forecast_rows
    ]
    configured_city_ids = {item["city_id"] for item in items if item["scope"] == "city"}

    automation_rows = db.execute(
        select(DispatcherAutomationSettings, City, Branch.name)
        .join(City, City.id == DispatcherAutomationSettings.city_id)
        .outerjoin(Branch, Branch.id == DispatcherAutomationSettings.branch_id)
        .where(City.is_active.is_(True))
        .order_by(City.name, Branch.name)
    ).all()
    automation_history_rows = db.execute(
        select(
            DispatcherAutomationChangeHistory,
            City.name,
            Branch.name,
            User.username,
        )
        .join(City, City.id == DispatcherAutomationChangeHistory.city_id)
        .outerjoin(Branch, Branch.id == DispatcherAutomationChangeHistory.branch_id)
        .join(User, User.id == DispatcherAutomationChangeHistory.changed_by_user_id)
        .order_by(DispatcherAutomationChangeHistory.changed_at.desc())
        .limit(50)
    ).all()
    automation_history_items = [
        {
            "id": str(history.id),
            "city_name": city_name,
            "branch_name": branch_name,
            "action": history.action,
            "old_enabled": (
                history.old_values.get("enabled")
                if history.old_values else None
            ),
            "new_enabled": history.new_values.get("enabled"),
            "old_shadow_mode": (
                history.old_values.get("shadow_mode")
                if history.old_values else None
            ),
            "new_shadow_mode": history.new_values.get("shadow_mode"),
            "changed_by_username": username,
            "changed_at": history.changed_at.isoformat(),
        }
        for history, city_name, branch_name, username in automation_history_rows
    ]
    automation_history_counts = {
        (city_id, branch_id): int(count)
        for city_id, branch_id, count in db.execute(
            select(
                DispatcherAutomationChangeHistory.city_id,
                DispatcherAutomationChangeHistory.branch_id,
                func.count(DispatcherAutomationChangeHistory.id),
            ).group_by(
                DispatcherAutomationChangeHistory.city_id,
                DispatcherAutomationChangeHistory.branch_id,
            )
        ).all()
    }
    approval_rows = db.execute(
        select(DynamicPricingApproval, City.name, Branch.name)
        .join(City, City.id == DynamicPricingApproval.city_id)
        .outerjoin(Branch, Branch.id == DynamicPricingApproval.branch_id)
        .order_by(DynamicPricingApproval.created_at.desc())
        .limit(50)
    ).all()
    now = datetime.now(timezone.utc)
    approval_items = []
    for approval, city_name, branch_name in approval_rows:
        status = approval.status
        expiry = approval.expires_at
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if status == "pending" and expiry <= now:
            status = "expired"
        approval_items.append({
            "id": str(approval.id),
            "city_name": city_name,
            "branch_name": branch_name,
            "status": status,
            "decision_source": approval.decision_source,
            "decided_by_user_id": (
                str(approval.decided_by_user_id)
                if approval.decided_by_user_id else None
            ),
            "multiplier": approval.quote.get("dynamic_pricing_multiplier"),
            "adjustment_kopecks": approval.quote.get("fare_dynamic_adjustment_kopecks"),
            "created_at": approval.created_at.isoformat(),
            "decided_at": approval.decided_at.isoformat() if approval.decided_at else None,
            "decision_reason": approval.decision_reason,
        })

    approval_summary = {
        "total": len(approval_items),
        "pending": sum(1 for item in approval_items if item["status"] == "pending"),
        "approved_automation": sum(1 for item in approval_items if item["status"] == "approved" and item["decision_source"] == "automation"),
        "approved_dispatcher": sum(1 for item in approval_items if item["status"] == "approved" and item["decision_source"] == "dispatcher"),
        "rejected": sum(1 for item in approval_items if item["status"] == "rejected"),
        "expired": sum(1 for item in approval_items if item["status"] == "expired"),
    }

    automation_items = [
        {
            "id": str(setting.id),
            "city_id": str(city.id),
            "city_code": city.code,
            "city_name": city.name,
            "branch_id": str(setting.branch_id) if setting.branch_id else None,
            "branch_name": branch_name,
            "scope": "branch" if setting.branch_id else "city",
            "enabled": setting.enabled,
            "shadow_mode": setting.shadow_mode,
            "updated_at": setting.updated_at.isoformat(),
            "history_count": int(
                automation_history_counts.get((setting.city_id, setting.branch_id), 0)
            ),
        }
        for setting, city, branch_name in automation_rows
    ]

    return {
        "items": items,
        "forecast_summary": forecast_summary,
        "cities": [
            {
                "id": str(city.id),
                "code": city.code,
                "name": city.name,
                "timezone": city.timezone,
                "has_city_settings": str(city.id) in configured_city_ids,
                "has_branch_overrides": any(
                    item["city_id"] == str(city.id) and item["scope"] == "branch"
                    for item in items
                ),
            }
            for city in cities
        ],
        "automation_items": automation_items,
        "automation_history_items": automation_history_items,
        "approval_items": approval_items,
        "approval_summary": approval_summary,
        "automation_summary": {
            "explicit_settings": len(automation_items),
            "enabled_settings": sum(1 for item in automation_items if item["enabled"]),
            "manual_settings": sum(1 for item in automation_items if not item["enabled"]),
            "history_entries": sum(item["history_count"] for item in automation_items),
            "shadow_mode_settings": sum(1 for item in automation_items if item["shadow_mode"]),
            "default_mode": "enabled",
            "default_shadow_mode": False,
        },
        "summary": {
            "active_cities": len(cities),
            "configured_city_settings": len(configured_city_ids),
            "branch_overrides": sum(1 for item in items if item["scope"] == "branch"),
            "active_settings": sum(1 for item in items if item["is_active"]),
            "disabled_settings": sum(1 for item in items if not item["is_active"]),
        },
    }
