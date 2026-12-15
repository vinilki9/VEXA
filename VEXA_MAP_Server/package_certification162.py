#!/usr/bin/env python3
"""Prepare reviewed v2 copies, never modify originals or publish maps."""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import sqlite3
from contextlib import closing

import unified_pipeline161 as pipeline
from unified_pipeline161 import planner, regional, interregional, require
sys.path.append(str(pipeline.BUILDER / 'tools'))
from prepare_interregional import verify_and_mark

SCHEMA = 'vexa.package-certification.v1'
BLOCK = 4*1024*1024


def write_json(path, value):
    with path.open('x', encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.write('\n')


def space(root, plan, extra=0):
    used, _ = planner.inventory(root)
    reserve = plan['reserve_gib'] * planner.GIB
    require(used+extra+reserve <= plan['budget_gib']*planner.GIB and shutil.disk_usage(root).free >= extra+reserve,
            'Insufficient cumulative budget or physical disk reserve for certified copies')
    return used


def copy_verified(source, target, expected, before, root, reserve):
    require(regional.stamp(source)==before, 'Source changed before copy')
    h=hashlib.sha256(); size=0
    with source.open('rb') as src, target.open('xb') as dst:
        while block:=src.read(BLOCK):
            size+=len(block)
            require(size<=before[2] and shutil.disk_usage(root).free>=reserve+len(block),'Copy exceeded source size or disk reserve')
            dst.write(block);h.update(block)
    require(size==before[2] and h.hexdigest()==expected and regional.stamp(source)==before,'Source changed during copy')
    require(planner.fingerprint(target)==expected,'Copy checksum mismatch')


def prepare(root, config_path, *, archive_root=None, confirm=False, regional_timeout=300, national_timeout=900):
    root=planner.safe_root(root)
    require(confirm is True,'Explicit confirmation of common OSM source, profile and complete turn rules required')
    cfgpath=planner.local_path(root,config_path)
    cfg=pipeline.load_config(cfgpath)
    require(cfg['interregional_config'] is not None,'Supply national config bound to original packages')
    paths=[cfgpath,planner.local_path(root,cfg['plan_file']),planner.local_path(root,cfg['interregional_config'])]
    require(all(cfg['quality_cases'].values()),'Supply eight regional case files')
    case_paths={r:planner.local_path(root,p) for r,p in cfg['quality_cases'].items()}
    paths+=list(case_paths.values())
    config_hashes={p:planner.fingerprint(p) for p in paths}
    plan=planner.config(paths[1]); cases={r:regional.load_cases(p) for r,p in case_paths.items()}
    preview=pipeline.run(root,dict(cfg,interregional_config=None),archive_root=archive_root,verify=True,
                         regional_timeout=regional_timeout,national_timeout=national_timeout)
    require(preview['next_action']=='prepare_interregional_review' and len(preview['quality_verified_packages'])==8,
            'Original regional quality gate failed: '+preview['next_action']+'; '+str(preview.get('reason')))
    entries=preview['quality_verified_packages']; national=pipeline.bind_national_config(paths[2],entries)
    require({c[x]['region'] for c in national['cases'] for x in ('start','end')}==set(interregional.DISTRICTS),'Reviewed national routes must cover eight districts')
    snapshot=national['snapshot']; records=[]; stamps={}; receipts={}
    for row,rid,e in zip(plan['regions'],planner.ORDER,entries):
        require(e['region']==planner.REGIONS[rid][2],'Unexpected package order')
        p=Path(e['path']); before=regional.stamp(p)
        require(before[:2] not in {s[:2] for s in stamps.values()},'Duplicate physical source')
        stamps[p]=before
        with closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)) as db:
            meta=dict(db.execute('SELECT name,value FROM metadata'))
            require(meta.get('vexa_graph_snapshot') in (None,snapshot) and meta.get('vexa_graph_namespace') in (None,'osm-node-v1'), 'Refuse to replace an existing incompatible graph marker')
        receipt=p.parent/'build_report.json'; checksum=p.parent/'SHA256.txt'
        receipts.update({receipt:planner.fingerprint(receipt),checksum:planner.fingerprint(checksum)})
        old=planner.read_json(receipt); require(old['sha256']==e['sha256'] and old['size_bytes']==before[2],'Original receipt identity mismatch')
        records.append((rid,p,e,before,old))
    total=sum(s[2] for s in stamps.values())
    # Full copy + conservative journal/temporary allowance; not a hard quota.
    space(root,plan,2*total+planner.GIB)
    stage=Path(tempfile.mkdtemp(prefix='.work_cert162_',dir=root))
    final=root/('reviewed-v2-'+stage.name.removeprefix('.work_cert162_'))
    try:
        copies=[]
        for rid,p,e,before,old in records:
            folder=stage/rid;folder.mkdir();dst=folder/p.name
            copy_verified(p,dst,e['sha256'],before,root,plan['reserve_gib']*planner.GIB);copies.append(dst)
            space(root,plan,total+planner.GIB)
        overlaps=verify_and_mark(copies,snapshot)
        space(root,plan)
        new_entries=[]; history=[]; new_plan=copy.deepcopy(plan); reviews=[]
        for idx,((rid,src,e,before,old),dst) in enumerate(zip(records,copies)):
            meta,counts=planner.audit(dst,rid);require(counts==old['counts'],'Graph/object counts changed during marking')
            require(meta.get('vexa_graph_snapshot')==snapshot and meta.get('vexa_graph_namespace')=='osm-node-v1','Marker missing')
            h=planner.fingerprint(dst);review=regional.audit(dst,e['region'],h,cases[rid],regional_timeout)
            require(review['region']==e['region'] and review['sha256']==h and review['ok'] and review['reviewed_case_groups_present'] and len(review['cases'])==sum(len(cases[rid][k]) for k in pipeline.GROUPS) and all(c['ok'] for c in review['cases']), 'Marked regional quality failed: '+rid)
            reviews.append(review)
            receipt=dict(old,sha256=h,size_bytes=dst.stat().st_size,counts=counts)
            write_json(dst.parent/'build_report.json',receipt)
            (dst.parent/'SHA256.txt').write_text(h+'  '+dst.name+'\n',encoding='ascii')
            new_entries.append(dict(region=e['region'],path=str(dst),sha256=h))
            rel=(final/rid/dst.name).relative_to(root).as_posix()
            new_plan['regions'][idx]['result']=dict(location='workspace',mbtiles=rel)
            history.append(dict(region=e['region'],original_path=str(src),original_sha256=e['sha256'],original_receipt_sha256=receipts[src.parent/'build_report.json'],original_checksum_sha256=receipts[src.parent/'SHA256.txt'],marked_path=rel,marked_sha256=h,original_size_bytes=before[2],marked_size_bytes=dst.stat().st_size))
        review=interregional.audit(dict(national,packages=new_entries),national_timeout)
        require(review['ok'] and review['graph_schema']=='v2' and len(review['pairs'])==28 and review['all_selected_districts_have_reviewed_endpoints'] and len(review['cases'])==len(national['cases']) and all(c['ok'] and c['reference_checked'] for c in review['cases']), 'Marked interregional audit failed')
        require({(p['region'],p['sha256']) for p in review['packages']}=={(p['region'],p['sha256']) for p in new_entries}, 'Marked interregional audit identity mismatch')
        for (_,src,e,before,_),dst,new in zip(records,copies,new_entries):
            require(regional.stamp(src)==before and planner.fingerprint(src)==e['sha256'],'Original changed during preparation')
            require(regional.stamp(dst) and planner.fingerprint(dst)==new['sha256'],'Marked copy changed during preparation')
        for p,h in (config_hashes|receipts).items():require(planner.fingerprint(p)==h,'Control file or original receipt changed during preparation')
        # Portable relative references for FIX160; FIX161 paths relative to root.
        new_national=dict(national,packages=[dict(e,path=f'{rid}/{dst.name}') for e,(rid,*_),dst in zip(new_entries,records,copies)])
        write_json(stage/'national.json',new_national);write_json(stage/'plan.json',new_plan)
        new_cfg=dict(cfg,plan_file=(final/'plan.json').relative_to(root).as_posix(),interregional_config=(final/'national.json').relative_to(root).as_posix())
        write_json(stage/'pipeline.json',new_cfg)
        report=dict(schema=SCHEMA, status='prepared_for_manual_review',snapshot=snapshot, source_confirmed_by_operator=True,
                    source_snapshot_label=plan['snapshot_label'],control_file_sha256={str(p.relative_to(root)):h for p,h in config_hashes.items()},
                    packages=history,overlaps=overlaps,regional_reviews=reviews,interregional_review=review,
                    production_approved=False,national_routing_certified=False,coverage_verified=False,hard_disk_quota=False,
                    published=False,copy_source_bytes=total,estimated_extra_bytes=2*total+planner.GIB,output_directory=str(final))
        write_json(stage/'certification_report.json',report)
        space(root,plan)
        require(not final.exists() and not final.is_symlink(),'Output directory already exists')
        stage.rename(final)
        return report
    except pipeline.EXPECTED as exc:
        # Keep failed staging for inspection, not as a ready package.
        # FIX158 detects .work_ folders and blocks subsequent builds.
        raise ValueError(f'{exc}; generated staging retained: {stage.name}') from exc


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',required=True,type=Path);p.add_argument('--config',required=True,help='Pipeline JSON path relative to root')
    p.add_argument('--archive-root',type=Path);p.add_argument('--confirm-common-osm-source-and-turns',action='store_true',required=True)
    p.add_argument('--regional-timeout',type=int,default=300);p.add_argument('--national-timeout',type=int,default=900)
    a=p.parse_args()
    try:r=prepare(a.root,a.config,archive_root=a.archive_root,confirm=a.confirm_common_osm_source_and_turns,regional_timeout=a.regional_timeout,national_timeout=a.national_timeout)
    except pipeline.EXPECTED as exc:
        r={'schema':SCHEMA,'status':'rejected','reason':str(exc),'production_approved':False,'national_routing_certified':False,'published':False}
    print(json.dumps(r,ensure_ascii=False,indent=2));raise SystemExit(0 if r['status']=='prepared_for_manual_review' else 2)


if __name__=='__main__':main()
