"""Read complete bounded exit sets. Missing, mismatched or invalid index => ordinary A*."""
import math,re,sqlite3
from cell_overlay import cell

def coarse_cell(lat,lon):
    fine=cell(lat,lon)
    return (fine//1440//4)*360+(fine%1440//4)

def fields(level):
    if level==1:return "vexa_boundary_set","vexa_boundary_pack_count","vexa_boundary_paths",cell
    if level==2:return "vexa_coarse_boundary_set","vexa_coarse_boundary_pack_count","vexa_coarse_boundary_paths",coarse_cell
    raise ValueError("Invalid boundary level")

def enabled(dbs,level=1):
    marker_key,count_key,table,_=fields(level)
    markers=[]
    for db in dbs:
        m=dict(db.execute("SELECT name,value FROM metadata WHERE name IN (?,?,'vexa_graph_snapshot')",(marker_key,count_key)));marker=m.get(marker_key,'');snap=m.get('vexa_graph_snapshot','')
        if not snap or not re.fullmatch('[0-9a-f]{64}:[0-9a-f]{32}',marker) or not marker.startswith(snap+':') or m.get(count_key)!=str(len(dbs)) or not db.execute("SELECT 1 FROM sqlite_master WHERE name=? AND type='table'",(table,)).fetchone():return False
        markers.append(marker)
    return bool(markers and len(set(markers))==1)

def read(dbs,node,source_xy,first,first_arc,goal_xy,check,distance,level=1):
    _,_,table,cell_of=fields(level)
    c=cell_of(*source_xy)
    if cell_of(*goal_xy)==c:return None
    for db in dbs:
        check()
        try:rows=db.execute(f'SELECT path_id,seq,target_id,latitude,longitude,distance_m,duration_s FROM {table} WHERE source_id=? AND first_id=? ORDER BY path_id,seq LIMIT 1025',(node,first)).fetchall()
        except sqlite3.Error:check();return None
        if not rows:continue
        if len(rows)>1024:return None
        paths=[];steps=[];seen={node};last=source_xy
        for pid,seq,n,y,x,m,s in rows:
            check()
            if pid==len(paths)+1 and steps:
                if cell_of(*last)==c:return None
                paths.append(steps);steps=[];seen={node};last=source_xy
            if pid!=len(paths) or pid>=16 or seq!=len(steps) or seq>=64 or n in seen or not(-90<=y<=90 and -180<=x<=180 and math.isfinite(m) and math.isfinite(s) and m>0 and s>0) or distance(last,(y,x))>60*s+1e-6:return None
            if steps and cell_of(*last)!=c:return None
            if not steps and (n!=first or (y,x)!=first_arc[0] or (m,s)!=first_arc[1:]):return None
            steps.append((n,(y,x),m,s));seen.add(n);last=(y,x)
        if len(steps)<2 or cell_of(*last)==c:return None
        paths.append(steps)
        if any(len(p)<2 for p in paths):return None
        return paths
    return None
