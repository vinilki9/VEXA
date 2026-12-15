#!/usr/bin/env python3
"""Verify VEXA production configuration WITHOUT printing secrets.

This is a static gate, NOT a substitute for Docker Compose, migration and end-to-end tests.
"""
from __future__ import annotations

import argparse
import ipaddress
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
PRODUCTION_FILES = (
    'infrastructure/compose.production.yml',
    'infrastructure/Caddyfile.production',
    'dispatcher/nginx-dispatcher.conf',
    'platform-admin/nginx-platform-admin.conf',
    'backend/alembic.ini',
    'backend/app/wallet_service.py',
    'backend/migrations/versions/0030_wallet_reserve_safety.py',
    'backend/tests/test_wallet_fix103.py',
    'backend/tests/test_wallet_migration_fix103.py',
    'backend/app/wallet_reconcile.py',
    'backend/tests/test_wallet_postgres_fix104.py',
    'README_FIX104_WALLET_RU.md',
    'README_FIX105_PAYMENTS_RU.md',
    'backend/app/mock_payment_provider.py',
    'backend/app/mock_payment_workflow.py',
    'backend/tests/test_mock_payment_fix105.py',
    'backend/app/own_live_api.py',
    'backend/app/own_api_service.py',
    'backend/app/driver_application_api.py',
    'backend/app/driver_application_service.py',
    'backend/migrations/versions/0030_wallet_reserve.py',
    'backend/migrations/versions/0031_driver_join.py',
    'backend/migrations/versions/0032_merge_wallet_own_api.py',
    'backend/migrations/versions/0033_access_sessions.py',
    'backend/migrations/versions/0034_dispatch_invariants.py',
    'backend/migrations/versions/0035_vehicle_catalog.py',
    'backend/migrations/versions/0036_vehicle_catalog_region.py',
    'backend/migrations/versions/0037_tariff_permissions.py',
    'backend/app/tariff_permissions.py',
    'platform-admin/src/Permissions.tsx',
    'backend/app/vehicle_catalog.py',
    'backend/app/vehicle_catalog_api.py',
    'backend/app/vehicle_catalog.json',
    'backend/app/vehicle_catalog_russia.json',
    'backend/app/vehicle_reference.py',
    'backend/tests/test_dispatch_fix110.py',
    'backend/tests/test_dispatch_postgres_fix110.py',
    'backend/app/access_sessions.py',
    'backend/app/session_api.py',
    'backend/app/login_guard.py',
    'backend/tests/test_security_fix109.py',
    'backend/tests/test_security_http_fix109.py',
    'backend/tests/test_own_api_fix104.py',
    'VEXA_MAP/server/vexa_map_server.py',
)


def parse_env(raw: str) -> dict[str, str]:
    """Parse basic KEY=VALUE lines (not a shell interpreter)."""
    values: dict[str, str] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('export '):
            line = line[7:].strip()
        if '=' not in line:
            continue
        key, value = line.split('=', 1)
        key, value = key.strip(), value.strip()
        if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key):
            if value[:1] == value[-1:] and value.startswith(('"', "'")):
                value = value[1:-1]
            values[key] = value
    return values


def inspect_sources(root: Path) -> list[str]:
    errors = []
    for relative in PRODUCTION_FILES:
        if not (root / relative).is_file():
            errors.append(f'Отсутствует файл: {relative}')
    compose = root / 'infrastructure/compose.production.yml'
    if compose.is_file():
        content = compose.read_text(encoding='utf-8')
        # The public gate must be the only service exposing host ports.
        try:
            import yaml
        except ImportError:
            errors.append('Не установлен PyYAML для проверки портов (python -m pip install PyYAML)')
        else:
            document = yaml.safe_load(content)
            services = document.get('services', {})
            if not isinstance(services, dict):
                errors.append('В production Compose отсутствуют services')
            else:
                for name, item in services.items():
                    if name != 'gateway' and item.get('ports'):
                        errors.append(f'В production запрещена публикация порта у {name}')
                for name in ('api', 'migrate', 'dispatch_worker'):
                    env = services.get(name, {}).get('environment', {})
                    if not isinstance(env, dict) or env.get('SMS_AUTH_ENABLED') != 'false':
                        errors.append(f'Production: {name} должен использовать SMS_AUTH_ENABLED=false')
                    if not isinstance(env, dict) or env.get('WALLET_PROVIDER') != 'disabled':
                        errors.append(f'Production: {name} должен использовать WALLET_PROVIDER=disabled')
                if not services.get('migrate'):
                    errors.append('Нет миграций Alembic перед запуском API')
                if not services.get('gateway', {}).get('ports'):
                    errors.append('Публичный HTTPS gateway не объявлен')
    return errors


def inspect_env(values: dict[str, str]) -> list[str]:
    errors: list[str] = []
    if values.get('ENVIRONMENT') != 'production':
        errors.append('ENVIRONMENT must be production')
    domain = values.get('VEXA_DOMAIN', '').strip()
    try:
        parsed_ip = ipaddress.ip_address(domain)
    except ValueError:
        parsed_ip = None
    is_public_ip = parsed_ip is not None and parsed_ip.version == 4 and parsed_ip.is_global
    valid_dns = parsed_ip is None and bool(re.fullmatch(r'(?=.{4,253}$)(?!-)[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+', domain)) and not re.fullmatch(r'[0-9.]+', domain) and not domain.endswith(('.example.com', '.invalid'))
    if not (is_public_ip or valid_dns):
        errors.append('VEXA_DOMAIN: укажите публичный IPv4 или действительное DNS-имя')
    if (not is_public_ip or values.get('VEXA_TLS_EMAIL')) and (not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', values.get('VEXA_TLS_EMAIL', '')) or 'example.' in values.get('VEXA_TLS_EMAIL', '')):
        errors.append('VEXA_TLS_EMAIL: укажите настоящий email для TLS')

    password = values.get('POSTGRES_PASSWORD', '')
    if len(password) < 24 or not re.fullmatch(r'[A-Za-z0-9_-]+', password) or 'REPLACE' in password:
        errors.append('POSTGRES_PASSWORD: нужен уникальный URL-safe пароль минимум из 24 символов')
    secret = values.get('SECRET_KEY', '')
    if len(secret) < 32 or any(t in secret for t in ('CHANGE_ME', 'REPLACE', 'example')):
        errors.append('SECRET_KEY: нужен другой случайный секрет минимум из 32 символов')
    if secret and password and secret == password:
        errors.append('SECRET_KEY должен отличаться от POSTGRES_PASSWORD')

    url = values.get('DATABASE_URL', '')
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != 'postgresql+psycopg' or parsed.hostname != 'db' or
            parsed.port != 5432 or parsed.username != values.get('POSTGRES_USER') or
            parsed.password != password or parsed.path != '/' + values.get('POSTGRES_DB', '')):
            errors.append('DATABASE_URL: настройки должны точно соответствовать DB и паролю')
    except (ValueError, AttributeError):
        errors.append('DATABASE_URL: неверный URL подключения к PostgreSQL')

    if values.get('SMS_AUTH_ENABLED', 'false').lower() not in {'false', '0'}:
        errors.append('SMS_AUTH_ENABLED must be false until final integration')
    if values.get('WALLET_PROVIDER', 'disabled') != 'disabled':
        errors.append('Production requires WALLET_PROVIDER=disabled')
    try:
        if not 0 <= int(values.get('WALLET_COMMISSION_PERCENT', '10')) <= 100:
            raise ValueError
    except ValueError:
        errors.append('WALLET_COMMISSION_PERCENT: целое число от 0 до 100')

    if values.get('ROUTING_PROVIDER', 'osrm') == 'osrm':
        r = values.get('OSRM_BASE_URL', '')
        m = values.get('VEXA_MAP_OSRM_URL', '')
        if bool(r) != bool(m) or (r and (r != m or r != 'http://osrm:5000')):
            errors.append('OSRM_BASE_URL и VEXA_MAP_OSRM_URL должны совпадать (http://osrm:5000), либо оба пусты')
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env', type=Path, help='Existing .env.production file (do not commit)')
    parser.add_argument('--source-only', action='store_true', help='Check source files without credentials')
    args = parser.parse_args(argv)
    errors = inspect_sources(ROOT)
    if not args.source_only:
        if args.env is None or not args.env.is_file():
            errors.append('Нужен существующий приватный файл --env .env.production')
        else:
            errors.extend(inspect_env(parse_env(args.env.read_text(encoding='utf-8'))))
    if errors:
        print('VEXA release preflight: FAILED')
        for error in errors:
            print(' -', error)
        return 1
    print('VEXA release preflight: static checks passed (not proof of working deployment)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
