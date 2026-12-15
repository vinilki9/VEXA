"""Read exact, bounded precomputed corridor steps from compatible packages."""
import math,re,sqlite3

def enabled(dbs, *, cell_paths=False):
    marker_name, table = ('vexa_cell_path_set', 'vexa_cell_paths') if cell_paths else ('vexa_shortcut_set', 'vexa_shortcuts')
    markers=[]
    for db in dbs:
        meta=dict(db.execute("SELECT name,value FROM metadata WHERE name IN (?, 'vexa_graph_snapshot')",(marker_name,)));m=meta.get(marker_name,'');s=meta.get('vexa_graph_snapshot','')
        if not s or not m.startswith(s+':') or not re.fullmatch('[0-9a-f]{64}:[0-9a-f]{32}',m) or not db.execute("SELECT 1 FROM sqlite_master WHERE name=? AND type='table'",(table,)).fetchone():return False
        markers.append(m)
    return bool(markers and len(set(markers))==1)

def read(dbs,node,first,first_arc,goal,check,distance,*,cell_paths=False):
    if not cell_paths and node%32:return None
    table='vexa_cell_paths' if cell_paths else 'vexa_shortcuts'
    for db in dbs:
        check()
        rows=db.execute(f'SELECT seq,target_id,latitude,longitude,distance_m,duration_s,forced FROM {table} WHERE source_id=? AND first_id=? ORDER BY seq LIMIT 65',(node,first)).fetchall()
        if not 2<=len(rows)<=64:continue
        steps=[];seen={node};forced=rows[0][-1];last=None
        if forced not in (0,1):continue
        for i,(seq,n,y,x,m,s,f) in enumerate(rows):
            check();xy=(y,x)
            if seq!=i or f!=forced or n in seen or not(-90<=y<=90 and -180<=x<=180 and math.isfinite(m) and math.isfinite(s) and m>0 and s>0) or (last is not None and distance(last,xy)>60*s+1e-6):break
            if i==0 and (n!=first or xy!=first_arc[0] or (m,s)!=first_arc[1:]):break
            steps.append((n,xy,m,s));seen.add(n);last=xy
            if n==goal:break
        if len(steps)>=2 and (len(steps)==len(rows) or steps[-1][0]==goal):return bool(forced),steps
    return None
