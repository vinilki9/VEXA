"""HTTP and role checks. JWT-specific case requires actual pinned dependencies."""
import pytest
pytest.importorskip('jose')
pytest.importorskip('passlib')
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app import models, organization_models, platform_admin_auth
from app.database import Base, get_db
from app.organization_access_models import PlatformAdmin
from app.platform_admin_integrations import router
from app.security import _create_token
from app.access_sessions import revoke_sessions

PATH = '/api/v1/platform-admin/integrations'

@pytest.fixture
def env():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        users = [models.User(username=n, is_active=n!='inactive') for n in ('admin','staff','inactive')]
        db.add_all(users); db.flush()
        db.add_all([PlatformAdmin(user_id=users[i].id) for i in (0,2)])
        ids = {u.username:u.id for u in users}; db.commit()
    def dep():
        with Session(engine) as db: yield db
    app=FastAPI(); app.include_router(router); app.dependency_overrides[get_db]=dep
    with TestClient(app) as c: yield c,engine,ids
    engine.dispose()


def headers(token): return {'Authorization': 'Bearer '+token}

@pytest.fixture
def decoded(env,monkeypatch):
    c,engine,ids=env
    # Simulate the output of the existing session decoder only. Actual role,
    # active-user and PlatformAdmin checks still run with SQLite.
    tokens={'admin':(ids['admin'],'platform_admin'), 'staff':(ids['staff'],'platform_admin'),
            'inactive':(ids['inactive'],'platform_admin')}
    for role in ('driver','passenger','dispatcher'):tokens[role]=(ids['admin'],role)
    def decode(credentials,db):
        if credentials is None or credentials.credentials not in tokens:raise HTTPException(401,'Unauthorized')
        return tokens[credentials.credentials]
    monkeypatch.setattr(platform_admin_auth,'_decode_token',decode)
    return c


def test_catalog_http(decoded):
    r=decoded.get(PATH,headers=headers('admin')); assert r.status_code==200
    assert r.headers['Cache-Control']=='private, no-store'
    data=r.json(); assert set(data)=={'schema_version','read_only','items'} and data['read_only'] is True
    assert len(data['items'])==8
    for item in data['items']:
        assert set(item)=={'id','title','preparation','live_status','management_enabled','activation_deferred'}
        assert item['live_status']=='not_verified' and item['management_enabled'] is False
    assert {i['id'] for i in data['items'] if i['activation_deferred']}=={'payments','payouts','sms'}

@pytest.mark.parametrize('token',[None,'unknown','staff','inactive','driver','passenger','dispatcher'])
def test_denied_roles(decoded,token):
    h=headers(token) if token else {'X-Role':'platform_admin'}
    r=decoded.get(PATH,headers=h,params={'role':'platform_admin'}); assert r.status_code==401
    assert 'items' not in r.json()

@pytest.mark.parametrize('method',['POST','PUT','PATCH','DELETE'])
def test_mutations_unavailable(decoded,method):
    assert decoded.request(method,PATH,headers=headers('admin'),json={'enabled':True}).status_code==405
    assert decoded.request(method,PATH+'/sms',headers=headers('admin'),json={'enabled':True}).status_code==404


def test_actual_jwt_and_revocation(env):
    c,engine,ids=env
    with Session(engine) as db:
        token=_create_token(ids['admin'],'platform_admin',db)
        other=_create_token(ids['admin'],'dispatcher',db)
    assert c.get(PATH,headers=headers(token)).status_code==200
    assert c.get(PATH,headers=headers(other)).status_code==401
    assert c.get(PATH,headers=headers(token+'x')).status_code==401
    with Session(engine) as db:
        revoke_sessions(db,ids['admin'],'platform_admin');db.commit()
    assert c.get(PATH,headers=headers(token)).status_code==401
