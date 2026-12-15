"""Read-only integration inventory; no provider credentials or activation."""
from typing import Literal
from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel
from app.integration_policy153 import Actor, inventory
from app.models import User
from app.platform_admin_auth import get_current_platform_admin

router = APIRouter(prefix="/api/v1/platform-admin/integrations", tags=["Platform Admin Integrations"])


class IntegrationItem(BaseModel):
    id: Literal['map', 'routing', 'payments', 'payouts', 'sms', 'push', 'documents', 'analytics']
    title: str
    preparation: Literal['local_candidate', 'deferred', 'unverified']
    live_status: Literal['not_verified']
    management_enabled: Literal[False]
    activation_deferred: bool


class IntegrationInventory(BaseModel):
    schema_version: Literal['vexa.integration-inventory.v1']
    read_only: Literal[True]
    items: list[IntegrationItem]


@router.get("", response_model=IntegrationInventory)
def get_integration_inventory(response: Response, admin: User = Depends(get_current_platform_admin)):
    # The dependency verifies the bearer session, active user and PlatformAdmin row.
    # No client-supplied role and no settings object, secrets, or provider calls.
    response.headers['Cache-Control'] = 'private, no-store'
    return IntegrationInventory(schema_version='vexa.integration-inventory.v1', read_only=True,
                                items=[IntegrationItem(**row) for row in inventory(Actor(True, True))])
