"""Local security tests: isolated databases only; no real users or providers."""
from datetime import timedelta
from uuid import uuid4
import pytest
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session
from alembic.migration import MigrationContext
from alembic.operations import Operations
from importlib import import_module
from app import models, organization_models
from app.database import Base
from app.access_sessions import (AccessSession, new_session, session_valid, active_sessions,
                                 revoke_sessions, prune_expired_sessions, utcnow)
from app.login_guard import LoginGuard

@pytest.fixture
def db_pair():
    engine = create_engine('sqlite://')
    @event.listens_for(engine, 'connect')
    def fk(connection, _):
        connection.execute('PRAGMA foreign_keys=ON')
    Base.metadata.create_all(engine)
    with Session(engine, autoflush=False) as db:
        a, b = models.User(username='local-a'), models.User(username='local-b')
        db.add_all([a,b]); db.commit()
        yield db, a.id, b.id
    engine.dispose()

def make(db, user, role='driver'):
    row = new_session(db, user, role, utcnow()+timedelta(minutes=20))
    sid = row.id; db.commit(); return sid

def test_session_bound_to_identity_and_role(db_pair):
    db,a,b = db_pair; sid=make(db,a)
    assert session_valid(db,sid,a,'driver')
    assert not session_valid(db,sid,b,'driver')
    assert not session_valid(db,sid,a,'passenger')
    assert not session_valid(db,uuid4(),a,'driver')

def test_logout_only_current_session(db_pair):
    db,a,b = db_pair; first=make(db,a); second=make(db,a)
    assert revoke_sessions(db,a,'driver',first)==1; db.commit()
    assert not session_valid(db,first,a,'driver')
    assert session_valid(db,second,a,'driver')
    assert revoke_sessions(db,a,'driver',first)==0

def test_revoke_cannot_target_another_user_or_role(db_pair):
    db,a,b = db_pair; foreign=make(db,b); admin=make(db,a,'platform_admin')
    assert revoke_sessions(db,a,'driver',foreign)==0
    assert revoke_sessions(db,a,'driver',admin)==0
    assert session_valid(db,foreign,b,'driver')
    assert session_valid(db,admin,a,'platform_admin')

def test_list_and_revoke_all_role_scoped(db_pair):
    db,a,b = db_pair; first=make(db,a); second=make(db,a); foreign=make(db,b); other=make(db,a,'passenger')
    assert {s.id for s in active_sessions(db,a,'driver')}=={first,second}
    assert revoke_sessions(db,a,'driver')==2; db.commit()
    assert not active_sessions(db,a,'driver')
    assert session_valid(db,other,a,'passenger') and session_valid(db,foreign,b,'driver')

def test_revocation_visible_from_another_transaction(db_pair):
    db,a,_=db_pair; sid=make(db,a)
    with Session(db.get_bind()) as second:
        assert session_valid(second,sid,a,'driver'); second.commit()
        revoke_sessions(db,a,'driver',sid); db.commit()
        assert not session_valid(second,sid,a,'driver')

def test_expired_session_denied_and_pruned(db_pair):
    db,a,_=db_pair; active=make(db,a); sid=uuid4(); now=utcnow()
    db.add(AccessSession(id=sid,user_id=a,role='driver',created_at=now-timedelta(days=40),expires_at=now-timedelta(days=39)))
    db.commit()
    assert not session_valid(db,sid,a,'driver')
    assert prune_expired_sessions(db,now-timedelta(days=30))==1; db.commit()
    assert db.get(AccessSession,sid) is None and session_valid(db,active,a,'driver')
    with pytest.raises(ValueError): prune_expired_sessions(db,now+timedelta(days=1))

def test_unknown_role_rejected(db_pair):
    db,a,_=db_pair
    with pytest.raises(ValueError): new_session(db,a,'root',utcnow()+timedelta(minutes=1))

def test_login_guard_bounded_and_recovers():
    now=[0.0]; guard=LoginGuard(account_limit=2,total_limit=4,window=60,clock=lambda:now[0])
    assert guard.allow('driver',' A '); assert guard.allow('driver','a')
    assert not guard.allow('driver','A')
    assert guard.allow('driver','b'); assert guard.allow('dispatcher','a')
    assert not guard.allow('driver','c'); assert len(guard.accounts)==3
    now[0]=60; assert guard.allow('driver','a'); assert len(guard.accounts)==1

def test_migration_creates_and_removes_only_session_table():
    engine=create_engine('sqlite://')
    migration=import_module('migrations.versions.0033_access_sessions')
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE users (id CHAR(32) PRIMARY KEY)')
        ctx=MigrationContext.configure(conn)
        with Operations.context(ctx):
            migration.upgrade()
            assert 'access_sessions' in inspect(conn).get_table_names()
            assert 'ix_access_sessions_owner' in {x['name'] for x in inspect(conn).get_indexes('access_sessions')}
            migration.downgrade()
            assert inspect(conn).get_table_names()==['users']
    engine.dispose()
