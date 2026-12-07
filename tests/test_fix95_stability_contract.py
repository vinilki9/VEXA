"""Source contracts only; runtime concurrency and Android integration require devices."""
from pathlib import Path
import yaml
ROOT = Path(__file__).resolve().parents[1]
D = ROOT/'android/driver/app/src/main/java/ru/vexa/driver'
C = ROOT/'android/client/app/src/main/java/ru/vexa/client'

def test_offer_poll_is_scoped_to_session_and_generation():
    api = (D/'DriverApiClient.kt').read_text()
    assert 'stamp.epoch == offerEpoch && stamp.token == accessToken' in api
    assert 'authTokenOverride = stamp.token' in api
    assert 'offerEpoch++' in api
    assert 'if (isOfferPollCurrent(stamp)) cachedOrderOffersError = e' in api
    assert api.index('check(isOfferPollCurrent(stamp))', api.index('val result = JSONObject(response)', api.index('internal fun refreshOrderOffers'))) < api.index('cachedOrderOffers = JSONObject(result.toString())')
    service = (D/'DriverLocationService.kt').read_text()
    assert 'DriverApiClient.refreshOrderOffers(stamp)' in service
    assert 'DriverApiClient.isOfferPollCurrent(stamp)' in service
    alerts = (D/'DriverOfferAlerts.kt').read_text()
    assert 'if (!isRunning() || !DriverApiClient.isOfferPollCurrent(stamp))' in alerts
    assert 'seen.mark(id, deadline, now)' in alerts

def test_history_checks_session_on_success_and_error():
    history = (C/'VexaTripHistoryDialog.kt').read_text()
    assert history.count('requestToken != ApiClient.getAccessToken()') == 2

def test_network_route_validation():
    for file in (C/'VexaRouting.kt', D/'DriverMap.kt'):
        assert 'require(lat in -90.0..90.0 && lon in -180.0..180.0)' in file.read_text()
    assert 'meters.isFinite() && seconds.isFinite()' in (C/'VexaRouting.kt').read_text()

def test_duty_guard_before_server_call():
    main = (D/'MainActivity.kt').read_text().split('fun changeOnlineStatus(', 1)[1].split('fun refreshOrders(',1)[0]
    assert main.index('DriverDutyRules.canStartBreak(') < main.index('DriverApiClient.setOnline(value)')

def test_ci_never_deploys_from_push():
    # BaseLoader keeps YAML 1.1 'on' as a string.
    deploy = yaml.load((ROOT/'.github/workflows/deploy.yml').read_text(), Loader=yaml.BaseLoader)
    validate = yaml.load((ROOT/'.github/workflows/validate.yml').read_text(), Loader=yaml.BaseLoader)
    assert set(deploy['on']) == {'workflow_dispatch'}
    assert deploy['jobs']['check-build-deploy']['if'] == "github.ref == 'refs/heads/main'"
    assert 'push' in validate['on'] and 'pull_request' in validate['on']
    assert validate['jobs']['android']['strategy']['matrix']['app'] == ['client','driver']
    assert 'VPS_SSH_KEY' not in (ROOT/'.github/workflows/validate.yml').read_text()
