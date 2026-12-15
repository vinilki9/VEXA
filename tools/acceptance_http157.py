"""Synthetic authentication and integration inventory through real internal HTTP proxies.
Only invoked inside the disposable PostgreSQL acceptance container.
"""
import json
import os
import secrets
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = build_opener(ProxyHandler({}), NoRedirect())
ADMIN = '/api/v1/platform-admin'
INVENTORY = ADMIN + '/integrations'
SESSIONS = '/api/v1/auth/sessions'
ITEMS = {'map','routing','payments','payouts','sms','push','documents','analytics'}


def request(base, path, *, status=200, token=None, data=None, method='GET'):
    if base not in {'http://127.0.0.1:8000','http://platform_admin','http://dispatcher'}:
        raise ValueError('not an internal acceptance endpoint')
    headers = {'Accept':'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if data is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(data).encode()
    try:
        response = OPENER.open(Request(base+path, data=data, headers=headers, method=method), timeout=10)
    except HTTPError as exc:
        response = exc
    with response:
        assert response.code == status, (path, response.code, status)
        raw = response.read(1024*1024+1)
        assert len(raw) <= 1024*1024
        return json.loads(raw), response.headers


def exercise(username, password, ordinary, ordinary_password, driver_token):
    api, admin, dispatcher = 'http://127.0.0.1:8000', 'http://platform_admin', 'http://dispatcher'
    for base in (api, admin, dispatcher):
        request(base, INVENTORY, status=401)
        request(base, INVENTORY, token='invalid', status=401)
        request(base, INVENTORY, token=driver_token, status=401)
    login = ADMIN + '/auth/login'
    request(admin, login, method='POST', data={'username':username,'password':'wrong-password'}, status=401)
    request(admin, login, method='POST', data={'username':ordinary,'password':ordinary_password}, status=401)
    token = request(admin, login, method='POST', data={'username':username,'password':password})[0]['access_token']
    assert request(admin, ADMIN+'/auth/me', token=token)[0]['username'] == username
    for base in (api, admin, dispatcher):
        report, headers = request(base, INVENTORY, token=token)
        assert headers.get('Cache-Control') == 'private, no-store'
        assert set(report) == {'schema_version','read_only','items'} and report['read_only'] is True
        assert report['schema_version'] == 'vexa.integration-inventory.v1'
        assert len(report['items']) == len(ITEMS) and {i['id'] for i in report['items']} == ITEMS
        for item in report['items']:
            assert set(item) == {'id','title','preparation','live_status','management_enabled','activation_deferred'}
            assert item['management_enabled'] is False and item['live_status'] == 'not_verified'
            if item['id'] in {'payments','payouts','sms'}:
                assert item['activation_deferred'] is True
    request(admin, INVENTORY, token=token, method='POST', data={'enabled':True}, status=405)
    sessions = request(admin, SESSIONS, token=token)[0]['sessions']
    assert len(sessions) == 1 and sessions[0]['current'] is True
    assert request(admin, SESSIONS+'/logout', token=token, method='POST')[0]['success'] is True
    for base in (api, admin, dispatcher):
        request(base, INVENTORY, token=token, status=401)


def main():
    if os.environ.get('VEXA_ACCEPTANCE157') != '1':
        raise SystemExit('Disposable acceptance only')
    from app.main import app  # register model dependencies
    from app.config import settings
    from app.database import engine, SessionLocal
    from app.models import User
    from app.organization_access_models import PlatformAdmin
    from app.security import hash_password, create_driver_access_token
    if not (engine.dialect.name == 'postgresql' and engine.url.host == 'db' and engine.url.database == engine.url.username == 'vexa_check' and settings.environment == 'production' and settings.wallet_provider == 'disabled' and not settings.sms_auth_enabled):
        raise SystemExit('Refusing to use a non-disposable configuration')
    tag = secrets.token_hex(8)
    username, ordinary = 'accept-admin-'+tag, 'accept-other-'+tag
    password, ordinary_password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    with SessionLocal() as db:
        a = User(username=username,password_hash=hash_password(password),is_active=True)
        b = User(username=ordinary,password_hash=hash_password(ordinary_password),is_active=True)
        db.add_all([a,b]); db.flush()
        db.add(PlatformAdmin(user_id=a.id,created_by_user_id=None)); db.commit()
        driver_token = create_driver_access_token(b.id,db)
    exercise(username,password,ordinary,ordinary_password,driver_token)
    print('FIX157: synthetic JWT login, proxy inventory, role denial and logout passed')

if __name__ == '__main__':
    main()
