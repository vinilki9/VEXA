from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.dispatcher_automation_api import get_effective_dispatcher_automation
from app.models import Branch, City, DispatcherAutomationSettings


def make_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return engine, sessionmaker(bind=engine)()


def test_automation_defaults_to_enabled_for_backward_compatibility():
    engine, db = make_db()
    try:
        city = City(code="obolensk", name="Оболенск", is_active=True)
        db.add(city)
        db.flush()
        result = get_effective_dispatcher_automation(db, city.id, None)
        assert result["enabled"] is True
        assert result["shadow_mode"] is False
        assert result["scope"] == "defaults"
        assert result["inherited"] is True
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def test_branch_inherits_city_mode_and_can_override_it():
    engine, db = make_db()
    try:
        city = City(code="obolensk", name="Оболенск", is_active=True)
        db.add(city)
        db.flush()
        branch = Branch(city_id=city.id, name="Основной", is_active=True)
        db.add(branch)
        city_setting = DispatcherAutomationSettings(
            city_id=city.id,
            branch_id=None,
            enabled=False,
            shadow_mode=True,
        )
        db.add(city_setting)
        db.flush()

        inherited = get_effective_dispatcher_automation(db, city.id, branch.id)
        assert inherited["enabled"] is False
        assert inherited["shadow_mode"] is True
        assert inherited["scope"] == "city"
        assert inherited["inherited"] is True

        branch_setting = DispatcherAutomationSettings(
            city_id=city.id,
            branch_id=branch.id,
            enabled=True,
            shadow_mode=False,
        )
        db.add(branch_setting)
        db.flush()
        overridden = get_effective_dispatcher_automation(db, city.id, branch.id)
        assert overridden["enabled"] is True
        assert overridden["shadow_mode"] is False
        assert overridden["scope"] == "branch"
        assert overridden["inherited"] is False
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()
