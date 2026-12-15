"""Fail closed before starting the disposable Compose acceptance project.
Reads resolved Compose JSON from stdin. Never prints environment values.
"""
import json
import re
import sys
from pathlib import Path

SERVICES = {'db', 'redis', 'migrate', 'api', 'vexa_map', 'osrm', 'dispatch_worker', 'dispatcher', 'platform_admin', 'gateway'}
VOLUMES = {'vexa_pgdata', 'vexa_redisdata', 'vexa_caddy_data', 'vexa_caddy_config'}


def require(condition, label):
    if not condition:
        raise ValueError(label)


def verify(config, project, root):
    root = Path(root).resolve()
    require(re.fullmatch(r'vexa-check-[0-9]+-[0-9]+', project) is not None, 'invalid disposable project name')
    require(config.get('name') == project, 'Compose project mismatch')
    services = config['services']
    # Compose may omit the inactive routing profile from resolved output.
    require(set(services) in (SERVICES, SERVICES - {'osrm'}), 'unexpected service inventory')
    volumes = config.get('volumes', {})
    require(set(volumes) == VOLUMES, 'unexpected volume inventory')
    for key, value in volumes.items():
        require(value.get('name') == f'{project}_{key}' and not value.get('external') and not value.get('driver_opts'), 'non-disposable volume')
    networks = config.get('networks', {})
    require(set(networks) == {'private'}, 'unexpected network inventory')
    require(networks['private'].get('name') == f'{project}_private' and not networks['private'].get('external') and networks['private'].get('driver') == 'bridge', 'non-disposable network')
    bindings = {('vexa_map','/data'):root/'VEXA_MAP/data', ('osrm','/data'):root/'VEXA_MAP/data/osrm', ('gateway','/etc/caddy/Caddyfile'):root/'infrastructure/Caddyfile.production'}
    named = {('db','/var/lib/postgresql/data'):'vexa_pgdata', ('redis','/data'):'vexa_redisdata', ('gateway','/data'):'vexa_caddy_data', ('gateway','/config'):'vexa_caddy_config'}
    for name, service in services.items():
        require(not service.get('container_name') and not service.get('privileged') and not service.get('network_mode'), 'unsafe service isolation')
        require(not service.get('devices') and not service.get('cap_add'), 'unexpected device or capability')
        require(not any(service.get(k) for k in ('env_file','secrets','configs','volumes_from','pid','ipc')), 'unexpected resource attachment')
        require(set(service.get('networks', {})) == {'private'}, 'unexpected service network')
        if name != 'gateway':
            require(not service.get('ports'), 'unexpected host port')
        # Only the read-only map sources (and unused gateway config) may be bind-mounted.
        for mount in service.get('volumes', []):
            kind, target = mount.get('type'), mount.get('target')
            if kind == 'bind':
                require((name, target) in bindings and Path(mount.get('source','')).resolve() == bindings[name,target].resolve() and mount.get('read_only') is True, 'unexpected bind mount')
            else:
                require(kind == 'volume' and named.get((name,target)) == mount.get('source') and mount.get('source') in VOLUMES, 'unexpected volume mount')
    db = services['db']['environment']
    require(db.get('POSTGRES_DB') == db.get('POSTGRES_USER') == 'vexa_check', 'database is not disposable')
    pw = db.get('POSTGRES_PASSWORD','')
    require(isinstance(pw,str) and re.fullmatch(r'[0-9a-f]{64}',pw) is not None, 'invalid disposable database password')
    url = f'postgresql+psycopg://vexa_check:{pw}@db:5432/vexa_check'
    for name in ('api','migrate','dispatch_worker'):
        env = services[name]['environment']
        require(env.get('DATABASE_URL') == url, 'unexpected database URL')
        key = env.get('SECRET_KEY','')
        require(isinstance(key,str) and re.fullmatch(r'[0-9a-f]{64}',key) is not None and key != pw, 'invalid disposable API secret')
        require(env.get('ENVIRONMENT') == 'production' and env.get('SMS_AUTH_ENABLED') == 'false' and env.get('WALLET_PROVIDER') == 'disabled', 'real integration or wrong mode')
        require(env.get('PUBLIC_API_BASE_URL') == 'https://example.invalid' and env.get('OSRM_BASE_URL','') == '' and env.get('ROUTING_PROVIDER') == 'osrm', 'unexpected external routing or host')
        for field in ('SMS_AERO_EMAIL','SMS_AERO_API_KEY','SMSGOLD_USER','SMSGOLD_PASS','SMS_AUTH_CALLBACK_SECRET','YANDEX_API_KEY'):
            require(not env.get(field), 'unexpected provider credentials')
    env = services['vexa_map']['environment']
    require(env.get('VEXA_MAP_OSRM_URL','') == '' and env.get('VEXA_MAP_PUBLIC_BASE') == 'https://example.invalid/maps' and env.get('VEXA_MAP_SERVE_OFFLINE_PACKS') == '0', 'unexpected map provider or download configuration')
    for name, image in [('api','vexa-backend'),('migrate','vexa-backend'),('dispatch_worker','vexa-backend'),('dispatcher','vexa-dispatcher'),('platform_admin','vexa-platform-admin'),('vexa_map','vexa-map')]:
        require(services[name].get('image') == f'{image}:{project}', 'image tag not isolated')


def main():
    try:
        verify(json.load(sys.stdin), sys.argv[1], sys.argv[2])
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        # Do not expose malformed configuration or secret contents.
        print('FIX157: disposable Compose guard rejected configuration', file=sys.stderr)
        return 1
    print('FIX157: disposable Compose configuration passed')
    return 0

if __name__ == '__main__':
    sys.exit(main())
