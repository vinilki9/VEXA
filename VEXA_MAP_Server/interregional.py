"""Bounded disk-backed routing across explicitly compatible OSM graph packages."""
import contextlib, heapq, math, re, sqlite3, time
from collections import OrderedDict
from cell_overlay import cell, bounds as cell_bounds
import routing_shortcuts as shortcuts
import boundary_paths as boundary
import sequence_bundle
import timed_bundle
from timed_turns import TimedTurns, arrival_ms

MAX_DIRECT = 10_000_000
MAX_ROUTE = 15_000_000
MAX_SPEED = 60.0
MAX_POINTS = 60_000


def distance(a, b):
    p, q = map(math.radians, (a[0], b[0]))
    dlat = q-p; dlon = math.radians(b[1]-a[1])
    return 12742000*math.asin(min(1, math.sqrt(math.sin(dlat/2)**2+math.cos(p)*math.cos(q)*math.sin(dlon/2)**2)))


class _StaticTurnCache:
    """Query-local bounded LRU: never cache time-dependent decisions."""
    def __init__(self, capacity):
        if not 0 <= capacity <= 2048: raise ValueError('static turn cache capacity')
        self.capacity = capacity
        self.entries = OrderedDict()

    def get(self, previous, via, load):
        if previous is None: return frozenset()
        key = (previous, via)
        if key in self.entries:
            self.entries.move_to_end(key)
            return self.entries[key]
        denied = frozenset(load(previous, via))
        if self.capacity and len(denied) <= 16:
            self.entries[key] = denied
            if len(self.entries) > self.capacity: self.entries.popitem(last=False)
        return denied


def route(packs, a, b, deadline, max_states=160_000, on_covered=lambda _:None, use_landmarks=True, use_cells=True, use_shortcuts=True, use_cell_paths=True, use_boundary=True, use_multilevel=True, sequence_turns=None, timed_turns=None, departure=None, use_unified_chains=True, use_static_turn_cache=True):
    """packs: [(region, path, snapshot)]. No joins between different snapshots."""
    requested_landmarks=use_landmarks
    requested_cells=use_cells
    if timed_turns is not None:
        if not isinstance(timed_turns,TimedTurns):raise ValueError('explicit TimedTurns required')
        use_landmarks=use_cells=use_shortcuts=use_cell_paths=use_boundary=use_multilevel=False
        deadline=min(deadline,time.monotonic()+15)
    truncated=False
    if not 1<=max_states<=160_000:raise ValueError('Некорректный лимит состояний')
    if not all(-90<=p[0]<=90 and -180<=p[1]<=180 for p in (a,b)):raise ValueError('Некорректные координаты')
    def check():
        if time.monotonic() >= deadline:
            raise RuntimeError('Лимит времени межрегионального расчёта')
    def same(a,b):
        return all(abs(x-y)<=1e-7 for x,y in zip(a,b))
    def nearest(db, point, spatial):
        lat,lon=point; pad=350/111195*1.01; lp=pad/max(.001,math.cos(math.radians(lat)))
        lo,hi=lon-lp,lon+lp
        ranges=[(-180,hi),(lo+360,180)] if lo< -180 else [(lo,180),(-180,hi-360)] if hi>180 else [(lo,hi)]
        best=None
        for west,east in ranges:
            if spatial:
                sql='SELECT n.node_id,n.latitude,n.longitude FROM vexa_node_rtree r CROSS JOIN vexa_nodes n ON n.node_id=r.node_id WHERE r.min_lat<=? AND r.max_lat>=? AND r.min_lon<=? AND r.max_lon>=? LIMIT 20001'
                args=(lat+pad,lat-pad,east,west)
            else:
                sql='SELECT node_id,latitude,longitude FROM vexa_nodes WHERE latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ? LIMIT 20001';args=(lat-pad,lat+pad,west,east)
            for i,(nid,y,x) in enumerate(db.execute(sql,args)):
                check()
                if i>=20000:raise RuntimeError('Слишком плотная область привязки')
                d=distance(point,(y,x))
                if d<=350 and (best is None or d<best[0]):best=(d,nid,(y,x))
        return best
    if distance(a,b)>MAX_DIRECT:raise RuntimeError('Расстояние превышает 10 000 км')
    groups={}
    for rid,path,snapshot in packs:
        if isinstance(snapshot,str) and re.fullmatch("[0-9a-f]{64}",snapshot):groups.setdefault(snapshot,[]).append((rid,path))
    if timed_turns is not None and (len(groups)!=1 or sum(map(len,groups.values()))!=len(packs)):
        raise ValueError("Временные правила требуют один согласованный снимок графа")
    with contextlib.ExitStack() as stack:
        candidates=[]; opened_groups=[]
        for snapshot,group in groups.items():
            dbs=[]; starts=[]; ends=[]
            for rid,path in group:
                check(); db=stack.enter_context(contextlib.closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)))
                db.execute('PRAGMA query_only=ON');db.execute('PRAGMA cache_size=-1024')
                db.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000);dbs.append(db)
                spatial=bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='vexa_node_rtree'").fetchone())
                try:
                    if spatial:db.execute('SELECT node_id FROM vexa_node_rtree LIMIT 1').fetchone()
                except sqlite3.OperationalError as err:
                    if 'no such module' not in str(err):raise
                    spatial=False
                if (sn:=nearest(db,a,spatial)) is not None:starts.append(sn)
                if (sn:=nearest(db,b,spatial)) is not None:ends.append(sn)
            opened_groups.append((snapshot,group,dbs))
            if starts and ends:
                start,end=min(starts),min(ends)
                candidates.append((start[0]+end[0],group,dbs,start,end))
        declared,missing_regions=timed_bundle.selection(opened_groups)
        loaded_timed=timed_bundle.load(opened_groups,departure,declared)
        if loaded_timed is not None:
            if timed_turns is not None or sequence_turns is not None or sum(map(len,groups.values()))!=len(packs):raise ValueError('Нельзя подменять правила карты или сокращать набор')
            timed_turns=loaded_timed
            use_landmarks=use_cells=use_shortcuts=use_cell_paths=use_boundary=use_multilevel=False
            deadline=min(deadline,time.monotonic()+15)
            if not candidates:raise RuntimeError('Нет покрытия временным графом')
        bundle=sequence_bundle.load(opened_groups,declared)
        if bundle is not None:
            if sequence_turns is not None:raise ValueError("Нельзя подменять правила карты")
            sequence_turns,unsafe_starts=bundle
            use_landmarks=use_cells=False
            if not candidates:raise RuntimeError("Нет покрытия экспериментальным графом")
        # Only a loaded v5 bundle may opt into its freshly generated relaxed ALT index.
        unified_alt=bool(requested_landmarks and not missing_regions and loaded_timed is not None and bundle is not None)
        if unified_alt:use_landmarks=True
        unified_cells=bool(requested_cells and not missing_regions and loaded_timed is not None and bundle is not None)
        if unified_cells:use_cells=True
        for _,group,dbs,start,end in sorted(candidates,key=lambda x:x[0]):
            if bundle is not None and start[1] in unsafe_starts:raise RuntimeError("Начало внутри сложного ограничения: требуется история движения или онлайн")
            if timed_turns is not None and timed_turns.unsafe_start(start[1]):raise RuntimeError("Начало внутри временного ограничения: требуется история движения")
            on_covered([r for r,_ in group]);origin=(None,start[1],sequence_turns.start(start[1]) if sequence_turns is not None else 0);goal=end[1]
            if timed_turns is not None:origin+=(0,0.)
            arc_cache=OrderedDict()
            landmark_sets=[]
            if use_landmarks:
                for db in dbs:
                    rows=db.execute("SELECT name,value FROM metadata WHERE name IN ('vexa_landmark_set','vexa_unified_landmark_set','vexa_graph_snapshot')").fetchall()
                    meta=dict(rows)
                    if len(meta)!=len(rows):
                        landmark_sets.append(None);continue
                    marker=meta.get('vexa_landmark_set','')
                    if unified_alt and meta.get('vexa_unified_landmark_set')!=marker:marker=''
                    snapshot=meta.get('vexa_graph_snapshot','')
                    landmark_sets.append(marker if re.fullmatch('[0-9a-f]{64}:[0-9a-f]{32}',marker) and marker.startswith(snapshot+':') and snapshot and db.execute("SELECT 1 FROM sqlite_master WHERE name='vexa_landmarks' AND type='table'").fetchone() else None)
            accelerated=bool(landmark_sets and landmark_sets[0] and len(set(landmark_sets))==1)
            def labels(node):
                values={}
                for db in dbs:
                    check()
                    rows=db.execute('SELECT landmark_id,distance_ms FROM vexa_landmarks WHERE node_id=? LIMIT 5',(node,)).fetchall()
                    if len(rows)>4:raise RuntimeError('Повреждён индекс ALT')
                    for ident,value in rows:
                        if not isinstance(value,int) or not 0<=value<=10**15 or (ident in values and values[ident]!=value):raise RuntimeError('Конфликт индекса ALT')
                        values[ident]=value
                if len(values)>4:raise RuntimeError('Повреждён индекс ALT')
                return values
            goal_labels=labels(goal) if accelerated else {}
            overlay=cell_bounds(dbs,cell(*end[2]),min(deadline,time.monotonic()+.75),check,max_cells=min(12000,max_states//4) if unified_cells else 12000,max_edges=min(60000,max_states) if unified_cells else 60000,unified=unified_cells) if use_cells and distance(start[2],end[2])>=50_000 else {}
            scores=OrderedDict()
            def heuristic(node,xy):
                geo=max(distance(xy,end[2])/MAX_SPEED,overlay.get(cell(*xy),0)/1000.0)
                if not goal_labels:return geo
                if node not in scores:
                    values=labels(node)
                    scores[node]=max((abs(value-goal_labels[k])/1000.0 for k,value in values.items() if k in goal_labels),default=0.)
                    if len(scores)>4096:scores.popitem(last=False)
                else:scores.move_to_end(node)
                return max(geo,scores[node])
            # Published graph files must be immutable during a route, as for adjacency caching.
            turn_cache=_StaticTurnCache(min(2048,max_states//4) if use_static_turn_cache and timed_turns is not None and sequence_turns is not None else 0)
            def load_forbidden(prev,node):
                denied=set()
                for db in dbs:
                    check()
                    if prev is not None:
                        rows=db.execute('SELECT to_id FROM vexa_turn_restrictions WHERE from_id=? AND via_id=? LIMIT 513',(prev,node)).fetchall()
                        if len(rows)>512:raise RuntimeError('Слишком много ограничений поворота')
                        denied.update(x[0] for x in rows)
                return denied
            def forbidden(prev,node):
                check()
                return turn_cache.get(prev,node,load_forbidden)
            def outgoing(node,xy_at):
                key=(node,xy_at)
                if key in arc_cache:
                    arcs=arc_cache[key];arc_cache.move_to_end(key)
                else:
                    arcs={}
                    for db in dbs:
                        check(); xy=db.execute('SELECT latitude,longitude FROM vexa_nodes WHERE node_id=?',(node,)).fetchone()
                        if xy is None:continue
                        if not same(xy,xy_at):raise RuntimeError('Конфликт OSM ID')
                        rows=db.execute('SELECT n.node_id,n.latitude,n.longitude,e.distance_m,e.duration_s FROM vexa_edges e JOIN vexa_nodes n ON n.node_id=e.target_id WHERE e.source_id=? LIMIT 513',(node,)).fetchall()
                        if len(rows)>512:raise RuntimeError('Слишком много связей узла')
                        for target,y,x,m,s in rows:
                            v=((y,x),m,s)
                            if target in arcs and (not same(arcs[target][0],v[0]) or arcs[target][1:]!=v[1:]):raise RuntimeError('Конфликт дорожных связей')
                            arcs[target]=v
                    if len(arcs)<=16:
                        arc_cache[key]=arcs
                        if len(arc_cache)>1024:arc_cache.popitem(last=False)
                return arcs
            def valid_arc(source,xy,m,s):
                if not(math.isfinite(m) and math.isfinite(s) and m>0 and s>0 and -90<=xy[0]<=90 and -180<=xy[1]<=180 and distance(source,xy)<=MAX_SPEED*s+1e-6):raise RuntimeError('Несовместимые веса дорожного графа')
            chain_enabled=bool(use_unified_chains and sequence_turns is not None and timed_turns is not None)
            chain_jumps=0
            expanded=0; jumps=0; stored_points=0
            shortcut_enabled=sequence_turns is None and use_shortcuts and shortcuts.enabled(dbs)
            cell_paths_enabled=sequence_turns is None and use_cell_paths and distance(start[2],end[2])>=50_000 and shortcuts.enabled(dbs,cell_paths=True)
            cell_jumps=0; boundary_jumps=0; coarse_jumps=0
            boundary_enabled=sequence_turns is None and use_boundary and len({r for r,_ in group})==len(group) and len({p.resolve() for _,p in group})==len(group) and distance(start[2],end[2])>=50_000 and boundary.enabled(dbs)
            coarse_enabled=sequence_turns is None and use_multilevel and len({r for r,_ in group})==len(group) and len({p.resolve() for _,p in group})==len(group) and distance(start[2],end[2])>=200_000 and boundary.enabled(dbs,level=2)
            records={origin:(0.,0.,start[2],None,())}; q=[(heuristic(start[1],start[2]),0.,0,origin)]; serial=0
            while q:
                check(); _,negative,_,state=heapq.heappop(q); cost=-negative; prev,node,turn_state=state[:3]
                elapsed_ms=state[3] if timed_turns is not None else 0
                current=records[state]
                if cost!=current[0]:continue
                expanded+=1
                if node==goal:
                    if not same(current[2],end[2]):raise RuntimeError('Конфликт конечного OSM ID')
                    if current[1]>MAX_ROUTE:raise RuntimeError('Длина маршрута превышает 15 000 км')
                    points=[]; at=state
                    while at is not None:
                        check(); r=records[at];points.append([r[2][1],r[2][0]]);points.extend([[p[1],p[0]] for p in reversed(r[4])]);at=r[3]
                        if len(points)>MAX_POINTS:raise RuntimeError('Превышен лимит точек маршрута')
                    if len(points)<2:break
                    return dict(geometry=dict(type='LineString',coordinates=points[::-1]),distance_meters=current[1],duration_seconds=cost,routing_engine='vexa_unified_experimental' if timed_turns is not None and sequence_turns is not None else 'vexa_timed_experimental' if timed_turns is not None else 'vexa_interregional_astar',region_id=group[0][0],region_ids=[r for r,_ in group],missing_graph_regions=missing_regions,start_snap_meters=start[0],end_snap_meters=end[0],experimental=True,maneuvers=[],landmark_index=bool(goal_labels),cell_index=bool(overlay),expanded_states=expanded,shortcut_index=shortcut_enabled,shortcut_relaxations=jumps,cell_path_index=cell_paths_enabled,cell_path_relaxations=cell_jumps,boundary_index=boundary_enabled,boundary_relaxations=boundary_jumps,coarse_boundary_index=coarse_enabled,coarse_boundary_relaxations=coarse_jumps,unified_chain_enabled=chain_enabled,unified_chain_relaxations=chain_jumps)
                denied=forbidden(prev,node)
                arcs=outgoing(node,current[2])
                previous_xy=current[4][-1] if current[4] else records[current[3]][2] if current[3] is not None else None
                entry_cell=previous_xy is None or cell(*previous_xy)!=cell(*current[2])
                entry_coarse=previous_xy is None or boundary.coarse_cell(*previous_xy)!=boundary.coarse_cell(*current[2])
                for target,(xy,m,s) in arcs.items():
                    check()
                    if target in denied:continue
                    if timed_turns is not None and not timed_turns.allows(prev,node,target,elapsed_ms):continue
                    valid_arc(current[2],xy,m,s)
                    paths=[[(target,xy,m,s)]]
                    jump=shortcuts.read(dbs,node,target,(xy,m,s),goal,check,distance) if shortcut_enabled and stored_points+64<=max_states else None
                    if jump:
                        forced,steps=jump
                        paths=[steps] if forced else paths+[steps] if len(records)<max_states//2 and len(q)<max_states//2 else paths
                    extra=None
                    if cell_paths_enabled and entry_cell and len(records)<max_states//2 and len(q)<max_states//2 and stored_points+64<=max_states//2:
                        candidate=shortcuts.read(dbs,node,target,(xy,m,s),goal,check,distance,cell_paths=True)
                        if candidate and candidate[1] not in paths:
                            extra=candidate[1]
                            paths=[extra] if candidate[0] else paths+[extra]
                    exits=None; coarse_exits=None
                    if coarse_enabled and entry_coarse and len(records)+16<max_states//2 and len(q)+16<max_states//2 and stored_points+1024<=max_states//2:
                        coarse_exits=boundary.read(dbs,node,current[2],target,(xy,m,s),end[2],check,distance,level=2)
                        if coarse_exits:paths=coarse_exits
                    if not coarse_exits and boundary_enabled and entry_cell and len(records)+16<max_states//2 and len(q)+16<max_states//2 and stored_points+1024<=max_states//2:
                        exits=boundary.read(dbs,node,current[2],target,(xy,m,s),end[2],check,distance)
                        if exits:paths=exits
                    # A unique physical outgoing edge can be compressed only after replaying
                    # every restriction and rounded arrival. No stored index is trusted.
                    if chain_enabled and stored_points+64<=max_states//2:
                        steps=paths[0]; turn=sequence_turns.step(turn_state,target)
                        ms=arrival_ms(elapsed_ms,s); meters=current[1]+m
                        seen={node,target}; before=node; at=target; at_xy=xy
                        while turn is not None and ms is not None and meters<=MAX_ROUTE and at!=goal and len(steps)<64:
                            check(); outgoing_arcs=outgoing(at,at_xy)
                            if len(outgoing_arcs)!=1:break
                            nxt,(nxy,dm,ds)=next(iter(outgoing_arcs.items()))
                            if nxt in seen or nxt in forbidden(before,at) or not timed_turns.allows(before,at,nxt,ms):break
                            valid_arc(at_xy,nxy,dm,ds)
                            nt=sequence_turns.step(turn,nxt); nms=arrival_ms(ms,ds)
                            if nt is None or nms is None or meters+dm>MAX_ROUTE:break
                            steps.append((nxt,nxy,dm,ds));seen.add(nxt)
                            before,at,at_xy,turn,ms,meters=at,nxt,nxy,nt,nms,meters+dm
                    for steps in paths:
                        nc=cost;nm=current[1]
                        for dest,dxy,dm,ds in steps:
                            check();nc+=ds;nm+=dm
                        dest,dxy,_,_=steps[-1];previous=steps[-2][0] if len(steps)>1 else node
                        next_turn=turn_state
                        if sequence_turns is not None:
                            for step in steps:
                                next_turn=sequence_turns.step(next_turn,step[0])
                                if next_turn is None:break
                        if next_turn is None:continue
                        if timed_turns is not None:
                            # Round every edge independently, exactly as uncompressed search.
                            next_ms=elapsed_ms
                            for step in steps:
                                next_ms=arrival_ms(next_ms,step[3])
                                if next_ms is None:break
                            if next_ms is None or nm>MAX_ROUTE:
                                truncated=True;continue
                            nc=next_ms/1000.0
                            nxt=(previous,dest,next_turn,next_ms,nm)
                        else:nxt=(previous,dest,next_turn)
                        if nxt in records and nc>=records[nxt][0]:continue
                        if (nxt not in records and len(records)>=max_states) or len(q)>=max_states*2:raise RuntimeError('Лимит памяти маршрутизатора')
                        via=tuple(a[1] for a in steps[:-1]);stored_points+=len(via)-len(records[nxt][4] if nxt in records else ())
                        records[nxt]=(nc,nm,dxy,state,via);chain_jumps+=int(chain_enabled and len(steps)>1);jumps+=int(len(steps)>1 and not chain_enabled);cell_jumps+=int(steps is extra);boundary_jumps+=int(exits is not None);coarse_jumps+=int(coarse_exits is not None);serial+=1;heapq.heappush(q,(nc+heuristic(dest,dxy),-nc,serial,nxt))
    if truncated:raise RuntimeError("Лимит горизонта или длины временного маршрута")
    return None
