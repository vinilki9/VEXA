"""Current VEXA 0.3.45 Android map and driver-home source contracts."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
A = ROOT / "android"
D = A / "driver/app/src/main/java/ru/vexa/driver"
C = A / "client/app/src/main/java/ru/vexa/client"
S = A / "shared/vexa-map-offline/src/main/java/ru/vexa/offline"


def test_fixed_home_and_five_tabs():
    src = (D / "MainActivity.kt").read_text()
    for label in ('"Смена", "Заказы", "Навигатор", "Деньги", "Профиль"'):
        assert label in src
    assert "DriverShiftScreen(" in src
    assert "if (mainTab == 2)" in src
    assert "DriverHomeMapCard(" in src
    assert src.index("if (currentOffer != null && online) {") < src.index("DriverHomeMapCard(")
    assert "DriverFinancePanel(" in src
    badge = (D / "DriverDashboardWidgets.kt").read_text()
    assert "MaterialTheme.colorScheme.tertiary" in badge
    assert "MaterialTheme.colorScheme.secondary" in badge


def test_map_theme_and_import():
    rules = (S / "OfflineMapRules.kt").read_text()
    for name in ("central", "northwestern", "southern", "north-caucasus",
                 "volga", "ural", "siberian", "far-eastern"):
        assert f'"{name}" to' in rules
    screen = (S / "OfflineMapsScreen.kt").read_text()
    assert 'var importRegionId by remember { mutableStateOf("central") }' in screen
    assert 'importRegionId = "central"' in screen
    assert "filePicker.launch(" in screen
    assert "ActivityResultContracts.OpenDocument()" in screen
    assert "OfflineMapMode.selectRegion(context, region)" in screen
    assert "навигационного индекса VEXA v1" in screen
    assert "не учитывают повороты и пробки" in screen
    assert "class OfflineNavigation(context: Context)" in (S / "OfflineNavigation.kt").read_text()


def test_preview_release_guard_and_network_guards():
    for app in ("client", "driver"):
        gradle = (A / app / "app/build.gradle.kts").read_text()
        assert 'buildConfigField("boolean", "VEXA_PREVIEW", "false")' in gradle
        assert 'manifestPlaceholders["vexaCleartext"] = "false"' in gradle
        assert "vexaReleaseApiBaseUrl" in gradle and "vexaReleaseMapBaseUrl" in gradle
    client_api = (C / "ApiClient.kt").read_text()
    driver_api = (D / "DriverApiClient.kt").read_text()
    assert "BuildConfig.DEBUG && BuildConfig.VEXA_PREVIEW" in driver_api
    assert "Тестовый режим: запросы водителя отключены" in driver_api
    assert '.header("Authorization", "Bearer $token")' in client_api
