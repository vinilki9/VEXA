"""Actual JWT and HTTP contract tests for the pinned Backend dependencies."""
import pytest
pytest.importorskip('jose')
pytest.importorskip('passlib')
from datetime import timedelta
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import Session
from jose import jwt
from app import organization_models, models
from app.database import Base, get_db
from app.security import create_passenger_access_token, create_driver_access_token, decode_session_token
from app.config import settings
from app.session_api import router
from app.driver_api import DriverLocationRequest
from app.access_sessions import utcnow
from pydantic import ValidationError

@pytest.fixture
def fixture():
    engine=create_engine('sqlite://', connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        a,b=models.User(username='local-a'),models.User(username='local-b')
        db.add_all([a,b]);db.flush()
        db.add_all([models.PassengerProfile(user_id=a.id),models.PassengerProfile(user_id=b.id)]);db.commit()
        a_id,b_id=a.id,b.id
        first=create_passenger_access_token(a_id,db)
        second=create_passenger_access_token(a_id,db)
        foreign=create_passenger_access_token(b_id,db)
    def dep():
        with Session(engine) as db: yield db
    app=FastAPI();app.include_router(router);app.dependency_overrides[get_db]=dep
    with TestClient(app) as client: yield client,first,second,foreign,a_id,engine
    engine.dispose()

def h(token): return {'Authorization':'Bearer '+token}

def test_http_logout_and_foreign_session(fixture):
    c,a,b,foreign,_,_=fixture
    other=c.get('/api/v1/auth/sessions',headers=h(foreign)).json()['sessions'][0]['id']
    response=c.get('/api/v1/auth/sessions',headers=h(a));assert response.status_code==200
    assert len(response.json()['sessions'])==2
    assert response.headers['Cache-Control']=='private, no-store'
    assert c.delete('/api/v1/auth/sessions/'+other,headers=h(a)).status_code==404
    assert c.post('/api/v1/auth/sessions/logout',headers=h(a)).status_code==200
    assert c.get('/api/v1/auth/sessions',headers=h(a)).status_code==401
    assert c.get('/api/v1/auth/sessions',headers=h(b)).status_code==200
    assert c.post('/api/v1/auth/sessions/revoke-all',headers=h(b)).status_code==200
    assert c.get('/api/v1/auth/sessions',headers=h(b)).status_code==401
    assert c.get('/api/v1/auth/sessions',headers=h(foreign)).status_code==200

def test_legacy_and_wrong_audience_denied(fixture):
    c,a,_,_,uid,_=fixture
    legacy=jwt.encode({'sub':str(uid),'token_type':'passenger','exp':utcnow()+timedelta(minutes=5)},settings.secret_key,algorithm='HS256')
    assert c.get('/api/v1/auth/sessions',headers=h(legacy)).status_code==401
    claims=jwt.get_unverified_claims(a);claims['aud']='wrong'
    wrong=jwt.encode(claims,settings.secret_key,algorithm='HS256')
    assert c.get('/api/v1/auth/sessions',headers=h(wrong)).status_code==401

@pytest.mark.parametrize('bad',[float('nan'),float('inf'),float('-inf')])
def test_nonfinite_accuracy(bad):
    with pytest.raises(ValidationError): DriverLocationRequest(latitude=55,longitude=37,accuracy_meters=bad)
