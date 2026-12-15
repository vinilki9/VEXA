#!/usr/bin/env bash
# Isolated disposable PostgreSQL; never touches production containers or volumes.
set -Eeuo pipefail
umask 077
cd "$(dirname "$0")/.."
ROOT=$PWD
command -v docker >/dev/null
# Explicit local Linux context; no inherited Docker/Compose/provider environment.
D=(env -i PATH="$PATH" HOME="$HOME" docker --context default)
[[ $("${D[@]}" context inspect default --format '{{.Endpoints.docker.Host}}') == unix:///var/run/docker.sock ]] || { echo 'Local Linux Docker socket required' >&2; exit 1; }
"${D[@]}" compose version >/dev/null
scratch=$(mktemp -d)
project="vexa-check-$(date +%s)-$$"
secret=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
api_secret=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
cat > "$scratch/env" <<EOF
POSTGRES_DB=vexa_check
POSTGRES_USER=vexa_check
POSTGRES_PASSWORD=$secret
DATABASE_URL=postgresql+psycopg://vexa_check:$secret@db:5432/vexa_check
SECRET_KEY=$api_secret
VEXA_DOMAIN=example.invalid
VEXA_IMAGE_TAG=$project
OSRM_BASE_URL=
VEXA_MAP_OSRM_URL=
VEXA_MAP_SERVE_OFFLINE_PACKS=0
ROUTING_PROVIDER=osrm
WALLET_COMMISSION_PERCENT=10
EOF
C=("${D[@]}" compose -p "$project" --env-file "$scratch/env" -f "$ROOT/infrastructure/compose.production.yml")
cleanup(){ "${C[@]}" down -v --remove-orphans >&2 || true; rm -rf "$scratch"; }
# Validate resolved project before allowing creation OR cleanup of resources.
if ! "${C[@]}" config --format json | python3 "$ROOT/tools/acceptance_guard157.py" "$project" "$ROOT"; then
  rm -rf "$scratch"
  exit 1
fi
trap cleanup EXIT
"${C[@]}" config --quiet
"${C[@]}" build api dispatcher platform_admin vexa_map
# Tests use in-memory SQLite only, independent of the Compose PostgreSQL service.
"${C[@]}" run --rm --no-deps -e ENVIRONMENT=development -e DATABASE_URL=sqlite:// -e WALLET_PROVIDER=mock -v "$ROOT/backend/tests:/app/tests:ro" api python -m unittest discover -s tests -p 'test_*fix10[345]*.py' -v
"${C[@]}" run --rm --no-deps -e ENVIRONMENT=development -e DATABASE_URL=sqlite:// -e WALLET_PROVIDER=mock -v "$ROOT/backend/tests:/app/tests:ro" api python -m unittest discover -s tests -p 'test_tariff_permissions_fix114.py' -v
"${C[@]}" up -d --wait --wait-timeout 180 db redis
"${C[@]}" run --rm --no-deps migrate
"${C[@]}" run --rm --no-deps migrate
"${C[@]}" up -d --no-deps --wait --wait-timeout 240 api vexa_map
"${C[@]}" up -d --no-deps --wait --wait-timeout 240 dispatcher platform_admin dispatch_worker
"${C[@]}" exec -T api python -c 'import json,urllib.request; d=json.load(urllib.request.urlopen("http://127.0.0.1:8000/health")); assert d["database"]=="connected"'
# New API must reject anonymous access. WebSocket accepts first-frame authentication only.
"${C[@]}" exec -T api python - <<'PYTEST'
import asyncio, httpx, websockets
from uuid import uuid4
base='http://127.0.0.1:8000'
for method,path in [('GET','/api/v1/live/driver'),('GET','/api/v1/live/passenger/orders/'+str(uuid4())),('GET','/api/v1/driver-applications/me'),('GET','/api/v1/platform-admin/driver-applications'),('GET','/api/v1/platform-admin/vehicle-catalog?city_id='+str(uuid4()))]:
    assert httpx.request(method,base+path,timeout=5).status_code==401, path
async def check():
    async with websockets.connect('ws://127.0.0.1:8000/api/v1/live/ws/driver',open_timeout=5,close_timeout=3) as ws:
        await ws.send('{"token":"invalid"}')
        try:
            await asyncio.wait_for(ws.recv(),5)
        except websockets.exceptions.ConnectionClosed as exc:
            assert exc.code==1008, exc.code
        else:
            raise AssertionError('Anonymous websocket received data')
asyncio.run(check())
PYTEST
for svc in dispatcher platform_admin; do
  "${C[@]}" exec -T "$svc" sh -ec 'wget -qO /tmp/index http://127.0.0.1/; grep -q "\.js" /tmp/index; ls /usr/share/nginx/html/assets/*.js >/dev/null'
done
"${C[@]}" exec -T db sh -ec 'psql -v ON_ERROR_STOP=1 -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT version_num FROM alembic_version"' | grep -Fx '0037_tariff_permissions'
# Real JWT authentication and read-only inventory via both nginx proxies.
"${C[@]}" exec -T -e VEXA_ACCEPTANCE157=1 api python - < "$ROOT/tools/acceptance_http157.py"
# Validate the actual gateway config without starting gateway or publishing host ports.
"${C[@]}" run --rm --no-deps gateway caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
# This explicitly disposable database is the only one used for concurrent tests.
"${C[@]}" run --rm --no-deps -e ENVIRONMENT=development -e WALLET_PROVIDER=mock -e VEXA_DISPOSABLE_PG_TEST=1 -v "$ROOT/backend/tests:/app/tests:ro" api python -m unittest discover -s tests -p test_wallet_postgres_fix104.py -v
# Stop the background matcher so that only the two explicit test contenders see the fixture.
"${C[@]}" stop dispatch_worker
"${C[@]}" run --rm --no-deps -e ENVIRONMENT=development -e WALLET_PROVIDER=mock -e VEXA_DISPOSABLE_PG_TEST=1 -v "$ROOT/backend/tests:/app/tests:ro" api python -m unittest discover -s tests -p test_dispatch_postgres_fix110.py -v
"${C[@]}" run --rm --no-deps -e ENVIRONMENT=development -e WALLET_PROVIDER=mock api python -m app.wallet_reconcile
echo 'PASS: OWN API anonymous guards, migrations, API, worker, web builds, concurrent wallet tests and internal reconciliation. Public TLS and real accounts still need testing.' 
