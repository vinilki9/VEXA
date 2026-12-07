"""Static source contracts; actual keyboard, touch and rendering require Android device tests."""
from pathlib import Path
C = Path(__file__).resolve().parents[1] / 'android/client/app/src/main/java/ru/vexa/client'
def read(name): return (C/name).read_text()
def test_yellow_actions_shared():
    s=read('PassengerYellowAddressButton.kt')
    assert '"Поедем сюда" else "Поедем отсюда"' in s
    assert 'containerColor = Color(0xFFFFCE29)' in s and 'contentColor = Color(0xFF20262C)' in s
    for name in ['MainActivity.kt','VexaMapView.kt']:
        t=read(name)
        assert 'PassengerYellowAddressButton(passengerMapAction98(false)' in t
        assert 'PassengerYellowAddressButton(passengerMapAction98(true)' in t
    assert 'passengerMapAction98(pickingDestination)' in read('VexaMapView.kt')
def test_direct_editor_with_initial_focus():
    s=read('PassengerRouteEditor.kt')
    assert s.count('OutlinedTextField(')==1
    assert 'TextFieldValue(initialName, TextRange(0, initialName.length))' in s
    assert 'focus.requestFocus()' in s and 'keyboard?.show()' in s
    assert 'AddressSearch.search(context, query.trim())' in s
    assert 'if (resultFor == query)' in s and 'coroutineContext.ensureActive()' in s
    assert 'if (target) onApply(pickup, point) else onApply(point, destination)' in s
    assert 'saved.forEach' in s and 'recent.forEach' in s
    assert 'onApply(destination, pickup)' in s
    assert 'onApply' not in s.split('OutlinedTextField(value = input, onValueChange = {',1)[1].split('}, label',1)[0]
def test_no_route_change_on_map_open_or_cancel():
    s=read('MainActivity.kt')
    t=s.split('onMap = { target ->',1)[1].split('onDismiss =',1)[0]
    assert 'applyRoute(' not in t and 'choosingPickup = true' in t
    assert 'onCancelPickup = { choosingPickup = false }' in s
    assert 'onEditPickupAddress = {' in s and 'routeTarget = pickingDestination' in s
    assert 'if (canChoosePickup) applyRoute(from, to)' in s
    assert 'PassengerDraftStore.discard(context)' in s
def test_single_map_confirmation_with_address_entry():
    s=read('VexaMapView.kt')
    assert 'inspected?.takeIf { controlsVisible && !choosingPickup }' in s
    assert 'onConfirmPickup(chosen, if (pickingDestination) null else inspectedEntrance)' in s
    assert 'onConfirmPickup(AddressResult(label, target.latitude, target.longitude), null)' in s
    assert 'onClick = onEditPickupAddress, enabled = canSelectSearch' in s
    assert 'if (isPicking) { inspected = null; inspectedEntrance = null; gpsPickupPending = false }' in s
    assert 'OutlinedTextField(' not in s
