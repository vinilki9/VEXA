#!/usr/bin/env python3
"""Local read-only audit of a homogeneous v2 or full v5 interregional graph set.
Never writes markers, publishes maps, or approves production.
"""
import argparse
import contextlib
from datetime import datetime
import json
import math
from pathlib import Path
import re
import sqlite3
import time

from map_quality159 import DISTRICTS, digest, stamp, require
from interregional import route, distance, MAX_DIRECT, MAX_ROUTE, MAX_POINTS
import sequence_bundle
import timed_bundle

SCHEMA = 'vexa.interregional-quality.v1'
SHA = re.compile('[0-9a-f]{64}')
MAX_SECONDS = 14 * 86400


def valid_number(v, lo, hi):
    return type(v) in (float, int) and lo <= v <= hi


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON key')
        result[key] = value
    return result


def load_config(path):
    path = Path(path).absolute()
    with path.open('rb') as f:
        raw = f.read(1024*1024+1)
    require(len(raw)<=1024*1024, 'Configuration exceeds 1 MiB')
    cfg = json.loads(raw, object_pairs_hook=unique)
    validate_config(cfg)
    for row in cfg['packages']:
        row['path'] = str(path.parent / row['path'])
    return cfg


def validate_config(cfg):
    require(isinstance(cfg,dict) and set(cfg)=={'snapshot','scope','packages','cases'}, 'Configuration fields')
    require(isinstance(cfg['snapshot'],str) and SHA.fullmatch(cfg['snapshot']), 'Expected snapshot SHA-256')
    require(cfg['scope'] in ('regional','national'), 'Unknown audit scope')
    rows=cfg['packages']; require(isinstance(rows,list) and 2<=len(rows)<=8,'Require 2–8 district packages')
    ids=[]
    for r in rows:
        require(isinstance(r,dict) and set(r)=={'region','path','sha256'},'Package fields')
        require(r['region'] in DISTRICTS and isinstance(r['path'],str) and 0<len(r['path'])<=4096 and isinstance(r['sha256'],str) and SHA.fullmatch(r['sha256']),'Invalid package entry')
        ids.append(r['region'])
    require(len(ids)==len(set(ids)),'Duplicate district')
    if cfg['scope']=='national':require(set(ids)==set(DISTRICTS),'National scope requires all eight districts')
    cases=cfg['cases'];require(isinstance(cases,list) and 1<=len(cases)<=32,'Require 1–32 reviewed routes')
    for c in cases:
        require(isinstance(c,dict) and set(c)=={'start','end','departure','min_distance_m','max_distance_m','max_duration_s','compare_reference'},'Route case fields')
        for p in (c['start'],c['end']):
            require(isinstance(p,dict) and set(p)=={'region','node_id'} and p['region'] in ids and type(p['node_id']) is int and 0<p['node_id']<2**63,'Invalid endpoint')
        require(c['start']['region']!=c['end']['region'],'Require endpoints in different districts')
        require(valid_number(c['min_distance_m'],0,MAX_ROUTE) and valid_number(c['max_distance_m'],1,MAX_ROUTE) and c['min_distance_m']<=c['max_distance_m'] and valid_number(c['max_duration_s'],1,MAX_SECONDS),'Invalid route limits')
        require(type(c['compare_reference']) is bool,'Expected reference switch')
        require(isinstance(c['departure'],str) and len(c['departure'])<=40,'Expected explicit ISO departure')
        dt=datetime.fromisoformat(c['departure']);require(dt.tzinfo is not None and dt.utcoffset() is not None,'Departure requires timezone')
    return cfg


def open_map(path, deadline):
    db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)
    try:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF');db.execute('PRAGMA cache_size=-4096');db.execute('PRAGMA temp_store=FILE')
        db.set_progress_handler(lambda:int(time.monotonic()>=deadline),10000)
        db.create_function('vexa_distance',4,lambda a,b,c,d:distance((a,b),(c,d)),deterministic=True)
        return db
    except BaseException:
        db.close();raise


def reject_row(db, sql, message):
    require(db.execute(sql).fetchone() is None,message)


def local(db,rid,snapshot):
    require(db.execute('PRAGMA quick_check').fetchall()==[('ok',)],'SQLite integrity failed: '+rid)
    reject_row(db,'SELECT 1 FROM metadata GROUP BY name HAVING count(*)>1 LIMIT 1','Duplicate metadata: '+rid)
    meta=timed_bundle.metadata(db)
    schema=meta.get('vexa_navigation_schema')
    require(schema in ('v2',sequence_bundle.UNIFIED_SCHEMA),'Only homogeneous v2 or full v5 supported')
    require(meta.get('vexa_graph_snapshot')==snapshot and meta.get('vexa_graph_namespace')=='osm-node-v1' and sequence_bundle.region_id(meta.get('vexa_region_id'))==rid,'Region/namespace/snapshot mismatch: '+rid)
    if schema=='v2':require(not any(k.startswith(('vexa_timed_','vexa_sequence_','vexa_selective_')) for k in meta),'Unexpected experimental rules in v2')
    names={x[0]:x[1] for x in db.execute('SELECT name,type FROM sqlite_master')}
    for t in ('metadata','vexa_nodes','vexa_edges','vexa_turn_restrictions','tiles'):require(names.get(t)=='table','Missing graph table: '+t)
    for t in ('vexa_nodes_lat_lon_idx','vexa_edges_source_idx'):require(names.get(t)=='index','Missing graph index: '+t)
    require(db.execute("SELECT 1 FROM metadata WHERE name='format' AND value='pbf'").fetchone() and db.execute('SELECT 1 FROM tiles LIMIT 1').fetchone(),'Expected PBF MBTiles: '+rid)
    require(db.execute('SELECT 1 FROM vexa_edges LIMIT 1').fetchone(),'Empty graph: '+rid)
    pk=[r[1] for r in db.execute('PRAGMA table_info(vexa_nodes)') if r[5]]
    require(pk==['node_id'],'OSM node_id must be the primary key: '+rid)
    reject_row(db,"SELECT 1 FROM vexa_nodes WHERE typeof(node_id)!='integer' OR node_id<=0 OR typeof(latitude) NOT IN ('real','integer') OR typeof(longitude) NOT IN ('real','integer') OR latitude NOT BETWEEN -90 AND 90 OR longitude NOT BETWEEN -180 AND 180 LIMIT 1",'Invalid OSM node: '+rid)
    reject_row(db,'''SELECT 1 FROM vexa_edges e LEFT JOIN vexa_nodes a ON a.node_id=e.source_id LEFT JOIN vexa_nodes b ON b.node_id=e.target_id
      WHERE a.node_id IS NULL OR b.node_id IS NULL OR typeof(e.source_id)!='integer' OR typeof(e.target_id)!='integer' OR typeof(e.distance_m) NOT IN ('real','integer') OR typeof(e.duration_s) NOT IN ('real','integer') OR e.distance_m<=0 OR e.distance_m>15000000 OR e.duration_s<=0 OR e.duration_s>1e9
      OR vexa_distance(a.latitude,a.longitude,b.latitude,b.longitude)>e.distance_m+0.001
      OR vexa_distance(a.latitude,a.longitude,b.latitude,b.longitude)>60*e.duration_s+0.000001 LIMIT 1''','Invalid directed edge/weight: '+rid)
    reject_row(db,'''SELECT 1 FROM vexa_edges a JOIN vexa_edges b ON a.source_id=b.source_id AND a.target_id=b.target_id WHERE a.distance_m<>b.distance_m OR a.duration_s<>b.duration_s LIMIT 1''','Conflicting local arc weights: '+rid)
    reject_row(db,"SELECT 1 FROM vexa_turn_restrictions WHERE typeof(from_id)!='integer' OR typeof(via_id)!='integer' OR typeof(to_id)!='integer' OR min(from_id,via_id,to_id)<=0 LIMIT 1",'Invalid static rule: '+rid)
    if names.get('vexa_node_rtree')=='table':
        reject_row(db,'SELECT 1 FROM vexa_nodes n LEFT JOIN vexa_node_rtree r ON r.node_id=n.node_id WHERE r.node_id IS NULL OR n.latitude NOT BETWEEN r.min_lat AND r.max_lat OR n.longitude NOT BETWEEN r.min_lon AND r.max_lon LIMIT 1','Invalid spatial index: '+rid)
        reject_row(db,'SELECT 1 FROM vexa_node_rtree r LEFT JOIN vexa_nodes n ON n.node_id=r.node_id WHERE n.node_id IS NULL LIMIT 1','Orphan spatial index: '+rid)
    return schema,meta


def seam(db, other, a, b, strict):
    db.execute('ATTACH DATABASE ? AS peer',(other.as_uri()+'?mode=ro',))
    try:
        label=a+' / '+b
        reject_row(db,'SELECT 1 FROM main.vexa_nodes a JOIN peer.vexa_nodes b USING(node_id) WHERE abs(a.latitude-b.latitude)>1e-7 OR abs(a.longitude-b.longitude)>1e-7 LIMIT 1','Conflicting shared OSM coordinates: '+label)
        reject_row(db,'SELECT 1 FROM main.vexa_edges a JOIN peer.vexa_edges b ON a.source_id=b.source_id AND a.target_id=b.target_id WHERE a.distance_m<>b.distance_m OR a.duration_s<>b.duration_s LIMIT 1','Conflicting shared arc weights: '+label)
        for src,dst in [('main','peer'),('peer','main')]:
            # In v5 require replication even if both arcs are not present locally.
            condition=(f'EXISTS(SELECT 1 FROM {dst}.vexa_nodes n WHERE n.node_id=t.via_id)' if strict else f'EXISTS(SELECT 1 FROM {dst}.vexa_edges e WHERE e.source_id=t.from_id AND e.target_id=t.via_id) AND EXISTS(SELECT 1 FROM {dst}.vexa_edges e WHERE e.source_id=t.via_id AND e.target_id=t.to_id)')
            reject_row(db,f'SELECT 1 FROM {src}.vexa_turn_restrictions t WHERE {condition} AND NOT EXISTS(SELECT 1 FROM {dst}.vexa_turn_restrictions r WHERE r.from_id=t.from_id AND r.via_id=t.via_id AND r.to_id=t.to_id) LIMIT 1','Conflicting static turns: '+label)
            if db.execute(f"SELECT 1 FROM {src}.sqlite_master WHERE name='vexa_turn_vias' AND type='table'").fetchone():
                for col in ('source_id','target_id'):
                    reject_row(db,f'SELECT 1 FROM {src}.vexa_turn_vias v JOIN {dst}.vexa_edges e ON e.{col}=v.via_id WHERE NOT EXISTS(SELECT 1 FROM {src}.vexa_edges x WHERE x.source_id=e.source_id AND x.target_id=e.target_id) LIMIT 1','Clipped restricted junction: '+label)
        shared=db.execute('SELECT count(*) FROM main.vexa_nodes a JOIN peer.vexa_nodes b USING(node_id)').fetchone()[0]
        arcs=db.execute('SELECT count(*) FROM main.vexa_edges a JOIN peer.vexa_edges b ON a.source_id=b.source_id AND a.target_id=b.target_id').fetchone()[0]
        return {'regions':[a,b],'shared_nodes':shared,'shared_arc_rows':arcs}
    finally:db.execute('DETACH DATABASE peer')


def verify_static_arcs(dbs, deadline):
    # Most rules are local. Only stream the exceptional ones across other DBs.
    for db in dbs.values():
        for a,b,c in db.execute('''SELECT from_id,via_id,to_id FROM vexa_turn_restrictions t WHERE NOT EXISTS(SELECT 1 FROM vexa_edges e WHERE e.source_id=t.from_id AND e.target_id=t.via_id) OR NOT EXISTS(SELECT 1 FROM vexa_edges e WHERE e.source_id=t.via_id AND e.target_id=t.to_id)'''):
            require(time.monotonic()<deadline,'Audit time budget exhausted')
            for x,y in ((a,b),(b,c)):
                require(any(d.execute('SELECT 1 FROM vexa_edges WHERE source_id=? AND target_id=? LIMIT 1',(x,y)).fetchone() for d in dbs.values()),'Static turn references absent directed arc')


def endpoint(dbs, row):
    rid,nid=row['region'],row['node_id'];xy=dbs[rid].execute('SELECT latitude,longitude FROM vexa_nodes WHERE node_id=?',(nid,)).fetchone()
    require(xy is not None,'Missing reviewed endpoint')
    # An endpoint in an overlap is not evidence that the route used both districts.
    for key,db in dbs.items():
        if key!=rid:
            require(not db.execute('SELECT 1 FROM vexa_nodes WHERE node_id=? OR (latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ?) LIMIT 1',(nid,xy[0]-1e-7,xy[0]+1e-7,xy[1]-1e-7,xy[1]+1e-7)).fetchone(),'Reviewed endpoint is not exclusive to its district')
    return tuple(xy)


def validate_result(r,a,b,c,ids):
    require(isinstance(r,dict) and set(r.get('region_ids',[]))==set(ids) and r.get('missing_graph_regions')==[],'No complete-set road route')
    require(r.get('routing_engine') in ('vexa_interregional_astar','vexa_unified_experimental'),'Unexpected routing engine')
    meters,seconds=r.get('distance_meters'),r.get('duration_seconds')
    require(valid_number(meters,0,MAX_ROUTE) and meters>0 and c['min_distance_m']<=meters<=c['max_distance_m'] and valid_number(seconds,0,c['max_duration_s']) and seconds>0,'Route outside reviewed limits')
    geom=r.get('geometry',{});points=geom.get('coordinates')
    require(geom.get('type')=='LineString' and isinstance(points,list) and 2<=len(points)<=MAX_POINTS,'Invalid route geometry')
    for p in points:require(isinstance(p,list) and len(p)==2 and valid_number(p[0],-180,180) and valid_number(p[1],-90,90),'Invalid route coordinates')
    require(distance(a,points[0][::-1])<=0.05 and distance(b,points[-1][::-1])<=0.05,'Route did not reach reviewed exclusive nodes')
    require(valid_number(r.get('start_snap_meters'),0,0.05) and valid_number(r.get('end_snap_meters'),0,0.05),'Unexpected snapping')
    length=sum(distance(p[::-1],q[::-1]) for p,q in zip(points,points[1:]))
    require(length<=meters+max(0.01,len(points)*0.001),'Geometry longer than road distance')
    return {'distance_meters':meters,'duration_seconds':seconds,'geometry_points':len(points),'expanded_states':r.get('expanded_states')}


def audit(cfg,timeout=900):
    validate_config(cfg);require(type(timeout) is int and 1<=timeout<=3600,'Audit timeout 1..3600 seconds')
    deadline=time.monotonic()+timeout;snapshot=cfg['snapshot'];packs=[];stamps={};hashes={};identities=set();pairs=[];results=[]
    for row in cfg['packages']:
        path=Path(row['path']).absolute();before=stamp(path);require(before[:2] not in identities,'Duplicate physical map file');identities.add(before[:2]);stamps[path]=before
        require(digest(path,deadline)==row['sha256'],'Package SHA-256 mismatch: '+row['region']);hashes[path]=row['sha256'];packs.append((row['region'],path,snapshot))
    with contextlib.ExitStack() as stack:
        dbs={rid:stack.enter_context(contextlib.closing(open_map(path,deadline))) for rid,path,_ in packs}
        schemas={rid:local(dbs[rid],rid,snapshot) for rid,_,_ in packs};require(len({v[0] for v in schemas.values()})==1,'Mixed graph schemas');schema=next(iter(schemas.values()))[0]
        if schema==sequence_bundle.UNIFIED_SCHEMA:
            groups=[(snapshot,[(rid,p) for rid,p,_ in packs],list(dbs.values()))]
            declared,missing=timed_bundle.selection(groups);require(not missing,'Incomplete v5 graph set')
            at=datetime.fromisoformat(cfg['cases'][0]['departure'])
            require(sequence_bundle.load(groups) is not None and timed_bundle.load(groups,at) is not None,'Missing global v5 rules')
        for i,(a,_,_) in enumerate(packs):
            for b,path,_ in packs[i+1:]:pairs.append(seam(dbs[a],path,a,b,schema==sequence_bundle.UNIFIED_SCHEMA))
        verify_static_arcs(dbs,deadline)
        if schema==sequence_bundle.UNIFIED_SCHEMA:
            # Canonical payloads were parsed above. Check every declared directed arc
            # exists in the complete set; a matching digest alone is insufficient.
            meta=next(iter(schemas.values()))[1]
            for key in ('vexa_sequence_payload','vexa_timed_payload'):
                for line in meta[key].split('\n')[3:]:
                    nodes=list(map(int,line.split(':')[1].split(',')))
                    for x,y in zip(nodes,nodes[1:]):
                        require(time.monotonic()<deadline,'Audit time budget exhausted')
                        require(any(d.execute('SELECT 1 FROM vexa_edges WHERE source_id=? AND target_id=? LIMIT 1',(x,y)).fetchone() for d in dbs.values()),'Global rule references absent directed arc')
        reviewed=set()
        for i,c in enumerate(cfg['cases'],1):
            require(time.monotonic()<deadline,'Audit time budget exhausted')
            item={'index':i,'regions':[c['start']['region'],c['end']['region']], 'ok':False,'reference_checked':False}
            try:
                a,b=endpoint(dbs,c['start']),endpoint(dbs,c['end']);require(distance(a,b)<=MAX_DIRECT,'Direct distance exceeds 10 000 km')
                departure=datetime.fromisoformat(c['departure']);limit=min(deadline,time.monotonic()+15)
                r=route(packs,a,b,limit,departure=departure);item.update(validate_result(r,a,b,c,dbs))
                if c['compare_reference']:
                    ref=route(packs,a,b,min(deadline,time.monotonic()+15),departure=departure,use_landmarks=False,use_cells=False,use_shortcuts=False,use_cell_paths=False,use_boundary=False,use_multilevel=False,use_unified_chains=False)
                    validate_result(ref,a,b,c,dbs)
                    require(math.isclose(r['duration_seconds'],ref['duration_seconds'],rel_tol=0,abs_tol=0.001),'Accelerated/reference travel time mismatch')
                    # Equal-cost alternatives may legitimately have different lengths.
                    item['reference_checked']=True
                item['ok']=True;reviewed.update(item['regions'])
            except (ValueError,RuntimeError,sqlite3.Error,OSError,KeyError,TypeError,OverflowError) as exc:item['error']=str(exc)
            results.append(item)
    for path,before in stamps.items():require(stamp(path)==before,'Map changed during audit')
    require(time.monotonic()<deadline,'Audit time budget exhausted')
    return {'schema':SCHEMA,'scope':cfg['scope'],'snapshot':snapshot,'graph_schema':schema,'packages':[{'region':rid,'sha256':hashes[p]} for rid,p,_ in packs],'pairs':pairs,'cases':results,'reviewed_endpoint_regions':sorted(reviewed),'all_selected_districts_have_reviewed_endpoints':reviewed==set(dbs),'ok':all(x['ok'] for x in results) and (cfg['scope']!='national' or reviewed==set(dbs)),'read_only':True,'production_approved':False,'national_routing_certified':False,'coverage_verified':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('config',type=Path);p.add_argument('--timeout',type=int,default=900);a=p.parse_args()
    try:r=audit(load_config(a.config),a.timeout)
    except (ValueError,RuntimeError,OSError,sqlite3.Error,TypeError,KeyError,OverflowError,RecursionError) as exc:r={'schema':SCHEMA,'ok':False,'errors':[str(exc)],'production_approved':False,'national_routing_certified':False}
    print(json.dumps(r,ensure_ascii=False,indent=2));raise SystemExit(0 if r['ok'] else 2)

if __name__=='__main__':main()
