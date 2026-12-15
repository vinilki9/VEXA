"""FIX135: canonical, manually audited weekly turn rules for an isolated v4 pilot."""
import hashlib,re
from datetime import datetime,timezone
from timed_turns import Rule,TimedTurns
from sequence_bundle import region_id,REGIONS,MAX_BYTES,UNIFIED_SCHEMA

SCHEMA='v4-timed'
KEYS=('vexa_timed_payload','vexa_timed_sha256')

def encode(snapshot,regions,rules):
    return '\n'.join(['vexa-timed-1',snapshot,','.join(sorted(regions))]+sorted(set(
        f'{r.kind}:{r.previous},{r.via},{r.target}:{r.zone}:'+','.join(f'{a}-{b}' for a,b in r.intervals) for r in rules)))

def parse(payload,digest,snapshot,regions,departure):
    if not isinstance(payload,str) or len(payload)>MAX_BYTES or not payload.isascii() or hashlib.sha256(payload.encode('ascii')).hexdigest()!=digest:
        raise ValueError('Повреждённые временные правила')
    lines=payload.split('\n')
    if not 4<=len(lines)<=1027 or not re.fullmatch('[a-f0-9]{64}',snapshot) or not regions or len(set(regions))!=len(regions) or not set(regions)<=REGIONS or lines[:3]!=['vexa-timed-1',snapshot,','.join(sorted(regions))]:
        raise ValueError('Неполный комплект временных правил')
    rules=[]
    for line in lines[3:]:
        parts=line.split(':')
        if len(parts)!=4:raise ValueError('Формат временного правила')
        kind,nodes,zone,intervals=parts;ns=nodes.split(',');rs=intervals.split(',')
        if kind not in ('no','only') or len(ns)!=3 or any(not re.fullmatch('[1-9][0-9]{0,18}',n) for n in ns) or not re.fullmatch('[A-Za-z0-9_+/-]{1,128}',zone) or not 1<=len(rs)<=5040 or any(not re.fullmatch('(0|[1-9][0-9]{0,4})-(0|[1-9][0-9]{0,4})',r) for r in rs):
            raise ValueError('Формат временного правила')
        rules.append(Rule(kind,*map(int,ns),zone,tuple(tuple(map(int,r.split('-'))) for r in rs)))
    if encode(snapshot,regions,rules)!=payload:raise ValueError('Неканонические временные правила')
    try:return TimedTurns(departure,rules)
    except (ValueError,KeyError,OverflowError) as err:raise ValueError('Некорректное временное правило') from err

def metadata(db):
    rows=db.execute("SELECT name,CASE WHEN length(value)<=1048576 THEN value ELSE NULL END FROM metadata WHERE name IN ('vexa_navigation_schema','vexa_timed_payload','vexa_timed_sha256','vexa_sequence_payload','vexa_sequence_sha256','vexa_graph_snapshot','vexa_graph_namespace','vexa_region_id','vexa_selective_regions')")
    result={}
    for k,v in rows:
        if k in result or not isinstance(v,str):raise ValueError('Повреждённые метаданные графа')
        result[k]=v
    return result

def marked(m):return m.get('vexa_navigation_schema') in (SCHEMA,UNIFIED_SCHEMA) or any(k in m for k in KEYS)

def selection(groups):
    """Only a freshly certified v5 set may use a proper subset; retain GLOBAL rules."""
    seen=[(s,region_id(rid),metadata(db)) for s,group,dbs in groups for (rid,_),db in zip(group,dbs)]
    if not any('vexa_selective_regions' in m for _,_,m in seen):return None,[]
    first=seen[0][2]; seq=first.get('vexa_sequence_payload','');timed=first.get(KEYS[0],'')
    sd=first.get('vexa_sequence_sha256','');td=first.get(KEYS[1],'')
    marker='v1:'+sd+':'+td
    a=seq.split('\n',3);b=timed.split('\n',3)
    installed=[r for _,r,_ in seen]
    if len(a)!=4 or len(b)!=4 or a[2]!=b[2] or not re.fullmatch('[a-f0-9]{64}',sd) or not re.fullmatch('[a-f0-9]{64}',td):raise ValueError('Несогласованный состав выборочного графа')
    declared=a[2].split(',')
    if declared!=sorted(set(declared)) or not set(declared)<=REGIONS or not installed or len(set(installed))!=len(installed) or not set(installed)<=set(declared):raise ValueError('Несовместимые округа выборочного графа')
    if any(m.get('vexa_navigation_schema')!=UNIFIED_SCHEMA or m.get('vexa_selective_regions')!=marker or m.get('vexa_sequence_payload')!=seq or m.get('vexa_sequence_sha256')!=sd or m.get(KEYS[0])!=timed or m.get(KEYS[1])!=td for _,_,m in seen):raise ValueError('Несогласованный выборочный граф')
    return declared,sorted(set(declared)-set(installed))

def load(groups,departure=None,declared_regions=None):
    seen=[(snapshot,region_id(rid),metadata(db)) for snapshot,group,dbs in groups for (rid,_),db in zip(group,dbs)]
    if not any(marked(m) for _,_,m in seen):return None
    if not seen or len({s for s,_,_ in seen})!=1:raise ValueError('Несогласованный снимок временного графа')
    snapshot=seen[0][0];first=seen[0][2];payload=first.get(KEYS[0]);digest=first.get(KEYS[1])
    schema=first.get('vexa_navigation_schema')
    if schema not in (SCHEMA,UNIFIED_SCHEMA):raise ValueError('Несогласованный формат временного графа')
    for s,r,m in seen:
        if m.get('vexa_navigation_schema')!=schema or m.get('vexa_graph_namespace')!='osm-node-v1' or m.get('vexa_graph_snapshot')!=s or region_id(m.get('vexa_region_id'))!=r or (schema==SCHEMA and any(k.startswith('vexa_sequence_') for k in m)) or (schema==UNIFIED_SCHEMA and not all(k in m for k in ('vexa_sequence_payload','vexa_sequence_sha256'))) or m.get(KEYS[0])!=payload or m.get(KEYS[1])!=digest:
            raise ValueError('Несогласованный комплект временного графа')
    return parse(payload,digest,snapshot,declared_regions if declared_regions is not None else [r for _,r,_ in seen],departure if departure is not None else datetime.now(timezone.utc))
