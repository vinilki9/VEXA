from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]
IP = '45.143.139.162'
URL = 'https://' + IP


def test_android_debug_release_endpoints():
    for app in ('client', 'driver'):
        root = ROOT / 'android' / app
        props = (root / 'gradle.properties').read_text()
        gradle = (root / 'app/build.gradle.kts').read_text()

        # Debug defaults are for the Android emulator, not the public VPS.
        assert 'vexaServerHost=10.0.2.2' in props
        assert 'vexaServerScheme=http' in props
        assert 'vexaCityCode=obolensk' in props
        assert 'orElse("10.0.2.2")' in gradle
        assert 'orElse("http")' in gradle

        # Release URLs must be injected explicitly and validated as HTTPS.
        assert 'gradleProperty("vexaReleaseApiBaseUrl")' in gradle
        assert 'gradleProperty("vexaReleaseMapBaseUrl")' in gradle
        assert 'https://configure-vexa-api.invalid' in gradle
        assert 'https://configure-vexa-map.invalid/maps' in gradle
        assert 'apiUrl.startsWith("https://")' in gradle
        assert 'mapUrl.startsWith("https://")' in gradle
        assert 'VEXA_PREVIEW", "false"' in gradle
        assert ':8000' not in gradle and ':8090' not in gradle


def test_production_gateway_and_internal_services():
    compose = yaml.safe_load((ROOT / 'infrastructure/compose.production.yml').read_text())
    services = compose['services']
    assert {k for k, v in services.items() if v.get('ports')} == {'gateway'}
    assert services['migrate']['environment']['ENVIRONMENT'] == 'production'
    assert IP in services['api']['environment']['PUBLIC_API_BASE_URL']
    assert IP in services['vexa_map']['environment']['VEXA_MAP_PUBLIC_BASE']
    caddy = (ROOT / 'infrastructure/Caddyfile.production').read_text()
    for path in ('/api/*', '/maps/*', '/dispatch/*', '/admin/*', '/health'):
        assert path in caddy
    assert 'profile shortlived' in caddy
    assert 'tls internal' not in caddy
    assert 'compose.production.yml' in (ROOT / 'tools/deploy_vps.sh').read_text()
