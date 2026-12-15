"""FIX130: bounded, explicit resolved-sequence bundle for certified experimental maps.
The digest detects mismatch/corruption, not authenticity. All packages must be present.
"""
import hashlib,re
from sequence_turns import SequenceTurns

SCHEMA='v3-sequence'
UNIFIED_SCHEMA='v5-unified'
MAX_BYTES=1048576
ALIASES={'severozapad':'northwestern','yug':'southern','severokavkaz':'north-caucasus','siberia':'siberian','dalnevostok':'far-eastern'}
REGIONS=set('central northwestern southern north-caucasus volga ural siberian far-eastern kaliningrad krym'.split())
def region_id(r):return ALIASES.get(r,r)
def encode(snapshot,regions,rules):
    return '\n'.join(['vexa-sequence-1',snapshot,','.join(sorted(regions))]+sorted(set(kind+':'+','.join(map(str,path)) for kind,path in rules)))

def parse(payload,digest,snapshot,regions):
    if not isinstance(payload,str) or len(payload)>MAX_BYTES or not payload.isascii() or hashlib.sha256(payload.encode('ascii')).hexdigest()!=digest:raise ValueError('Некорректная контрольная сумма последовательностей')
    lines=payload.split('\n')
    if not 4<=len(lines)<=1027 or lines[:3]!=['vexa-sequence-1',snapshot,','.join(sorted(regions))] or not re.fullmatch('[a-f0-9]{64}',snapshot) or not regions or not set(regions)<=REGIONS or len(set(regions))!=len(regions):raise ValueError('Неполный или несовместимый набор последовательностей')
    rules=[]
    for line in lines[3:]:
        kind,sep,raw=line.partition(':');parts=raw.split(',')
        if not sep or kind not in ('no','only') or not 4<=len(parts)<=64 or any(not re.fullmatch('[1-9][0-9]{0,18}',n) for n in parts):raise ValueError('Некорректное правило последовательности')
        path=list(map(int,parts))
        if any(n>=2**63 for n in path) or len(set(path))!=len(path):raise ValueError('Некорректный путь последовательности')
        rules.append((kind,path))
    if encode(snapshot,regions,rules)!=payload:raise ValueError('Неканонический набор последовательностей')
    return SequenceTurns(rules),{n for _,path in rules for n in path[1:-1]}

def metadata(db):
    rows=db.execute("SELECT name,length(value),CASE WHEN length(value)<=1048576 THEN value ELSE NULL END FROM metadata WHERE name IN ('vexa_navigation_schema','vexa_sequence_payload','vexa_sequence_sha256')").fetchall()
    result={}
    for key,size,value in rows:
        if key in result or value is None or size>MAX_BYTES:raise ValueError('Повреждённые метаданные последовательностей')
        result[key]=value
    return result

def load(groups, declared_regions=None):
    """groups: [(snapshot, [(region, path)], [db])]. No partial/legacy fallback."""
    seen=[]
    for snapshot,group,dbs in groups:
        for (rid,_),db in zip(group,dbs):
            m=metadata(db);seen.append((snapshot,region_id(rid),m))
    marked=[x for x in seen if x[2].get('vexa_navigation_schema') in (SCHEMA,UNIFIED_SCHEMA) or any(k.startswith('vexa_sequence_') for k in x[2])]
    if not marked:return None
    if len(marked)!=len(seen) or len({x[0] for x in seen})!=1:raise ValueError('Не смешивайте экспериментальные и обычные графы')
    first=seen[0][2];payload=first.get('vexa_sequence_payload');digest=first.get('vexa_sequence_sha256')
    schema=first.get('vexa_navigation_schema')
    if schema not in (SCHEMA,UNIFIED_SCHEMA) or any(m.get('vexa_navigation_schema')!=schema or m.get('vexa_sequence_payload')!=payload or m.get('vexa_sequence_sha256')!=digest for _,_,m in seen):raise ValueError('Несогласованный набор последовательностей')
    return parse(payload,digest,seen[0][0],declared_regions if declared_regions is not None else [rid for _,rid,_ in seen])
