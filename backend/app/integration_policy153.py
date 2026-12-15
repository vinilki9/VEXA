"""Standalone FIX153 policy prototype; no network, persistence or provider activation.
The host MUST construct Actor from verified server-side authentication/authorization,
never from a client-supplied role or request body.
"""
from dataclasses import dataclass
from typing import Mapping

@dataclass(frozen=True)
class Actor:
    authenticated: bool
    platform_admin: bool

@dataclass(frozen=True)
class Integration:
    id: str
    title: str
    stage: str
    deferred: bool = False

CATALOG = (
    Integration('map', 'VEXA MAP', 'local_candidate'),
    Integration('routing', 'Маршрутизация и ETA', 'local_candidate'),
    Integration('payments', 'Платежи', 'deferred', True),
    Integration('payouts', 'Выплаты', 'deferred', True),
    Integration('sms', 'SMS', 'deferred', True),
    Integration('push', 'Push-уведомления', 'unverified'),
    Integration('documents', 'Проверка документов', 'unverified'),
    Integration('analytics', 'Аналитика', 'unverified'),
)

class AccessDenied(PermissionError):
    pass

class ChangeBlocked(RuntimeError):
    pass


def require_platform_admin(actor: Actor) -> None:
    if not isinstance(actor, Actor) or actor.authenticated is not True or actor.platform_admin is not True:
        raise AccessDenied('Доступ запрещён')


def inventory(actor: Actor) -> list[dict]:
    """Catalog only: never claims actual runtime connectivity or readiness."""
    require_platform_admin(actor)
    return [dict(id=i.id, title=i.title, preparation=i.stage,
                 live_status='not_verified', management_enabled=False,
                 activation_deferred=i.deferred) for i in CATALOG]


def validate_change(actor: Actor, integration_id: str, request: Mapping) -> None:
    """Fail closed. No activation/configuration is implemented by this candidate."""
    require_platform_admin(actor)
    item = next((i for i in CATALOG if i.id == integration_id), None)
    if item is None:
        raise ValueError('Неизвестная интеграция')
    if not isinstance(request, Mapping) or set(request) != {'enabled'} or type(request['enabled']) is not bool:
        raise ValueError('Недопустимый формат запроса')
    if item.deferred and request['enabled']:
        raise ChangeBlocked('Реальные платежи, выплаты и SMS отложены до приёмки')
    raise ChangeBlocked('Управление не подключено; изменение не выполнено')
