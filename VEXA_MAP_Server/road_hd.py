"""Read verified OSM-derived HD overlays from regional MBTiles. No guessed limits."""
import math, sqlite3, time
from contextlib import closing
from pathlib import Path
KINDS = {'traffic_signal','speed_camera','camera','railway','crossing','bump','stop','give_way','danger','roadworks','sign'}

def nearby(paths, lat, lon, radius=650):
    if not all(map(math.isfinite,(lat,lon,radius))) or not -85<=lat<=85 or not -180<=lon<=180 or not 10<=radius<=800:
        raise ValueError('Invalid road query')
    dy=radius/111195; dx=dy/max(.087,math.cos(math.radians(lat)))
    bounds=(lat-dy,lat+dy,lon-dx,lon+dx)
    result={'schema':'vexa.road.hd.v1','available':False,'objects':[],'roads':[],'truncated':False}
    seen=set(); deadline=time.monotonic()+3
    for path in paths:
        try:
            with closing(sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
                db.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
                if db.execute("SELECT value FROM metadata WHERE name='vexa_road_hd_schema'").fetchone()!=('v1',): continue
                result['available']=True
                for row in db.execute('SELECT id,kind,lat,lon,label,bearing FROM vexa_hd_objects WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? LIMIT 601',bounds):
                    if row[0] in seen: continue
                    if len(result['objects'])>=600: result['truncated']=True; break
                    seen.add(row[0]); result['objects'].append(dict(zip(('id','kind','lat','lon','label','bearing'),row)))
                # Query roads only in a small neighborhood around GPS. Rtree covers long segments.
                dy2=180/111195; dx2=dy2/max(.087,math.cos(math.radians(lat)))
                for row in db.execute('SELECT r.id,r.alat,r.alon,r.blat,r.blon,r.limit_kmh,r.lanes,r.turn_lanes FROM vexa_hd_roads r JOIN vexa_hd_road_rtree i ON i.id=r.rowid WHERE i.maxlat>=? AND i.minlat<=? AND i.maxlon>=? AND i.minlon<=? LIMIT 601',(lat-dy2,lat+dy2,lon-dx2,lon+dx2)):
                    if len(result['roads'])>=600: result['truncated']=True; break
                    result['roads'].append(dict(zip(('id','alat','alon','blat','blon','limit_kmh','lanes','turn_lanes'),row)))
        except sqlite3.Error:
            result['truncated']=True
    return result
