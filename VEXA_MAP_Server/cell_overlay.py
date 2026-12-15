"""Bounded reverse search on a directed relaxed cell overlay."""
import heapq,math,re,time,sqlite3
MAX_CELL=720*1440-1

def cell(lat,lon):
    return min(719,max(0,math.floor((lat+90)*4)))*1440+min(1439,max(0,math.floor((lon+180)*4)))

def bounds(dbs,goal,deadline,check,max_cells=12000,max_edges=60000,unified=False):
    try:
        return _bounds(dbs,goal,deadline,check,max_cells,max_edges,unified)
    except sqlite3.DatabaseError:
        check() # cancellation/global timeout must still propagate
        return {}

def _bounds(dbs,goal,deadline,check,max_cells,max_edges,unified):
    if not dbs:return {}
    markers=[]
    for db in dbs:
        check()
        rows=db.execute("SELECT name,value FROM metadata WHERE name IN ('vexa_cell_set','vexa_unified_cell_set','vexa_graph_snapshot')").fetchall()
        meta=dict(rows)
        if len(meta)!=len(rows):return {}
        marker=meta.get('vexa_cell_set','');snap=meta.get('vexa_graph_snapshot','')
        if unified and meta.get('vexa_unified_cell_set')!=marker:return {}
        if not (re.fullmatch('[0-9a-f]{64}:[0-9a-f]{32}',marker) and marker.startswith(snap+':') and db.execute("SELECT 1 FROM sqlite_master WHERE name='vexa_cell_edges' AND type='table'").fetchone()):return {}
        markers.append(marker)
    if len(set(markers))!=1:return {}
    # An incomplete optional search is discarded; preserve time for detailed A*.
    dist={goal:0}; q=[(0,goal)]; visited=0; edges=0
    while q:
        check()
        if time.monotonic()>=deadline:return {}
        d,dst=heapq.heappop(q)
        if dist[dst]!=d:continue
        visited+=1
        if visited>max_cells:return {}
        for db in dbs:
            count=0
            for src,w in db.execute('SELECT src,w_ms FROM vexa_cell_edges WHERE dst=? LIMIT 513',(dst,)):
                check()
                count+=1;edges+=1
                if count>512:return {}
                if edges>max_edges or time.monotonic()>=deadline:return {}
                if not isinstance(src,int) or not 0<=src<=MAX_CELL or not isinstance(w,int) or not 0<=w<=10**12:return {}
                nd=d+w
                if nd<dist.get(src,10**18):
                    dist[src]=nd;heapq.heappush(q,(nd,src))
                    if len(dist)>max_cells or len(q)>max_cells*2:return {}
            if time.monotonic()>=deadline:return {}
    return dist
