"""Create tables for an EMPTY disposable SQLite development database ONLY."""
from app.config import settings
from app.database import engine, Base
from app import (organization_models, auth_models, application_models, driver_transfer_models,
                 driver_order_offer_models, organization_access_models, legal_acceptance_models,
                 legal_dispatch_models)
from app import models  # noqa

if __name__ == '__main__':
    if settings.environment.lower() not in ('development','dev','test') or not settings.database_url.startswith('sqlite:'):
        raise RuntimeError('For disposable SQLite development only; use Alembic for PostgreSQL')
    Base.metadata.create_all(bind=engine)
    print('SQLite demo schema ready; no production migrations performed')
