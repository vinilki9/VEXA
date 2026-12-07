"""Source-level integration checks. Android runtime / gestures require device tests."""
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / 'android/client/app/src/main/java/ru/vexa/client'

def source(name):
    return (CLIENT / name).read_text(encoding='utf-8')

def test_magnifier_selects_pickup_without_search_field():
    view = source('VexaMapView.kt')
    assert 'Icons.Default.Search' in view and 'onChoosePickupAtGps()' in view
    assert 'OutlinedTextField(value = query' not in view and 'Адрес или место' not in view
    assert 'gpsPickupPending = true' in view and 'localFix?.takeIf(::usablePassengerLocation)' in view
    assert 'onSelectSearch(item,false' in view and 'onSelectSearch(item,true' in view

def test_pickup_symbol_no_popup():
    view = source('VexaMapView.kt')
    assert 'pickupMarkerIcon' not in view and 'Место подачи' not in view
    assert 'updateClientPickupPin94(it, context, pickup.takeUnless { choosingPickup })' in view
    pin = source('PassengerPickupPin94.kt')
    assert 'iconAnchor("bottom")' in pin
    assert 'MarkerOptions' not in pin and 'infoWindow' not in pin
    for color in ('#12CFC4', '#E7A93B', '#FFFFFF', '#1B2A2F'):
        assert color in pin
    assert 'point.longitude).put(point.latitude)' in pin

def test_pedestrian_asset_is_transparent_and_used():
    view = source('VexaMapView.kt')
    assert 'R.drawable.vexa_pedestrian94' in view and 'R.drawable.vexa_pickup_waving' not in view
    assert '32 * density' in view and '44 * density' in view
    data = (ROOT / 'android/client/app/src/main/res/drawable-nodpi/vexa_pedestrian94.png').read_bytes()
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    assert struct.unpack('>II', data[16:24]) == (144,198)
    assert data[25] == 6  # RGBA

def test_compass_hidden_in_other_windows_without_destroying_map():
    main = source('MainActivity.kt')
    assert 'settingsOpen = settingsOpen' in main
    assert 'controlsVisible = !settingsOpen && !historyOpen && !routeEditorOpen' in main
    assert '!showPassengerAuthDialog && !paymentMenu && !optionsMenu' in main
    view = source('VexaMapView.kt')
    assert 'controlsVisible && compassVisible && mapWindowFocused && !choosingPickup' in view
    assert 'ready.uiSettings.isCompassEnabled = false' in view
    assert 'AndroidView(factory = { view }' in view

def test_draft_button_has_no_location_start():
    main = source('MainActivity.kt')
    assert 'PassengerLocationShareButton94(enabled = false, sharing = false, onClick = {})' in main
    assert 'Доступно после назначения водителя' in main
    button = source('PassengerLocationShareButton94.kt')
    assert 'Показать водителю где Я' in button
    assert 'Не показывать местоположение' in button

def test_verified_order_gate_and_reassignment_consent():
    status = source('PassengerOrderStatusPanel.kt')
    assert 'status in setOf("assigned", "arrived", "in_progress")' in status
    assert 'canShareLocation && !connectionError && !authenticationError && !unavailable && !loading' in status
    assert 'consent != null && consent == latestShareTarget.value' in status
    assert 'pendingShareConsent = consent' in status
    assert 'enabled = locationSharingEnabled || canStartSharing' in status
    assert 'PassengerLocationSharingService.start(context, consent.first, consent.second)' in status
    assert 'PassengerLocationSharingService.stop(context)' in status

def test_route_and_order_controls_remain_connected():
    main = source('MainActivity.kt')
    assert 'route = routeLine' in main
    assert 'PassengerRouteMemory.saveTrip' in main
    assert 'onTerminal = { orderTerminal = true; forgetActiveRoute() }' in main
    assert 'onUnavailable = { orderTerminal = true; forgetActiveRoute() }' in main
    assert 'PassengerDriverCard(' in source('PassengerOrderStatusPanel.kt')
