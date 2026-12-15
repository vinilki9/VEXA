"""VEXA MAP Server 1.0 — local pilot. Read-only Builder 2.0 packages."""
import os
import interregional
import timed_bundle
from smart_eta import road_eta
TIMED_SCHEMA=timed_bundle.SCHEMA
UNIFIED_SCHEMA=timed_bundle.UNIFIED_SCHEMA
from sequence_bundle import SCHEMA as SEQUENCE_SCHEMA, load as load_sequences
import argparse, contextlib, datetime, hashlib, heapq, html, json, math, re, sqlite3, threading, time
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, unquote
from vexa_map_server import MapStore
from road_hd import nearby as nearby_hd
from offline_packages import valid_bounds

REGIONS={'central':('central','Центральный'), 'northwestern':('severozapad','Северо-Западный'), 'southern':('yug','Южный'), 'north-caucasus':('severokavkaz','Северо-Кавказский'), 'volga':('volga','Приволжский'), 'ural':('ural','Уральский'), 'siberian':('siberia','Сибирский'), 'far-eastern':('dalnevostok','Дальневосточный'), 'kaliningrad':('kaliningrad','Калининградская область'), 'krym':('krym','Крым')}
DEFAULT=str(Path(__file__).resolve().parent.parent / 'VEXA_MAP')

def dbopen(path):
    db=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2)
    db.execute('PRAGMA query_only=ON'); return db

def tokens(text): return re.findall(r'[^\W_]+',text.casefold().replace('ё','е'))[:32]
def distance(a,b):
    p,q=map(math.radians,(a[0],b[0])); dl=math.radians(b[1]-a[1]); dp=q-p
    return 12742000*math.asin(min(1,math.sqrt(math.sin(dp/2)**2+math.cos(p)*math.cos(q)*math.sin(dl/2)**2)))
def coords(lat,lon):
    if not (-90<=lat<=90 and -180<=lon<=180): raise ValueError('Некорректные координаты')
    return lat,lon

class Pack:
    def __init__(self,rid,path,report=None):
        self.rid=rid; self.path=path; self.stat=path.stat();self.report=report
        if any(Path(str(path)+s).exists() for s in ('-wal','-journal')): raise ValueError('Открытая на запись карта')
        with contextlib.closing(dbopen(path)) as db:
            self.meta=dict(db.execute('SELECT name,value FROM metadata'))
            self.names={x[0] for x in db.execute('SELECT name FROM sqlite_master')}
            if self.meta.get('format')!='pbf' or not db.execute('SELECT 1 FROM tiles LIMIT 1').fetchone(): raise ValueError('Нужна непустая PBF MBTiles')
            tag=self.meta.get('vexa_region_id')
            if tag and tag not in (rid,REGIONS[rid][0]): raise ValueError('Несовместимый регион')
            self.layers={v['id'] for v in json.loads(self.meta.get('json','{}')).get('vector_layers',[]) if isinstance(v,dict) and isinstance(v.get('id'),str)}
            if not self.layers.intersection({'transportation','road'}): raise ValueError('Нет дорожного слоя тайлов')
            self.search={'vexa_places','vexa_terms'}<=self.names
            self.route=self.meta.get('vexa_navigation_schema') in ('v1','v2',SEQUENCE_SCHEMA,TIMED_SCHEMA,UNIFIED_SCHEMA) and {'vexa_nodes','vexa_edges','vexa_turn_restrictions','vexa_nodes_lat_lon_idx','vexa_edges_source_idx'}<=self.names
            self.details={'vexa_detail_features','vexa_detail_cells'}<=self.names
            self.glyphs=False
            if 'vexa_glyphs' in self.names:
                self.glyphs={0,256,1024}<={r[0] for r in db.execute("SELECT range_start FROM vexa_glyphs WHERE fontstack='Noto Sans Regular' AND range_start IN (0,256,1024)")}
        self.minzoom=int(self.meta.get('minzoom',0));self.maxzoom=int(self.meta.get('maxzoom',14))
        if not 0<=self.minzoom<=self.maxzoom<=22: raise ValueError('Неверный zoom')
    def unchanged(self):
        try:
            s=self.path.stat();return s.st_size==self.stat.st_size and s.st_mtime_ns==self.stat.st_mtime_ns
        except OSError:return False
    def manifest(self):
        if self.meta.get("vexa_navigation_schema")in (SEQUENCE_SCHEMA,TIMED_SCHEMA,UNIFIED_SCHEMA) or timed_bundle.marked(self.meta) or not self.report or not self.unchanged():return None
        digest=self.report.get('sha256','')
        if not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest) or self.report.get('size_bytes')!=self.stat.st_size:return None
        return dict(schema='vexa.offline.region.v1',region_id=self.rid,region_name=REGIONS[self.rid][1],data_version=self.path.parent.name,file_name=self.rid+'.mbtiles',size_bytes=self.stat.st_size,sha256=digest,format='pbf',minzoom=self.minzoom,maxzoom=self.maxzoom,attribution=self.meta.get('attribution','© OpenStreetMap contributors'),bounds=valid_bounds(self.meta.get("bounds")),published_at=datetime.datetime.fromtimestamp(self.stat.st_mtime,datetime.timezone.utc).isoformat())

def discover(root):
    packs={}; errors=[]
    for rid,(local,_) in REGIONS.items():
        candidates=[]
        for folder in sorted((root/'builder_output'/local).glob('*'),reverse=True):
            p=folder/(local+'.mbtiles');r=folder/'build_report.json'
            if not p.is_file() or not r.is_file():continue
            try:
                report=json.loads(r.read_text(encoding='utf-8'))
                if report.get('region_id')!=local or report.get('size_bytes')!=p.stat().st_size or not re.fullmatch('[0-9a-f]{64}',str(report.get('sha256',''))):raise ValueError('Отчёт Builder не совпадает')
                candidates.append((p,report))
            except (ValueError,OSError) as e:errors.append(f'{local}: {e}')
        candidates += [(root/'routing'/f'{local}_hd'/f'{local}.mbtiles',None),(root/'routing'/f'{local}_full'/f'{local}.mbtiles',None),(root/'data'/'regions'/f'{local}.mbtiles',None)]
        for p,r in candidates:
            if not p.is_file():continue
            try:
                pack=Pack(rid,p,r);packs[rid]=pack;break
            except (ValueError,OSError,sqlite3.Error,TypeError) as e:errors.append(f'{local}: {e}')
    return packs,errors

def load_routing_set(directory):
    """Explicit local pilot selection. Never auto-select an unaccepted Builder set."""
    from offline_packages import read_manifest, hash_file
    directory=Path(directory).resolve()
    timed_report=directory/'timed_build_report.json'
    if timed_report.is_file():
        report=json.loads(timed_report.read_text(encoding='utf-8'));rows=report.get('packages');snapshot=report.get('snapshot','');packs={}
        if report.get('status')!='experimental_not_accepted' or not isinstance(rows,list) or not 1<=len(rows)<=10 or not re.fullmatch('[a-f0-9]{64}',snapshot):raise ValueError('Некорректный отчёт FIX135')
        schema=report.get('schema',TIMED_SCHEMA)
        if schema not in (TIMED_SCHEMA,UNIFIED_SCHEMA):raise ValueError('Некорректный формат отчёта')
        for row in rows:
            rid=row['region']
            if rid not in REGIONS or rid in packs or row['file_name']!=rid+'.mbtiles':raise ValueError('Некорректный регион FIX135')
            path=directory/row['file_name'];pack=Pack(rid,path)
            if not pack.route or pack.meta.get('vexa_navigation_schema')!=schema or pack.meta.get('vexa_graph_snapshot')!=snapshot or pack.meta.get('vexa_timed_sha256')!=report.get('timed_sha256') or path.stat().st_size!=row['size_bytes'] or hash_file(path)!=row['sha256'] or not pack.unchanged():raise ValueError('Повреждённый пакет FIX135: '+rid)
            packs[rid]=pack
        if {p.name for p in directory.glob('*.mbtiles')}!={p.path.name for p in packs.values()}:raise ValueError('Лишний или отсутствующий пакет')
        with contextlib.ExitStack() as stack:
            dbs=[stack.enter_context(contextlib.closing(dbopen(p.path))) for p in packs.values()]
            groups=[(snapshot,[(p.rid,p.path) for p in packs.values()],dbs)]
            timed_bundle.load(groups)
            if schema==UNIFIED_SCHEMA:
                if any(p.meta.get('vexa_sequence_sha256')!=report.get('sequence_sha256') for p in packs.values()):raise ValueError('Несогласованные последовательности FIX136')
                load_sequences(groups)
        return packs,['FIX135: экспериментальный комплект; публикация скачиваний отключена']
    seq_report=directory/'sequence_build_report.json' 
    if seq_report.is_file():
        report=json.loads(seq_report.read_text(encoding='utf-8'));rows=report.get('packages');snapshot=report.get('snapshot','');packs={}
        if report.get('status')!='experimental_not_accepted' or not isinstance(rows,list) or not 1<=len(rows)<=10 or not re.fullmatch('[a-f0-9]{64}',snapshot):raise ValueError('Некорректный отчёт FIX130')
        for row in rows:
            rid=row['region']
            if rid not in REGIONS or rid in packs or row['file_name']!=rid+'.mbtiles':raise ValueError('Некорректный регион FIX130')
            path=directory/row['file_name'];pack=Pack(rid,path)
            if not pack.route or pack.meta.get('vexa_navigation_schema')!=SEQUENCE_SCHEMA or pack.meta.get('vexa_graph_snapshot')!=snapshot or pack.meta.get('vexa_sequence_sha256')!=report.get('sequence_sha256') or path.stat().st_size!=row['size_bytes'] or hash_file(path)!=row['sha256'] or not pack.unchanged():raise ValueError('Повреждённый пакет FIX130: '+rid)
            packs[rid]=pack
        if {p.name for p in directory.glob('*.mbtiles')}!={p.path.name for p in packs.values()}:raise ValueError('Лишний или отсутствующий пакет')
        with contextlib.ExitStack() as stack:
            dbs=[stack.enter_context(contextlib.closing(dbopen(p.path))) for p in packs.values()]
            load_sequences([(snapshot,[(p.rid,p.path) for p in packs.values()],dbs)])
        return packs,['FIX130: экспериментальный комплект; публикация скачиваний отключена']
    report=json.loads((directory/'routing_build_report.json').read_text(encoding='utf-8'))
    if report.get('status')!='prepared_not_route_accepted':raise ValueError('Неверный отчёт набора FIX127')
    rows=report.get('packages',[]);snapshot=report.get('snapshot','');packs={}
    if not isinstance(rows,list) or not 1<=len(rows)<=8 or not re.fullmatch('[a-f0-9]{64}',snapshot):raise ValueError('Некорректный набор FIX127')
    for row in rows:
        rid=row['region']
        if rid in packs:raise ValueError('Повтор округа')
        m=read_manifest(directory,rid)
        if not m or m['data_version']!=report['version'] or any(m[k]!=row[k] for k in ('sha256','size_bytes')):raise ValueError('Манифест не совпадает с отчётом: '+rid)
        path=directory/m['file_name'];pack=Pack(rid,path,row)
        if not pack.route or pack.meta.get('vexa_graph_snapshot')!=snapshot or hash_file(path)!=m['sha256'] or not pack.unchanged():raise ValueError('Повреждённый или несовместимый пакет: '+rid)
        packs[rid]=pack
    if {p.name for p in directory.glob('*.mbtiles')}!={p.path.name for p in packs.values()}:raise ValueError('Лишний или отсутствующий пакет')
    for key in ('vexa_cell_set','vexa_shortcut_set','vexa_cell_path_set','vexa_boundary_set','vexa_coarse_boundary_set')+ (('vexa_landmark_set',) if report.get('landmarks') else ()):
        values={p.meta.get(key,'') for p in packs.values()}
        if len(values)!=1 or not next(iter(values)).startswith(snapshot+':'):raise ValueError('Несогласованный индекс: '+key)
    if any(p.meta.get(key)!=str(len(packs)) for p in packs.values() for key in ('vexa_boundary_pack_count','vexa_coarse_boundary_pack_count')):raise ValueError('Неполный набор округов')
    return packs,[]

class Store:
    def __init__(self,root,osrm_url="",routing_set=None,*,explicit_packs=None):
        if explicit_packs is not None and routing_set is not None:raise ValueError('Choose one package source')
        self.packs,self.errors=(dict(explicit_packs),[]) if explicit_packs is not None else load_routing_set(routing_set) if routing_set is not None else discover(root);self.route_lock=threading.BoundedSemaphore(1)
        if any(timed_bundle.marked(p.meta) or p.meta.get('vexa_navigation_schema')==SEQUENCE_SCHEMA or any(k.startswith('vexa_sequence_') for k in p.meta) for p in self.packs.values()):
            if routing_set is None or osrm_url:raise ValueError('FIX135 требует изолированный --routing-set без OSRM')
        self.osrm=MapStore(osrm_url=osrm_url) if osrm_url else None
    def active(self):return [p for p in self.packs.values() if p.unchanged()]
    def status(self):
        active=self.active();return dict(service='VEXA MAP Server',version='1.0',map_ready=bool(active),search_ready=any(p.search for p in active),routing_configured=bool(self.osrm) or any(p.route for p in active),package_count=len(active),vector_labels_available=any(p.glyphs for p in active),tile_format='pbf',regions=[dict(region_id=p.rid,search=p.search,route=p.route,details=p.details,lanes='vexa_lane_ways' in p.names,download_ready=p.manifest() is not None,size_bytes=p.stat.st_size) for p in active],warnings=self.errors,experimental_routing=True)
    def tile(self,z,x,y):
        if not 0<=z<=22 or not (0<=x<2**z and 0<=y<2**z):raise ValueError('Неверные координаты тайла')
        for p in self.active():
            if not p.minzoom<=z<=p.maxzoom:continue
            with contextlib.closing(dbopen(p.path)) as db:
                r=db.execute('SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=? LIMIT 1',(z,x,2**z-1-y)).fetchone()
                if r:return r[0]
    def glyph(self,font,start):
        if font!='Noto Sans Regular' or start not in range(0,65536,256):return None
        for p in self.active():
            if 'vexa_glyphs' not in p.names:continue
            with contextlib.closing(dbopen(p.path)) as db:
                r=db.execute('SELECT pbf FROM vexa_glyphs WHERE fontstack=? AND range_start=?',(font,start)).fetchone()
                if r and 0<len(r[0])<=2097152:return r[0]
    def style(self,origin,view=False,night=False):
        active=self.active(); s=MapStore();s.packages=[p.path for p in active];s.vector_only=True;s.vector_layers=set().union(*(p.layers for p in active));s.vector_labels=any(p.glyphs for p in active);s.minzoom=min((p.minzoom for p in active),default=0);s.maxzoom=max((p.maxzoom for p in active),default=14);s.attribution='© OpenStreetMap contributors; дополнительные источники — см. отчёты Builder'
        if not active:return {'version':8,'sources':{},'layers':[{'id':'background','type':'background','paint':{'background-color':'#151D21' if night else '#E1EEDB'}}]}
        st=s.vector_style(origin,view,night=night)
        st['name']='VEXA MAP Online — FIX71'
        return st
    def search(self,query):
        ts=tokens(query); result=[]
        if not ts:return []
        lead=max(ts,key=len); active=[p for p in self.active() if p.search];deadline=time.monotonic()+5
        if not active:raise RuntimeError('Нет адресного индекса')
        for p in active:
            with contextlib.closing(dbopen(p.path)) as db:
                db.set_progress_handler(lambda: int(time.monotonic()>deadline),10000)
                rows=db.execute('SELECT DISTINCT p.name,p.latitude,p.longitude,p.rank FROM vexa_terms t JOIN vexa_places p ON p.place_id=t.place_id WHERE t.term>=? AND t.term<? ORDER BY p.rank DESC LIMIT 250',(lead,lead+'\uffff')).fetchall()
                for n,lat,lon,rank in rows:
                    words=tokens(n)
                    if all(any(w.startswith(t) for w in words) for t in ts):result.append((rank,n,lat,lon,p.rid))
        result.sort(key=lambda a:(-a[0],len(a[1]),a[1]));seen=set();out=[]
        for _,n,lat,lon,rid in result:
            key=(n,round(lat,5),round(lon,5))
            if key not in seen:out.append(dict(name=n,latitude=lat,longitude=lon,region_id=rid));seen.add(key)
            if len(out)>=15:break
        return out
    def details(self,s,w,n,e):
        coords(s,w);coords(n,e)
        if not 0<n-s<=0.12 or not 0<e-w<=0.12:raise ValueError('Слишком большая область (максимум 0.12°)')
        features=[]
        for p in self.active():
            if not p.details:continue
            with contextlib.closing(dbopen(p.path)) as db:
                for (raw,) in db.execute('SELECT f.geojson FROM vexa_detail_features f JOIN (SELECT DISTINCT feature_id FROM vexa_detail_cells WHERE cy BETWEEN ? AND ? AND cx BETWEEN ? AND ? LIMIT 1500) c ON f.id=c.feature_id',(math.floor(s*100),math.floor(n*100),math.floor(w*100),math.floor(e*100))):
                    features.append(json.loads(raw))
                    if len(features)>=1500:return {'type':'FeatureCollection','features':features,'truncated':True}
        return {'type':'FeatureCollection','features':features,'truncated':False}
    def eta(self,a,b,departure=None):
        departure = departure if departure is not None else datetime.datetime.now(datetime.timezone.utc)
        return road_eta(self.route(a,b,departure=departure),a,b,departure,distance)

    def route(self,a,b,departure=None):
        if distance(a,b)>interregional.MAX_DIRECT:raise RuntimeError('Расстояние превышает 10 000 км')
        if not self.route_lock.acquire(blocking=False):raise RuntimeError('Маршрутизатор занят')
        try:
            if self.osrm is not None:
                return self.osrm.route(*a,*b)
            deadline=time.monotonic()+15
            # Never continue on a silently reduced certified snapshot after a package changed on disk.
            if any(p.route and p.meta.get('vexa_graph_namespace')=='osm-node-v1' and not p.unchanged() for p in self.packs.values()):
                raise RuntimeError('Пакет межрегионального графа изменён; проверьте данные и перезапустите MAP Server')
            visible=self.active()
            if any((p.meta.get('vexa_navigation_schema')==SEQUENCE_SCHEMA or 'vexa_sequence_payload' in p.meta or 'vexa_sequence_sha256' in p.meta or timed_bundle.marked(p.meta)) and not p.route for p in visible):raise RuntimeError('Повреждённый экспериментальный граф')
            active=[p for p in visible if p.route]
            eligible=[(p.rid,p.path,p.meta.get('vexa_graph_snapshot')) for p in active if p.meta.get('vexa_navigation_schema') in ('v2',SEQUENCE_SCHEMA,TIMED_SCHEMA,UNIFIED_SCHEMA) and p.meta.get('vexa_graph_namespace')=='osm-node-v1' and re.fullmatch('[0-9a-f]{64}',p.meta.get('vexa_graph_snapshot',''))]
            special=[p for p in active if p.meta.get("vexa_navigation_schema")==SEQUENCE_SCHEMA or "vexa_sequence_payload" in p.meta or "vexa_sequence_sha256" in p.meta or timed_bundle.marked(p.meta)]
            if special and (len(special)!=len(active) or len(eligible)!=len(active)):
                raise RuntimeError("Неполный или смешанный набор экспериментальных карт")
            covered=set()
            try:result=interregional.route(eligible,a,b,deadline,on_covered=covered.update,departure=departure)
            except ValueError as err:
                if special:raise RuntimeError(str(err)) from err
                raise
            if result:return result
            if not special and not covered and distance(a,b)<=200000:
                for p in active:
                    if any(rid==p.rid for rid,_,_ in eligible):continue
                    if time.monotonic()>=deadline:raise RuntimeError('Лимит времени маршрутизации')
                    with contextlib.closing(dbopen(p.path)) as db:
                        db.set_progress_handler(lambda: int(time.monotonic()>deadline),1000)
                        start=nearest(db,a);end=nearest(db,b)
                        if start and end:
                            try:return graph_route(db,start,end,p.rid,deadline)
                            except RuntimeError as err:
                                if str(err)!='Связный путь не найден':raise
            raise RuntimeError('Нет связного графа: для дальних поездок нужны пакеты v2 одного снимка или OSRM')
        finally:self.route_lock.release()

def nearest(db,point):
    lat,lon=point;delta=0.0033;dl=delta/max(.01,math.cos(math.radians(lat)))
    rows=db.execute('SELECT node_id,latitude,longitude FROM vexa_nodes WHERE latitude BETWEEN ? AND ? AND longitude BETWEEN ? AND ? LIMIT 30001',(lat-delta,lat+delta,lon-dl,lon+dl)).fetchall()
    if len(rows)>30000:raise RuntimeError('Слишком плотный участок для пилота')
    if not rows:return None
    r=min(rows,key=lambda row:distance(point,row[1:]));d=distance(point,r[1:]);return (*r,d) if d<=350 else None

def graph_route(db,start,end,rid,deadline):
    # Directed Dijkstra. State includes prior node for explicit forbidden turns.
    source,goal=start[0],end[0];initial=(None,source);best={initial:0.};parents={};q=[(0.,0,initial)];serial=0;finished=None
    while q:
        if time.monotonic()>deadline or len(best)>80000 or len(q)>160000:raise RuntimeError('Лимит пилотного маршрутизатора; используйте офлайн или внешний навигатор')
        cost,_,state=heapq.heappop(q)
        if cost!=best.get(state):continue
        prev,node=state
        if node==goal:finished=state;break
        denied=set()
        if prev is not None:denied={r[0] for r in db.execute('SELECT to_id FROM vexa_turn_restrictions WHERE from_id=? AND via_id=?',(prev,node))}
        for dest,m,sec in db.execute('SELECT target_id,distance_m,duration_s FROM vexa_edges WHERE source_id=?',(node,)):
            if time.monotonic()>deadline:raise RuntimeError('Лимит времени маршрутизации')
            if dest in denied or not (math.isfinite(m) and math.isfinite(sec) and m>0 and sec>0):continue
            nxt=(node,dest);nc=cost+sec
            if nc<best.get(nxt,float('inf')):
                if (nxt not in best and len(best)>=80000) or len(q)>=160000:raise RuntimeError('Лимит памяти маршрутизатора')
                serial+=1;best[nxt]=nc;parents[nxt]=(state,m);heapq.heappush(q,(nc,serial,nxt))
    if finished is None:raise RuntimeError('Связный путь не найден')
    state=finished;nodes=[state[1]];meters=0
    while state!=initial:
        if time.monotonic()>deadline or len(nodes)>=20000:raise RuntimeError('Лимит восстановления маршрута')
        state,m=parents[state];nodes.append(state[1]);meters+=m
    if len(nodes)<2:raise RuntimeError('Точки относятся к одному дорожному узлу')
    if meters>interregional.MAX_ROUTE:raise RuntimeError('Длина маршрута превышает 15 000 км')
    points=[]
    for node in reversed(nodes):
        if time.monotonic()>deadline:raise RuntimeError('Лимит времени маршрутизации')
        row=db.execute('SELECT longitude,latitude FROM vexa_nodes WHERE node_id=?',(node,)).fetchone()
        if not row:raise RuntimeError('Повреждён дорожный граф')
        points.append(list(row))
    return dict(geometry={'type':'LineString','coordinates':points},distance_meters=meters,duration_seconds=best[finished],routing_engine='vexa_graph_pilot',region_id=rid,start_snap_meters=start[3],end_snap_meters=end[3],experimental=True,maneuvers=[])

class HTTPServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
    def __init__(self,*a,**kw):self.slots=threading.BoundedSemaphore(12);super().__init__(*a,**kw)
    def process_request(self,request,client_address):
        if not self.slots.acquire(False):
            try:request.sendall(b'HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n')
            finally:self.shutdown_request(request)
            return
        try:super().process_request(request,client_address)
        except BaseException:self.slots.release();raise
    def process_request_thread(self,*a):
        try:super().process_request_thread(*a)
        finally:self.slots.release()
    def get_request(self):
        s,a=super().get_request();s.settimeout(30);return s,a

def handler(store,allow_download=False,public_base=''):
    download_slots=threading.BoundedSemaphore(2)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,fmt,*args):pass # no coordinates / address queries in logs
        def send(self,data,mime='application/json; charset=utf-8',code=200,headers=None):
            self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
            for k,v in (headers or {}).items():self.send_header(k,v)
            self.end_headers()
            if self.command!='HEAD':self.wfile.write(data)
        def json(self,obj,code=200):self.send(json.dumps(obj,ensure_ascii=False,allow_nan=False).encode(),code=code)
        def proto(self,data):
            if data is None:return self.json({'error':'Данные отсутствуют'},404)
            self.send(data,'application/x-protobuf',headers={'Content-Encoding':'gzip'} if data[:2]==b'\x1f\x8b' else {})
        def do_HEAD(self):self.do_GET()
        def do_GET(self):
            try:self.dispatch()
            except (BrokenPipeError,ConnectionResetError,TimeoutError):pass
            except (ValueError,KeyError,IndexError):self.json({'error':'Некорректный запрос'},400)
            except RuntimeError as e:self.json({'error':str(e)},503)
            except (sqlite3.Error,OSError):self.json({'error':'Ошибка чтения карты или превышен лимит запроса'},503)
        def dispatch(self):
            if len(self.path)>4096:return self.json({'error':'Длинный запрос'},414)
            u=urlsplit(self.path);path=u.path;prefix='/maps' if path=='/maps' or path.startswith('/maps/') else '';path=path[len(prefix):] or '/';q=parse_qs(u.query,max_num_fields=16)
            host=self.headers.get('Host','127.0.0.1:8090');host=host if re.fullmatch(r'[A-Za-z0-9.:-]+',host) else '127.0.0.1:8090';origin=public_base or 'http://'+host+prefix
            def val(k):return q[k][0]
            if path=='/v1/road-hd':return self.json(nearby_hd([p.path for p in store.active()],float(val('lat')),float(val('lon'))))
            if path=='/health':return self.json(store.status())
            if path=='/':
                status=store.status();rows=''.join(f'<tr><td>{html.escape(REGIONS[r["region_id"]][1])}</td><td>{r["size_bytes"]/1024**3:.2f} ГиБ</td>'+''.join('<td>'+('✓' if r[k] else '—')+'</td>' for k in ('search','route','details','lanes','download_ready'))+'</tr>' for r in status['regions'])
                page='''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>VEXA MAP Server</title><style>body{font:16px system-ui;background:#20262c;color:#e3e6e8;max-width:1000px;margin:36px auto;padding:0 18px}h1,a{color:#16b8ac}small{color:#e89a48}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:10px;border-bottom:1px solid #85552b}section{background:#303a43;padding:20px;border-radius:12px;overflow:auto}</style><h1>VEXA MAP <small>Server 1.0</small></h1><p>Локальная экспериментальная версия · только чтение</p><section><h2>Пакеты карт</h2><table><tr><th>Регион</th><th>Размер</th><th>Поиск</th><th>Граф</th><th>Объекты</th><th>Полосы</th><th>Манифест</th></tr>'''+rows+'''</table><p>После сборки нового пакета перезапустите сервер.</p></section><p><a href="'''+prefix+'''/health">Состояние API</a> · <a href="'''+prefix+'''/style.json">Стиль карты</a> · <a href="'''+prefix+'''/v1/offline/catalog">Каталог карт</a></p><p>© OpenStreetMap contributors. Дополнительные источники и лицензии — в отчётах Builder.</p>'''
                return self.send(page.encode(),'text/html; charset=utf-8')
            if path in ('/style.json','/styles/vexa/style.json'):return self.json(store.style(origin,q.get('view')==['3d'],night=q.get('theme')==['night']))
            if path=='/tilejson.json':
                active=store.active()
                if not active:return self.json({'error':'Нет пакетов'},503)
                return self.json(dict(tilejson='3.0.0',name='VEXA MAP',format='pbf',tiles=[origin+'/tiles/{z}/{x}/{y}.pbf'],minzoom=min(p.minzoom for p in active),maxzoom=max(p.maxzoom for p in active),attribution='© OpenStreetMap contributors'))
            m=re.fullmatch(r'/tiles/(\d{1,2})/(\d{1,8})/(\d{1,8})\.pbf',path)
            if m:return self.proto(store.tile(*map(int,m.groups())))
            m=re.fullmatch(r'/glyphs/([^/]{1,100})/(\d{1,5})-(\d{1,5})\.pbf',path)
            if m:
                start,end=int(m[2]),int(m[3]);return self.proto(store.glyph(unquote(m[1]),start)) if end==start+255 else self.json({'error':'Диапазон'},400)
            if path in ('/v1/search','/api/v1/search'):
                text=q.get('q',[''])[0]
                if len(text)>160:raise ValueError()
                return self.json({'results':store.search(text)})
            if path in ('/v1/eta','/api/v1/eta'):return self.json(store.eta(coords(float(val('start_lat')),float(val('start_lon'))),coords(float(val('end_lat')),float(val('end_lon')))))
            if path in ('/v1/route','/api/v1/route'):return self.json(store.route(coords(float(val('start_lat')),float(val('start_lon'))),coords(float(val('end_lat')),float(val('end_lon')))))
            if path=='/v1/details':return self.json(store.details(*[float(val(k)) for k in ('south','west','north','east')]))
            if path=='/v1/offline/catalog':
                rows=[]
                for rid,(_,name) in REGIONS.items():
                    p=store.packs.get(rid);m=p.manifest() if p else None;r=dict(region_id=rid,region_name=name,available=bool(m and allow_download))
                    if m and allow_download:r.update({k:m[k] for k in ('data_version','size_bytes','sha256','format','minzoom','maxzoom','bounds')});r.update(manifest_url=origin+'/v1/offline/regions/'+rid+'/manifest',download_url=origin+'/v1/offline/regions/'+rid+'/download')
                    rows.append(r)
                return self.json({'schema':'vexa.offline.catalog.v1','regions':rows})
            m=re.fullmatch(r'/v1/offline/regions/([a-z-]+)/(manifest|download)',path)
            if m:
                if not allow_download:return self.json({'error':'Скачивание отключено'},403)
                p=store.packs.get(m[1]);manifest=p.manifest() if p else None
                if not manifest:return self.json({'error':'Нет готового пакета Builder'},404)
                if m[2]=='manifest':return self.json(manifest)
                if not download_slots.acquire(False):return self.json({'error':'Лимит одновременных загрузок'},503)
                try:return self.download(p,manifest)
                finally:download_slots.release()
            return self.json({'error':'Не найдено'},404)
        def download(self,p,m):
            size=m['size_bytes'];etag='"'+m['sha256']+'"';first,last=0,size-1;req=self.headers.get('Range','')
            if req and self.headers.get('If-Range') not in (None,etag):req=''
            if req:
                match=re.fullmatch(r'bytes=(\d{0,20})-(\d{0,20})',req)
                if not match or not any(match.groups()):return self.send(b'','application/octet-stream',416,{'Content-Range':f'bytes */{size}'})
                if match[1]:first=int(match[1]);last=min(last,int(match[2])) if match[2] else last
                else:first=max(0,size-int(match[2]))
                if first>=size or last<first:return self.send(b'','application/octet-stream',416,{'Content-Range':f'bytes */{size}'})
            with p.path.open('rb') as f:
                if not p.unchanged():return self.json({'error':'Пакет изменился, перезапустите сервер'},503)
                self.send_response(206 if req else 200);self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Length',str(last-first+1));self.send_header('Accept-Ranges','bytes');self.send_header('ETag',etag);self.send_header('Content-Disposition',f'attachment; filename="{p.rid}.mbtiles"');self.send_header('Cache-Control','no-store')
                if req:self.send_header('Content-Range',f'bytes {first}-{last}/{size}')
                self.end_headers()
                if self.command=='HEAD':return
                f.seek(first);left=last-first+1
                while left:
                    block=f.read(min(1024*1024,left))
                    if not block:break
                    self.wfile.write(block);left-=len(block)
    return Handler

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--root',type=Path,default=Path(DEFAULT));ap.add_argument('--routing-set',type=Path,help='Explicit local pilot FIX127 prepared set (verified SHA256)');ap.add_argument('--host',default='127.0.0.1');ap.add_argument('--port',type=int,default=8090);ap.add_argument('--downloads',action='store_true');ap.add_argument('--public-base',default='');ap.add_argument('--osrm-url',default=os.getenv('VEXA_MAP_OSRM_URL',''));a=ap.parse_args()
    if not a.root.is_dir():ap.error('Не найдена папка VEXA_MAP; укажите --root')
    if a.host not in ('127.0.0.1','localhost','0.0.0.0') and not re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}',a.host):ap.error('Укажите IPv4')
    store=Store(a.root.resolve(),a.osrm_url,a.routing_set);print(json.dumps(store.status(),ensure_ascii=False,indent=2));print(f'VEXA MAP Server 1.0: http://{a.host}:{a.port}/maps/');print('Ctrl+C — остановить. Перезапустите после обновления Builder.')
    if a.host!='127.0.0.1':print('ВНИМАНИЕ: доступ из сети без TLS/авторизации. Только доверенная локальная сеть.')
    with HTTPServer((a.host,a.port),handler(store,a.downloads,a.public_base)) as server:
        try:server.serve_forever()
        except KeyboardInterrupt:pass
if __name__=='__main__':main()
