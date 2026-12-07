"""Source and resource contracts. Device rendering and HTTP runtime require Android tests."""
from pathlib import Path
import xml.etree.ElementTree as ET
C=Path(__file__).resolve().parents[1]/'android/client/app/src/main'
K=C/'java/ru/vexa/client'
def text(n):return (K/n).read_text()
def test_pickup_and_finish_icons():
    s=text('PassengerYellowAddressButton.kt')
    assert 'if (to) R.drawable.vexa_action_finish99 else R.drawable.vexa_action_pickup99' in s
    assert 'painterResource' in s and 'TextAlign.Center' in s
    ns='{http://schemas.android.com/apk/res/android}'
    for name in ['pickup','finish']:
        v=ET.parse(C/f'res/drawable/vexa_action_{name}99.xml').getroot()
        assert v.tag=='vector' and v.get(ns+'viewportWidth')=='48'
        assert len(v.findall('path'))>=3
        assert all(p.get(ns+'pathData') for p in v.findall('path'))
    colors={p.get(ns+'fillColor') for p in ET.parse(C/'res/drawable/vexa_action_pickup99.xml').getroot()}
    assert {'#12CFC4','#E7A93B','#FFFFFF'}<=colors

def test_all_endpoint_buttons_use_explicit_icon():
    for name in ['MainActivity.kt','VexaMapView.kt']:
        s=text(name)
        for dest in ['true','false']:
            assert f'PassengerYellowAddressButton(passengerMapAction98({dest}), Modifier.weight(1f), destination = {dest}' in s
    assert 'destination = pickingDestination.takeIf' in text('VexaMapView.kt')

def test_search_retry_preserves_route():
    s=text('PassengerRouteEditor.kt')
    assert 'LaunchedEffect(query, target, retry)' in s
    assert 'TextButton(onClick = { retry++ }, enabled = !searching)' in s
    assert 'coroutineContext.ensureActive()' in s
    assert 'if (resultFor == query)' in s
    assert 'if (target) onApply(pickup, point) else onApply(point, destination)' in s

def test_search_cancels_stale_http_and_closes_response():
    s=text('AddressSearch.kt')
    assert 'suspendCancellableCoroutine<List<AddressResult>>' in s
    assert 'continuation.invokeOnCancellation { call.cancel() }' in s
    assert 'call.enqueue(object : Callback' in s and 'response.use' in s
    assert 'catch (e: CancellationException) { throw e }' in s
    assert 'coroutineContext.ensureActive()' in s
    assert 'if (mode == OfflineMapMode.ONLINE) throw e' in s
    assert 'return@withContext local()' in s
