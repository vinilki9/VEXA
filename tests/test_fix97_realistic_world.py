from pathlib import Path
import struct
R=Path(__file__).resolve().parents[1]
C=R/'android/client/app/src/main/java/ru/vexa/client'
D=R/'android/driver/app/src/main/java/ru/vexa/driver'
S=R/'android/shared/vexa-map-offline/src/main/java/ru/vexa/offline'
def read(p):return p.read_text()
def test_driver_only_vegetation():
    assert 'installCanopy96' not in read(C/'VexaMapView.kt')
    assert read(D/'DriverMap.kt').count('if (!economy) style.installCanopy96(context, night)')==2
    for theme in ('day','night'):
        raw=R/'android/shared/vexa-map-offline/src/main/res/drawable-nodpi'/f'vexa_canopy97_{theme}.png'
        b=raw.read_bytes();assert struct.unpack('>II',b[16:24])==(512,512) and b[25]==6

def test_buildings_from_vector_data():
    t=read(S/'RealisticMap97.kt');assert 'flat?.sourceId ?: extruded?.sourceId ?: return' in t
    assert 'fillTranslate' in t and 'fillOutlineColor' in t and 'render_height' in t and 'building:levels' in t
    assert 'style.installBuildings97(night, false)' in read(C/'VexaMapView.kt')
    assert read(D/'DriverMap.kt').count('style.installBuildings97(night, visual.buildings3d')==2

def test_no_editable_map_search():
    assert 'Адрес или место' not in read(C/'VexaMapView.kt')
    d=read(D/'DriverMap.kt');assert 'Интерактивный поиск' not in d and 'BasicTextField(' not in d
    assert 'launchVoiceSearch()' in d and 'selectManualDestination' in d
    assert 'AddressSearch.search(context, query.trim())' in read(C/'PassengerRouteEditor.kt')

def test_pickup_confirm_not_immediate():
    c=read(C/'VexaMapView.kt');m=read(C/'MainActivity.kt')
    assert 'gpsPickupPending = true' in c and 'if (isPicking) gpsPickupPending = false' in c
    assert 'onChoosePickupAtGps = { if (canChoosePickup) { pickingDestination = false; choosingPickup = true } }' in m
    assert 'onConfirmPickup(AddressResult(label, target.latitude, target.longitude), null)' in c

def test_real_road_data():
    t=read(S/'RoadObjects97.kt');assert 'vexa_road_hd_schema' in t and 'vexa_hd_objects WHERE lat BETWEEN' in t
    assert '/v1/road-hd' in t and 'groups97=linkedMapOf(15' in t and 'layer.setMinZoom(zoom.toFloat())' in t
    assert 'objects.filter { it.valid97() }' in t and 'take(600)' in t
    assert 'updateRoadObjects97' in read(D/'DriverRoadHd.kt') and 'loadRoadObjects97' in read(C/'VexaMapView.kt')

def test_brand_transparent_and_attribution_visible():
    t=read(S/'MapBrand96.kt');s=t.split('fun MapBrand96(',1)[1].split('/** Decorative canopy',1)[0]
    assert '.background(' not in s and '© OpenStreetMap' in s and 'setAttributionEnabled(true)' in t

def test_road_voice_reuses_route_engine():
    t=read(D/'DriverRouteVoice.kt');assert 'nextHdAlert(context,hdData,fix,gpsFresh,points)' in t and 'roadSpoken' in t
    assert 'speech97' in read(D/'DriverRoadHd.kt') and 'hdData = hdData' in read(D/'DriverMap.kt')
