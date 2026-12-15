#!/usr/bin/env python3
"""Local v2 package selection registry. Never changes the running server or maps."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import tempfile

import package_certification162 as cert
import unified_pipeline161 as pipeline
from unified_pipeline161 import planner, regional, require

SCHEMA = 'vexa.map-versions.v1'
STATE = 'map_versions163.json'
LOCK = '.map_versions163.lock'
LABEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,47}\Z')
BUNDLE = re.compile(r'reviewed-v2-[A-Za-z0-9_-]{1,80}\Z')
MAX_VERSIONS = 32


def label(value):
    require(isinstance(value, str) and LABEL.fullmatch(value), 'Invalid version label')
    return value


def file_path(root, rel):
    p = planner.local_path(root, rel)
    require(stat.S_ISREG(p.lstat().st_mode), 'Expected regular file: '+rel)
    return p


def hash_files(root, paths):
    result = {}
    for rel in sorted(set(paths)):
        p = file_path(root, rel)
        before = regional.stamp(p) if p.suffix == '.mbtiles' else None
        result[rel] = planner.fingerprint(p)
        if before is not None:
            require(regional.stamp(p) == before, 'Map changed during checksum: '+rel)
    return result


def read_state(root):
    path = planner.local_path(root, STATE)
    if not path.exists():
        return dict(schema=SCHEMA, revision=0, active=None, previous=None, versions={})
    state = planner.read_json(file_path(root, STATE))
    require(isinstance(state, dict) and set(state) == {'schema','revision','active','previous','versions'} and state['schema']==SCHEMA, 'Invalid registry schema')
    versions = state['versions']
    require(isinstance(versions,dict) and len(versions)<=MAX_VERSIONS and type(state['revision']) is int and state['revision']>=0, 'Invalid registry metadata')
    bundles=set(); folded=set()
    for name, row in versions.items():
        label(name); require(name.casefold() not in folded, 'Case-colliding labels'); folded.add(name.casefold())
        require(isinstance(row,dict) and set(row)=={'bundle','snapshot','files'}, 'Invalid version record')
        bundle=row['bundle']; require(isinstance(bundle,str) and BUNDLE.fullmatch(bundle) and bundle.casefold() not in bundles, 'Invalid or duplicate bundle');bundles.add(bundle.casefold())
        require(isinstance(row['snapshot'],str) and planner.SHA.fullmatch(row['snapshot']), 'Invalid snapshot')
        files=row['files']; require(isinstance(files,dict) and 28<=len(files)<=36, 'Invalid version file inventory')
        for p,h in files.items():
            # Validate the stored path lexically. A missing or replaced map in a
            # different version must not prevent recovery to a valid target.
            require(isinstance(p,str) and p and '\\' not in p and ':' not in p
                    and all(x not in ('','.','..') for x in p.split('/'))
                    and not any(ord(c)<32 or ord(c)==127 for c in p), 'Unsafe registered path')
            require(isinstance(h,str) and planner.SHA.fullmatch(h), 'Invalid recorded SHA-256')
        require(all(bundle+'/'+name in files for name in ('pipeline.json','plan.json','national.json','certification_report.json')), 'Missing version control files')
        require(sum(p.endswith('.mbtiles') and p.startswith(bundle+'/') for p in files)==8, 'Expected eight registered maps')
    for key in ('active','previous'):
        value=state[key];require(value is None or isinstance(value,str) and value in versions,'Unknown selected version')
    require(state['previous'] is None or state['active'] is not None and state['active'] != state['previous'], 'Invalid rollback selection')
    return state


@contextmanager
def exclusive(root):
    lock=planner.local_path(root,LOCK)
    try:
        lock.mkdir()
    except FileExistsError:
        raise ValueError('Registry locked; stop other managers and inspect interrupted operation') from None
    try:
        yield
    finally:
        lock.rmdir()


def save(root, state):
    data=(json.dumps(state,ensure_ascii=False,indent=2,allow_nan=False)+'\n').encode('utf-8')
    require(len(data)<=planner.MAX_JSON,'Registry exceeds JSON size limit')
    final=planner.local_path(root,STATE)
    # Same-directory replace: readers see the old or the complete new state.
    fd, name=tempfile.mkstemp(prefix='.map_versions163-',suffix='.pending',dir=root)
    temp=Path(name)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(temp, final)
    finally:
        if temp.exists(): temp.unlink()


def inspect_bundle(root, bundle):
    require(isinstance(bundle,str) and BUNDLE.fullmatch(bundle), 'Use a FIX162 reviewed-v2 directory name')
    require(planner.local_path(root,bundle).is_dir(),'Bundle does not exist')
    report_rel=bundle+'/certification_report.json'; report=planner.read_json(file_path(root,report_rel))
    require(report['schema']==cert.SCHEMA and report['status']=='prepared_for_manual_review' and report['source_confirmed_by_operator'] is True, 'Not a FIX162 reviewed candidate')
    require(all(report.get(k) is False for k in ('production_approved','national_routing_certified','coverage_verified','published')), 'Unexpected certification flags')
    snapshot=report['snapshot']; require(isinstance(snapshot,str) and planner.SHA.fullmatch(snapshot),'Invalid common snapshot')
    cfgpath=bundle+'/pipeline.json'; cfg=pipeline.load_config(file_path(root,cfgpath))
    require(cfg['plan_file']==bundle+'/plan.json' and cfg['interregional_config']==bundle+'/national.json', 'Bundle config points outside reviewed directory')
    plan=planner.config(file_path(root,cfg['plan_file']))
    paths=[report_rel,cfgpath,cfg['plan_file'],cfg['interregional_config']]
    require(all(cfg['quality_cases'].values()),'Missing regional control files')
    paths.extend(cfg['quality_cases'].values())
    entries=[]; physical=set()
    require(isinstance(report['packages'],list) and len(report['packages'])==8,'Expected eight reviewed packages')
    for row,hist in zip(plan['regions'],report['packages']):
        rid=row['id']; region=planner.REGIONS[rid][2]; result=row['result']
        require(isinstance(result,dict) and result['location']=='workspace','Only local reviewed copies are supported')
        rel=result['mbtiles']; p=file_path(root,rel)
        require(p.parent==root/bundle/rid and p.suffix=='.mbtiles','Map outside its reviewed district')
        require(hist['region']==region and hist['marked_path']==rel and hist['marked_size_bytes']==p.stat().st_size,'Reviewed map identity differs')
        h=hist['marked_sha256']; require(isinstance(h,str) and planner.SHA.fullmatch(h),'Invalid map hash')
        stamp=regional.stamp(p); require(stamp[:2] not in physical,'Duplicate physical map'); physical.add(stamp[:2])
        paths.extend([rel,(p.parent/'SHA256.txt').relative_to(root).as_posix(),(p.parent/'build_report.json').relative_to(root).as_posix()])
        entries.append(dict(region=region,path=str(p),sha256=h))
    national=pipeline.bind_national_config(file_path(root,cfg['interregional_config']),entries)
    require(national['snapshot']==snapshot, 'Snapshot differs from FIX162')
    files=hash_files(root,paths)
    require(all(files[Path(e['path']).relative_to(root).as_posix()]==e['sha256'] for e in entries),'Map differs from FIX162 checksum')
    return dict(bundle=bundle,snapshot=snapshot,files=files),cfg,entries


def verify_record(root, record):
    current,_,_=inspect_bundle(root,record['bundle'])
    require(current==record,'Registered files or snapshot changed; select a different verified version')


def register(root, version, bundle, *, regional_timeout=300, national_timeout=900):
    root=planner.safe_root(root); label(version)
    with exclusive(root):
        state=read_state(root)
        require(len(state['versions'])<MAX_VERSIONS,'Registry full; retain old state for manual review')
        require(version.casefold() not in {v.casefold() for v in state['versions']},'Version already exists; use a new label')
        require(not any(row['bundle'].casefold()==str(bundle).casefold() for row in state['versions'].values()),'Bundle already registered')
        record,cfg,entries=inspect_bundle(root,bundle)
        review=pipeline.run(root,cfg,verify=True,regional_timeout=regional_timeout,national_timeout=national_timeout)
        require(review['ready_for_manual_review'] and review['interregional_review']['graph_schema']=='v2','Fresh FIX161 quality gate failed: '+review['next_action'])
        require({(p['region'],p['path'],p['sha256']) for p in review['quality_verified_packages']}=={(p['region'],p['path'],p['sha256']) for p in entries},'Audited package identity mismatch')
        verify_record(root,record)
        state['versions'][version]=record;state['revision']+=1
        save(root,state)
        return state


def select(root, version=None, *, rollback=False, confirm=False):
    root=planner.safe_root(root)
    require(confirm is True,'Explicit confirmation of local selection required')
    with exclusive(root):
        state=read_state(root)
        if rollback:
            require(version is None,'Rollback uses the immediately previous selection')
            version=state['previous'];require(version is not None,'No previous selection')
        label(version);require(version in state['versions'],'Unknown version')
        # Recheck the target before committing; a damaged current selection
        # does not prevent recovery to a still-valid previous version.
        verify_record(root,state['versions'][version])
        if version!=state['active']:
            state['previous'],state['active']=state['active'],version
            state['revision']+=1;save(root,state)
        return state


def output(state, verified_version=None):
    return dict(state, checksums_verified_for=verified_version, production_approved=False,published=False,runtime_switched=False,scope='local_review_selection_only')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',required=True,type=Path)
    sub=p.add_subparsers(dest='action',required=True)
    sub.add_parser('status');r=sub.add_parser('register');r.add_argument('version');r.add_argument('bundle');r.add_argument('--regional-timeout',type=int,default=300);r.add_argument('--national-timeout',type=int,default=900)
    a=sub.add_parser('select');a.add_argument('version');a.add_argument('--confirm-local-selection',action='store_true',required=True)
    a=sub.add_parser('rollback');a.add_argument('--confirm-local-selection',action='store_true',required=True)
    v=sub.add_parser('verify');v.add_argument('version')
    args=p.parse_args()
    try:
        root=planner.safe_root(args.root)
        if args.action=='register': state=register(root,args.version,args.bundle,regional_timeout=args.regional_timeout,national_timeout=args.national_timeout)
        elif args.action=='select': state=select(root,args.version,confirm=args.confirm_local_selection)
        elif args.action=='rollback': state=select(root,rollback=True,confirm=args.confirm_local_selection)
        else:
            state=read_state(root)
            if args.action=='verify':
                require(args.version in state['versions'],'Unknown version');verify_record(root,state['versions'][args.version])
        verified = args.version if args.action in ('register','select','verify') else state['active'] if args.action=='rollback' else None
        print(json.dumps(output(state,verified),ensure_ascii=False,indent=2,allow_nan=False))
    except pipeline.EXPECTED as exc:
        p.exit(2,'Selection rejected: '+str(exc)+'\n')


if __name__=='__main__':main()
