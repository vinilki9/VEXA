"""Static source contracts for FIX89. These are not a Compose build or UI test."""
from pathlib import Path
import re
ROOT = Path(__file__).resolve().parents[1]
A = ROOT / 'android'
C = A / 'client/app/src/main/java/ru/vexa/client'
D = A / 'driver/app/src/main/java/ru/vexa/driver'
S = A / 'shared/vexa-map-offline/src/main/java/ru/vexa/offline'

def source(path): return path.read_text(encoding='utf-8')

def test_same_generated_color_scheme():
    strip = lambda p: re.sub(r'^package .*$', '', source(p), flags=re.M)
    assert strip(C/'VexaDesign.kt') == strip(D/'VexaDesign.kt')

def test_shared_header_and_tiles_connected():
    for p in (C/'VexaClientSettingsScreen.kt', D/'DriverSettingsScreen.kt'):
        text = source(p)
        for token in ('VexaCompactSettings {', 'VexaSectionHeader(', 'VexaSettingsTile('):
            assert token in text

def test_passenger_navigation_preserves_working_actions():
    text = source(C/'VexaClientSettingsScreen.kt')
    for page in ('Профиль и аккаунт','Оформление','Оплата','Карта и геопозиция','На этом устройстве','О приложении'):
        assert f'if (section == "{page}")' in text
    for token in ('onThemeModeChange(mode)', 'onDefaultPaymentChange(method)', 'onClick = onOpenHistory',
                  'ApiClient.clearAccessToken()', 'PassengerAuthDialog(', 'VexaSavedPlaces.clearCurrentAccount(context)',
                  'PassengerDraftStore.discard(context)', 'Settings.ACTION_APPLICATION_DETAILS_SETTINGS', 'OfflineMapsScreen('):
        assert token in text
    assert 'BackHandler(section.isNotEmpty())' in text
    assert '.statusBarsPadding().navigationBarsPadding()' in text

def test_driver_nested_pages_and_actions_unchanged():
    text=source(D/'DriverSettingsScreen.kt')
    for token in ('DriverRoadHdSettings()', 'DriverSpeedometerSettings()', 'CurrentStreetSettings()',
                  'DriverOrderSoundSettings(value, onValueChange)', 'DriverVoiceSettings()',
                  'DriverProfilePhotoCard(', 'MapVisualSettingsPanel(driver = true)', 'onLogout', 'OfflineMapsScreen('):
        assert token in text

def test_decorative_brand_replaced_and_attribution_kept():
    for root in (C,D):
        for p in root.glob('*.kt'):
            assert not re.search(r'Text\(\s*(?:text\s*=\s*)?"VEXA"',source(p)), p.name
    assert 'VEXA MAP / MapLibre' in source(C/'VexaClientSettingsScreen.kt')
    assert 'VEXA Client · версия' in source(C/'VexaClientSettingsScreen.kt')

def test_shared_icons_for_pages_and_accessibility():
    text=source(S/'VexaSectionUi.kt')
    for title in ('Профиль и аккаунт','Навигация','Звуки','Оформление','Оплата','Карта и геопозиция','Спидометр','Дорожные предупреждения','Редактор дорог','Деньги','Заказы','Смена'):
        assert f'"{title}"' in text
    assert 'contentDescription = null' in text # decorative icon adjacent to visible title
    assert 'contentDescription = contentDescription' in text # back button keeps its label
    assert 'heightIn(min = 58.dp)' in text
    assert 'VexaSectionBadge(' in source(S/'OfflineMapsScreen.kt')
    assert 'VexaSectionBadge(' in source(S/'RoadStyleEditor68.kt')
