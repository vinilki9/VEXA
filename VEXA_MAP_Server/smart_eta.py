"""Road-only ETA. No traffic, straight-line fallback, or last-mile promise."""
from datetime import datetime, timedelta, timezone
import math

MAX_SECONDS = 14 * 86400
MAX_METERS = 15_000_000
MAX_SNAP = 350

def number(value, lower, upper):
    if type(value) not in (int, float) or not lower <= value <= upper:
        raise RuntimeError("Некорректные данные для ETA")
    return float(value)

def road_eta(result, start, end, departure, distance):
    if not isinstance(result, dict) or not isinstance(departure, datetime) or departure.utcoffset() is None:
        raise RuntimeError("Некорректные данные для ETA")
    meters = number(result.get('distance_meters'), 0, MAX_METERS)
    seconds = number(result.get('duration_seconds'), 0, MAX_SECONDS)
    if meters > 0 and seconds == 0:
        raise RuntimeError("Некорректное время поездки")
    geometry = result.get('geometry')
    points = geometry.get('coordinates') if isinstance(geometry, dict) and geometry.get('type') == 'LineString' else None
    if not isinstance(points, list) or not 2 <= len(points) <= 60000:
        raise RuntimeError("Нет дорожного маршрута для ETA")
    def endpoint(p):
        if not isinstance(p, (list, tuple)) or len(p) < 2:
            raise RuntimeError("Некорректная геометрия ETA")
        return number(p[1], -90, 90), number(p[0], -180, 180)
    start_snap = number(distance(start, endpoint(points[0])), 0, MAX_SNAP)
    end_snap = number(distance(end, endpoint(points[-1])), 0, MAX_SNAP)
    # Use the graph's snap metadata too, if supplied; never hide a larger gap.
    start_snap = max(start_snap, number(result.get('start_snap_meters', start_snap), 0, MAX_SNAP))
    end_snap = max(end_snap, number(result.get('end_snap_meters', end_snap), 0, MAX_SNAP))
    missing = result.get('missing_graph_regions', [])
    if not isinstance(missing, (list, tuple)) or len(missing) > 10 or any(not isinstance(r,str) or not r or len(r)>64 for r in missing):
        raise RuntimeError("Некорректный список пакетов ETA")
    engine = result.get('routing_engine')
    if engine not in ('osrm', 'vexa_graph_pilot', 'vexa_interregional_astar', 'vexa_unified_experimental', 'vexa_timed_experimental'):
        raise RuntimeError("Неизвестный источник ETA")
    departure = departure.astimezone(timezone.utc)
    rounded = math.ceil(seconds)
    return dict(schema='vexa.eta.v1', distance_meters=meters, duration_seconds=rounded,
                duration_minutes=math.ceil(seconds/60), departure_utc=departure.isoformat(),
                arrival_at_utc=(departure+timedelta(seconds=rounded)).isoformat(),
                routing_engine=engine, traffic_included=False, approximate=True,
                scope='installed_road_graph' if engine!='osrm' else 'osrm_road_graph',
                start_snap_meters=start_snap,end_snap_meters=end_snap,
                last_mile_included=False, missing_graph_regions=list(missing),
                experimental=bool(result.get('experimental',False)))
