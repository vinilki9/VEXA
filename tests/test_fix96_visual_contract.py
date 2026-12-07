"""FIX96: source-level contracts and PNG structure, not Android device tests."""
from pathlib import Path
import struct
ROOT=Path(__file__).resolve().parents[1]
C=ROOT/'android/client/app/src/main/java/ru/vexa/client'
D=ROOT/'android/driver/app/src/main/java/ru/vexa/driver'
S=ROOT/'android/shared/vexa-map-offline/src/main/java/ru/vexa/offline'
CR=ROOT/'android/client/app/src/main/res/drawable-nodpi'
SR=ROOT/'android/shared/vexa-map-offline/src/main/res/drawable-nodpi'
def read(path): return path.read_text(encoding='utf8')
def png(path):
    b=path.read_bytes(); assert b[:8]==b'\x89PNG\r\n\x1a\n'; return struct.unpack('>II',b[16:24]), b[25]
def test_panel_png_and_dynamic_clip():
    assert png(CR/'vexa_panel96.png')==((256,512),2)
    t=read(C/'MainActivity.kt')
    assert 'painterResource(R.drawable.vexa_panel96)' in t
    assert 'clip(RoundedCornerShape(topStart=28.dp,topEnd=28.dp))' in t
    assert '(sheetHeight - 28.dp).coerceAtLeast(0.dp)' in t
    assert 'border = BorderStroke(1.2.dp, Color(0xFF24D5C2))' in t
    assert 'PassengerPanelRules91.dragged' in t and 'PassengerPanelRules91.settle' in t
    assert 'val INITIAL = 0.50f' in read(C/'PassengerPanelRules91.kt')
def test_pickup_mode_replaces_search_toggle():
    t=read(C/'VexaMapView.kt'); m=read(C/'MainActivity.kt')
    assert 'OutlinedTextField(value = query' not in t
    assert 'else 68.dp' in t and 'else 12.dp' in t
    assert 'onChoosePickupAtGps()' in t and 'searchFocus.requestFocus()' not in t
    assert 'BackHandler(enabled = choosingPickup)' in m
    assert 'if (!choosingPickup) Surface(' in m
    assert 'onChoosePickupAtGps = { if (canChoosePickup) { pickingDestination = false; choosingPickup = true } }' in m
    assert 'controlsVisible && compassVisible && mapWindowFocused && !choosingPickup' in t
def test_avatar_local_only():
    t=read(C/'PassengerPanelHeader96.kt')
    for value in ('key(owner)','MessageDigest.getInstance("SHA-256")','context.noBackupFilesDir','AtomicFile','ActivityResultContracts.GetContent()','inSampleSize=sample','Удалить фото','Bitmap.createScaledBitmap(cropped,256,256,true)'):
        assert value in t
    assert 'ApiClient' not in t and 'http' not in t
    assert 'PassengerPanelHeader96(draftKey, customerName' in read(C/'MainActivity.kt')
def test_map_brand_native_attribution_preserved():
    t=read(S/'MapBrand96.kt')
    assert 'setLogoEnabled(false)' in t and 'setAttributionEnabled(true)' in t
    assert 'setAttributionMargins' in t and '© OpenStreetMap' in t
    for p in (C/'VexaMapView.kt',D/'DriverMap.kt'):
        t=read(p); assert 'configureMapBrand96(' in t and 'MapBrand96(Modifier.align(Alignment.BottomStart)' in t
def test_canopy_only_polygon_layers():
    t=read(S/'MapBrand96.kt')
    for theme in ('day','night'): assert png(SR/f'vexa_canopy97_{theme}.png')==((512,512),6)
    assert 'listOf("landcover","landuse","park-fill")' in t
    assert 'if (baseId != "park-fill") layer.setFilter(woody)' in t
    assert 'layer.setMinZoom(15f)' in t and 'fillPattern(image)' in t
    assert 'style.installCanopy96(context, night)' not in read(C/'VexaMapView.kt')
    assert read(D/'DriverMap.kt').count('if (!economy) style.installCanopy96(context, night)')==2
def test_route_and_finish_shared():
    t=read(S/'MapBrand96.kt')
    assert png(SR/'vexa_finish96.png')==((160,176),6)
    assert 'lineCap("round"),lineJoin("round")' in t and '#45F52C' in t
    assert 'lineBlur(blur)' in t and 'lineOpacity(opacity)' in t
    assert 'coords.put(JSONArray().put(lon).put(lat))' in t
    assert 'iconAnchor("bottom")' in t
    for p in (C/'VexaMapView.kt',D/'DriverMap.kt'):
        assert 'style.updateGreenRoute96(' in read(p) and 'style.updateFinish96(' in read(p)
    assert (CR/'vexa_pedestrian94.png').read_bytes()==(ROOT/'android/driver/app/src/main/res/drawable-nodpi/vexa_pedestrian94.png').read_bytes()
