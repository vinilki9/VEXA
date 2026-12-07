"""Source contracts for the two 0.3.44 builds; not an Android build or device test."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
A = ROOT/'android'
D = A/'driver/app/src/main/java/ru/vexa/driver'
C = A/'client/app/src/main/java/ru/vexa/client'
S = A/'shared/vexa-map-offline/src/main/java/ru/vexa/offline'

def test_fixed_home_and_five_tabs():
    src=(D/'MainActivity.kt').read_text()
    home=src.split('if (mainTab == 2) {',1)[1].split('} else if (mainTab == 0)',1)[0]
    assert '.weight(1f)' in home
    assert 'verticalScroll' not in home and 'LazyColumn' not in home
    assert '"Смена", "Заказы", "Навигатор", "Деньги", "Профиль"' in src
    assert 'NavigationBarItem(' in src and 'DriverFinancePanel(' in src
    badge=(D/'DriverDashboardWidgets.kt').read_text()
    assert 'if (online) MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.secondary' in badge

def test_map_theme_and_import():
    rules=(S/'OfflineMapRules.kt').read_text()
    for name in ('central','severozapad','yug','severokavkaz','volga','ural','siberia','dalnevostok','kaliningrad','krym'):
        assert f'"{name}" to' in rules
    screen=(S/'OfflineMapsScreen.kt').read_text()
    assert 'importRegionId = id' in screen and 'ActivityResultContracts.OpenDocument()' in screen
    assert 'DAY("День"), NIGHT("Ночь"), AUTO("Авто")' in (S/'MapAppearance.kt').read_text()
    assert 'night: Boolean = false' in (S/'OfflineMbtilesServer.kt').read_text()
    for path in (C/'VexaMapView.kt', D/'DriverMap.kt'):
        assert 'night = night' in path.read_text()

def test_preview_release_guard_and_network_guards():
    for app, src in [('client', C), ('driver', D)]:
        gradle=(A/app/'app/build.gradle.kts').read_text()
        assert 'buildConfigField("boolean", "VEXA_PREVIEW", "false")' in gradle
        assert 'val preview = BuildConfig.DEBUG && BuildConfig.VEXA_PREVIEW' in (src/'MainActivity.kt').read_text()
    assert 'if (preview) return' in (D/'MainActivity.kt').read_text()
    assert 'Тестовый режим: запросы водителя отключены' in (D/'DriverApiClient.kt').read_text()
    assert 'request.header("Authorization") != null' in (C/'ApiClient.kt').read_text()
