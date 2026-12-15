#!/usr/bin/env python3
"""Read-only local v2 map audit; never publishes or certifies national coverage."""
import argparse
import gzip
import hashlib
import io
import json
import math
import re
import sqlite3
import stat
import time
import zlib
from contextlib import closing
from pathlib import Path

from server import Pack, Store, REGIONS, distance
from road_hd import nearby, KINDS

DISTRICTS = tuple(list(REGIONS)[:8])
MAX_TILE = 8 * 1024 * 1024
MAX_DETAIL = 1024 * 1024
SCHEMA = 'vexa.map-quality.v1'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def stamp(path):
    for p in (path, *path.parents):
        s = p.lstat()
        require(not stat.S_ISLNK(s.st_mode) and not getattr(s, 'st_file_attributes', 0) & 0x400, 'Linked path is not accepted')
    s = path.stat()
    require(stat.S_ISREG(s.st_mode) and s.st_size > 0, 'Expected nonempty regular map file')
    require(not any(Path(str(path)+suffix).exists() for suffix in ('-wal','-shm','-journal')), 'Close all map writers; SQLite sidecar present')
    return s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns


def digest(path, deadline):
    h=hashlib.sha256()
    with path.open('rb') as f:
        while block:=f.read(4*1024*1024):
            require(time.monotonic()<deadline,'Audit time budget exhausted while hashing')
            h.update(block)
    return h.hexdigest()


def varint(data, i):
    value=0
    for n in range(10):
        require(i<len(data),'Truncated protobuf varint')
        b=data[i];i+=1
        require(n<9 or b<=1,'Protobuf varint overflow')
        value|=(b&127)<<(7*n)
        if b<128:return value,i
    raise ValueError('Invalid protobuf varint')


def fields(data):
    i=0
    while i<len(data):
        key,i=varint(data,i);tag,wire=key>>3,key&7
        require(0<tag<2**29,'Invalid protobuf tag')
        if wire==0:value,i=varint(data,i)
        elif wire in (1,5):
            n=8 if wire==1 else 4;require(i+n<=len(data),'Truncated fixed field');value=data[i:i+n];i+=n
        elif wire==2:
            n,i=varint(data,i);require(n<=len(data)-i,'Truncated protobuf field');value=data[i:i+n];i+=n
        else:raise ValueError('Unsupported protobuf wire type')
        yield tag,wire,value


def tile_inventory(blob):
    """Bounded MVT envelope inventory, not geometry or label rendering validation."""
    require(isinstance(blob,bytes) and 0<len(blob)<=MAX_TILE,'Empty/oversized tile')
    if blob.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:blob=stream.read(MAX_TILE+1)
    require(0<len(blob)<=MAX_TILE,'Empty/oversized decoded tile')
    result={}
    for tag,wire,value in fields(blob):
        if tag!=3:continue
        require(wire==2,'Invalid vector layer field')
        name=None;version=None;count=0
        for t,w,v in fields(value):
            if t==1:
                require(w==2 and name is None and 0<len(v)<=256,'Invalid layer name');name=v.decode('utf-8')
            elif t==15:
                require(w==0 and version is None and v in (1,2),'Invalid MVT version');version=v
            elif t==2:
                require(w==2 and bool(v),'Invalid feature envelope')
                # Check feature wire framing, not semantic geometry commands.
                for _ in fields(v):pass
                count+=1
        require(name is not None and version is not None and name not in result,'Missing/duplicate layer name or version')
        result[name]=count
    require(bool(result),'No MVT layers in tile')
    return result


def point(value):
    require(isinstance(value,list) and len(value)==2 and all(type(x) in (int,float) and math.isfinite(x) for x in value),'Expected numeric coordinate pair [lat, lon]')
    require(-90<=value[0]<=90 and -180<=value[1]<=180,'Coordinate outside range')
    return tuple(value)


def detail(raw):
    require(isinstance(raw,str) and len(raw)<=MAX_DETAIL,'Oversized/invalid detail JSON')
    obj=json.loads(raw);require(isinstance(obj,dict) and obj.get('type')=='Feature','Invalid detail feature')
    props=obj.get('properties');geom=obj.get('geometry')
    require(isinstance(props,dict) and isinstance(props.get('kind'),str) and bool(props['kind']) and isinstance(geom,dict),'Invalid detail properties/geometry')
    xy=geom.get('coordinates');kind=geom.get('type')
    if kind=='Point':xy=[xy]
    else:require(kind=='LineString' and isinstance(xy,list) and 2<=len(xy)<=20000,'Invalid detail geometry')
    for p in xy:
        require(isinstance(p,list) and len(p)==2,'Invalid detail coordinate');point(p[::-1])
    return props['kind']


def load_cases(path):
    def unique(pairs):
        out={}
        for k,v in pairs:require(k not in out,'Duplicate JSON key');out[k]=v
        return out
    with Path(path).open('rb') as f:raw=f.read(1024*1024+1)
    require(len(raw)<=1024*1024,'Cases exceed 1 MiB')
    cfg=json.loads(raw,object_pairs_hook=unique)
    require(isinstance(cfg,dict) and set(cfg)=={'tiles','addresses','routes','entrances','road_objects'},'Expected tiles, addresses, routes, entrances, road_objects')
    for name,rows in cfg.items():
        require(isinstance(rows,list) and len(rows)<=16,'At most 16 cases per group')
        for row in rows:
            require(isinstance(row,dict),'Invalid case')
            if name=='tiles':
                require(set(row)=={'xyz','layers'},'Tile case fields');xyz=row['xyz'];layers=row['layers']
                require(isinstance(xyz,list) and len(xyz)==3 and all(type(v) is int for v in xyz),'Invalid XYZ')
                z,x,y=xyz;require(0<=z<=22 and 0<=x<2**z and 0<=y<2**z,'XYZ outside range')
                require(isinstance(layers,list) and 0<len(layers)<=20 and all(isinstance(s,str) and 0<len(s)<=256 for s in layers),'Invalid expected layers')
            elif name=='addresses':
                require(set(row)=={'query','expected_name','point','tolerance_m'},'Address case fields')
                require(all(isinstance(row[k],str) and 0<len(row[k].strip())<=160 for k in ('query','expected_name')),'Invalid address text');point(row['point'])
                require(type(row['tolerance_m']) in (int,float) and 0<row['tolerance_m']<=350,'Invalid address tolerance')
            elif name in ('entrances','road_objects'):
                require(set(row)==({'point','tolerance_m','label'} if name=='entrances' else {'point','tolerance_m','kind'}),'Object case fields');point(row['point'])
                require(type(row['tolerance_m']) in (int,float) and 0<row['tolerance_m']<=100,'Invalid object tolerance')
                if name=='entrances':require(isinstance(row['label'],str) and 0<len(row['label'])<=100,'Invalid entrance label')
                else:require(isinstance(row['kind'],str) and row['kind'] in KINDS,'Unknown road object kind')
            else:
                require(set(row)=={'start','end','max_distance_m','max_duration_s'},'Route case fields');point(row['start']);point(row['end'])
                require(all(type(row[k]) in (int,float) and math.isfinite(row[k]) and 0<row[k]<=limit for k,limit in [('max_distance_m',15000000),('max_duration_s',1209600)]),'Invalid route limits')
    return cfg


def audit(path, region, expected_sha, cases=None, timeout=300):
    path=Path(path).absolute();require(region in DISTRICTS,'Expected canonical district ID');require(isinstance(expected_sha,str) and re.fullmatch('[a-f0-9]{64}',expected_sha),'Expected lowercase SHA-256')
    require(type(timeout) is int and 1<=timeout<=3600,'Audit timeout must be 1..3600 seconds')
    end=time.monotonic()+timeout;before=stamp(path);require(digest(path,end)==expected_sha,'Map SHA-256 mismatch')
    errors=[];notes=[];counts={};samples={};checks=[]
    def check(label,sql):
        if db.execute(sql).fetchone():errors.append(label)
    def num(table):
        counts[table]=db.execute('SELECT count(*) FROM '+table).fetchone()[0]
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA cache_size=-16384');db.execute('PRAGMA trusted_schema=OFF');db.set_progress_handler(lambda:int(time.monotonic()>end),10000)
        require(db.execute('PRAGMA quick_check').fetchall()==[('ok',)],'SQLite integrity check failed')
        check('duplicate metadata keys','SELECT 1 FROM metadata GROUP BY name HAVING count(*)>1 LIMIT 1')
        meta=dict(db.execute('SELECT name,value FROM metadata'))
        require(meta.get('format')=='pbf' and meta.get('vexa_region_id') in (region,REGIONS[region][0]),'Wrong map format/region')
        require(meta.get('vexa_navigation_schema')=='v2' and not any(k.startswith(('vexa_sequence_','vexa_timed_','vexa_selective_')) for k in meta),'Only ordinary v2 maps accepted')
        require(meta.get('vexa_detail_schema')=='v1' and meta.get('vexa_road_hd_schema')=='v1','Missing details or Road HD schema')
        tables={r[0] for r in db.execute('SELECT name FROM sqlite_master')}
        required={'tiles','vexa_nodes','vexa_edges','vexa_turn_restrictions','vexa_places','vexa_terms','vexa_detail_features','vexa_detail_cells','vexa_hd_objects','vexa_hd_roads','vexa_hd_road_rtree','vexa_nodes_lat_lon_idx','vexa_edges_source_idx'}
        require(required<=tables,'Missing required map tables/indexes')
        layers=json.loads(meta.get('json','{}')).get('vector_layers',[])
        declared={x['id'] for x in layers if isinstance(x,dict) and isinstance(x.get('id'),str)}
        require(bool(declared&{'road','transportation'}),'Missing declared road layer')
        for group,options in {'street_names':{'transportation_name'},'buildings':{'building'},'house_numbers':{'housenumber','address'},'poi':{'poi'}}.items():
            if not declared&options:notes.append('Review absent declared layer: '+group)
        for t in sorted(required-{'vexa_nodes_lat_lon_idx','vexa_edges_source_idx'}):num(t)
        if counts['tiles']==0 or counts['vexa_nodes']<2 or any(counts[t]==0 for t in ('vexa_edges','vexa_places','vexa_terms','vexa_hd_roads')):errors.append('empty required dataset')
        check('invalid tile coordinates/blob',f"SELECT 1 FROM tiles WHERE typeof(zoom_level)!='integer' OR zoom_level NOT BETWEEN 0 AND 22 OR typeof(tile_column)!='integer' OR typeof(tile_row)!='integer' OR tile_column<0 OR tile_row<0 OR tile_column >= (1 << zoom_level) OR tile_row >= (1 << zoom_level) OR typeof(tile_data)!='blob' OR length(tile_data) NOT BETWEEN 1 AND {MAX_TILE} LIMIT 1")
        def invalid_coord(lat,lon):return f"(typeof({lat}) NOT IN ('integer','real') OR {lat} NOT BETWEEN -90 AND 90 OR typeof({lon}) NOT IN ('integer','real') OR {lon} NOT BETWEEN -180 AND 180)"
        for t in ('vexa_nodes','vexa_places'):check('invalid '+t+' coordinates',f'SELECT 1 FROM {t} WHERE '+invalid_coord('latitude','longitude')+' LIMIT 1')
        check('invalid edge weights',"SELECT 1 FROM vexa_edges WHERE typeof(distance_m) NOT IN ('real','integer') OR typeof(duration_s) NOT IN ('real','integer') OR distance_m<=0 OR distance_m>1e12 OR duration_s<=0 OR duration_s>1e12 LIMIT 1")
        check('edge without node','SELECT 1 FROM vexa_edges e LEFT JOIN vexa_nodes a ON a.node_id=e.source_id LEFT JOIN vexa_nodes b ON b.node_id=e.target_id WHERE a.node_id IS NULL OR b.node_id IS NULL LIMIT 1')
        check('turn without directed edge','SELECT 1 FROM vexa_turn_restrictions t WHERE NOT EXISTS(SELECT 1 FROM vexa_edges e WHERE e.source_id=t.from_id AND e.target_id=t.via_id) OR NOT EXISTS(SELECT 1 FROM vexa_edges e WHERE e.source_id=t.via_id AND e.target_id=t.to_id) LIMIT 1')
        check('term without address',"SELECT 1 FROM vexa_terms t LEFT JOIN vexa_places p ON p.place_id=t.place_id WHERE p.place_id IS NULL OR typeof(t.term)!='text' OR trim(t.term)='' LIMIT 1")
        check('invalid address name',"SELECT 1 FROM vexa_places WHERE typeof(name)!='text' OR trim(name)='' LIMIT 1")
        check('detail cell without feature','SELECT 1 FROM vexa_detail_cells c LEFT JOIN vexa_detail_features f ON f.id=c.feature_id WHERE f.id IS NULL LIMIT 1')
        check('invalid detail blob',f"SELECT 1 FROM vexa_detail_features WHERE typeof(geojson)!='text' OR length(geojson) NOT BETWEEN 1 AND {MAX_DETAIL} LIMIT 1")
        check('invalid Road HD object','SELECT 1 FROM vexa_hd_objects WHERE '+invalid_coord('lat','lon')+" OR (bearing IS NOT NULL AND (typeof(bearing) NOT IN ('integer','real') OR bearing<0 OR bearing>=360)) LIMIT 1")
        check('invalid Road HD segment','SELECT 1 FROM vexa_hd_roads WHERE '+invalid_coord('alat','alon')+' OR '+invalid_coord('blat','blon')+' OR (alat=blat AND alon=blon) LIMIT 1')
        check('invalid Road HD speed/lanes',"SELECT 1 FROM vexa_hd_roads WHERE (limit_kmh IS NOT NULL AND (typeof(limit_kmh)!='integer' OR limit_kmh NOT BETWEEN 5 AND 150)) OR (lanes IS NOT NULL AND (typeof(lanes)!='integer' OR lanes NOT BETWEEN 1 AND 12)) LIMIT 1")
        check('Road HD index missing segment','SELECT 1 FROM vexa_hd_roads r LEFT JOIN vexa_hd_road_rtree i ON i.id=r.rowid WHERE i.id IS NULL LIMIT 1')
        check('Road HD index orphan','SELECT 1 FROM vexa_hd_road_rtree i LEFT JOIN vexa_hd_roads r ON r.rowid=i.id WHERE r.rowid IS NULL LIMIT 1')
        if 'vexa_node_rtree' in tables:
            check('node spatial index missing node','SELECT 1 FROM vexa_nodes n LEFT JOIN vexa_node_rtree i ON i.node_id=n.node_id WHERE i.node_id IS NULL LIMIT 1')
            check('node spatial index orphan','SELECT 1 FROM vexa_node_rtree i LEFT JOIN vexa_nodes n ON n.node_id=i.node_id WHERE n.node_id IS NULL LIMIT 1')
        else:notes.append('Node Rtree absent; review performance')
        if 'vexa_glyphs' not in tables or {0,256,1024}!={r[0] for r in db.execute("SELECT range_start FROM vexa_glyphs WHERE fontstack='Noto Sans Regular' AND range_start IN (0,256,1024) AND length(pbf) BETWEEN 1 AND 2097152")}:
            notes.append('Review local Latin/Cyrillic glyph ranges')
        # Bounded storage-order sample, not a coverage statistic. Full SQL checks above.
        observed={};detail_kinds={};sample_count=0;detail_count=0
        if not errors:
            for z in range(23):
                for (blob,) in db.execute('SELECT tile_data FROM tiles WHERE zoom_level=? LIMIT 2',(z,)):
                    sample_count+=1
                    for layer,n in tile_inventory(blob).items():observed[layer]=observed.get(layer,0)+n
            for (raw,) in db.execute('SELECT geojson FROM vexa_detail_features ORDER BY id LIMIT 256'):
                k=detail(raw);detail_count+=1;detail_kinds[k]=detail_kinds.get(k,0)+1
            if not any(observed.get(k,0)>0 for k in ('road','transportation')):notes.append('Road features not seen in automatic tile sample; add reviewed XYZ cases')
            if not detail_kinds.get('entrance'):notes.append('Entrances not seen in bounded detail sample; inspect real locations')
        samples={'tile_count':sample_count,'layer_feature_envelopes':observed,'detail_count':detail_count,'detail_kinds':detail_kinds}
        if not errors:
            store=Store(None,explicit_packs={region:Pack(region,path)})
            for group,rows in (cases or {}).items():
                for i,row in enumerate(rows):
                    require(time.monotonic()<end,'Audit time budget exhausted')
                    try:
                        if group=='tiles':
                            blob=store.tile(*row['xyz']);actual=tile_inventory(blob);ok=all(actual.get(l,0)>0 for l in row['layers'])
                        elif group=='addresses':
                            actual=store.search(row['query']);ok=any(r['name']==row['expected_name'] and distance((r['latitude'],r['longitude']),point(row['point']))<=row['tolerance_m'] for r in actual)
                        elif group=='entrances':
                            lat,lon=point(row['point']);dy=0.001;dx=min(.05,dy/max(.02,math.cos(math.radians(lat))))
                            result=store.details(max(-90,lat-dy),max(-180,lon-dx),min(90,lat+dy),min(180,lon+dx));ok=False
                            for f in result['features']:
                                props=f.get('properties',{});g=f.get('geometry',{})
                                if props.get('kind')=='entrance' and props.get('label')==row['label'] and g.get('type')=='Point' and distance((lat,lon),point(g['coordinates'][::-1]))<=row['tolerance_m']:ok=True;break
                            ok=ok and not result['truncated']
                        elif group=='road_objects':
                            lat,lon=point(row['point']);result=nearby([path],lat,lon,radius=max(10,row['tolerance_m']));ok=result['available'] and not result['truncated'] and any(o['kind']==row['kind'] and distance((lat,lon),(o['lat'],o['lon']))<=row['tolerance_m'] for o in result['objects'])
                        else:
                            start,goal=point(row['start']),point(row['end']);r=store.route(start,goal);geom=r['geometry']['coordinates'];ok=(0<r['distance_meters']<=row['max_distance_m'] and 0<r['duration_seconds']<=row['max_duration_s'] and distance(start,point(geom[0][::-1]))<=350 and distance(goal,point(geom[-1][::-1]))<=350)
                        checks.append({'group':group,'index':i+1,'ok':bool(ok)})
                    except (ValueError,RuntimeError,sqlite3.Error,OSError,EOFError,zlib.error,TypeError,KeyError,IndexError):checks.append({'group':group,'index':i+1,'ok':False})
            if any(not c['ok'] for c in checks):errors.append('one or more reviewed cases failed')
    require(time.monotonic()<end,'Audit time budget exhausted')
    require(stamp(path)==before,'Map changed during audit')
    reviewed=bool(cases and all(cases.get(k) for k in ('tiles','addresses','routes','entrances','road_objects')))
    return {'schema':SCHEMA,'region':region,'sha256':expected_sha,'ok':not errors,'errors':errors,'review_notes':notes,'counts':counts,'samples':samples,'cases':checks,'reviewed_case_groups_present':reviewed,'read_only':True,'production_approved':False,'national_routing_certified':False,'visual_rendering_verified':False,'coverage_verified':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('mbtiles',type=Path);p.add_argument('--region',required=True,choices=DISTRICTS);p.add_argument('--sha256',required=True);p.add_argument('--cases',type=Path);p.add_argument('--timeout',type=int,default=300);a=p.parse_args()
    try:r=audit(a.mbtiles,a.region,a.sha256,load_cases(a.cases) if a.cases else None,a.timeout)
    except (ValueError,OSError,EOFError,zlib.error,sqlite3.Error,TypeError,KeyError,AttributeError,OverflowError,RecursionError) as exc:r={'schema':SCHEMA,'ok':False,'errors':[str(exc)],'production_approved':False,'national_routing_certified':False}
    print(json.dumps(r,ensure_ascii=False,indent=2));raise SystemExit(0 if r['ok'] else 2)

if __name__=='__main__':main()
