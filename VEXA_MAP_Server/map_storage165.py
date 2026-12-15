"""Read-only package sources and verified local staging; no live activation or upload."""
from __future__ import annotations
import argparse
from contextlib import contextmanager, closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tempfile
from urllib.parse import urlsplit

import map_versions163 as versions
from offline_packages import REGIONS, publish_region, experimental_graph
from deployment147 import DeploymentStore
from server import REGIONS as GRAPH_REGIONS

planner = versions.planner
require = versions.require
SCHEMA = 'vexa.map-storage.v1'
CHUNK = 4 * 1024 * 1024
RESERVE = 10 * planner.GIB
MAX_BYTES = 240 * planner.GIB


def descriptor(data):
    require(isinstance(data, dict) and set(data) == {'schema','version','snapshot','regions'} and data['schema']==SCHEMA, 'Invalid descriptor')
    versions.label(data['version'])
    require(isinstance(data['snapshot'],str) and planner.SHA.fullmatch(data['snapshot']), 'Invalid snapshot')
    rows=data['regions']; require(isinstance(rows,dict) and set(rows)==set(REGIONS), 'Eight districts required')
    for row in rows.values():
        require(isinstance(row,dict) and set(row)=={'size_bytes','sha256'}, 'Invalid package fields')
        require(type(row['size_bytes']) is int and 0<row['size_bytes']<=MAX_BYTES and isinstance(row['sha256'],str) and planner.SHA.fullmatch(row['sha256']), 'Invalid package identity')
    require(sum(r['size_bytes'] for r in rows.values())<=MAX_BYTES, 'Set exceeds storage limit')
    return data


def encode(data):
    return (json.dumps(descriptor(data),sort_keys=True,ensure_ascii=False,indent=2)+'\n').encode('utf-8')


def pinned(path, digest):
    require(isinstance(digest,str) and planner.SHA.fullmatch(digest), 'Trusted descriptor SHA-256 required')
    with Path(path).open('rb') as f: raw=f.read(65537)
    require(len(raw)<=65536 and hashlib.sha256(raw).hexdigest()==digest,'Descriptor checksum differs')
    return descriptor(json.loads(raw,object_pairs_hook=planner.unique))


def folder(data):
    return 'map-'+data['version']+'-'+data['snapshot']


def key(data,region):
    require(region in REGIONS,'Unknown district')
    return folder(data)+'/'+region+'.mbtiles'


def checked_key(value):
    require(isinstance(value,str) and re.fullmatch(r'map-[A-Za-z0-9][A-Za-z0-9_-]{0,47}-[0-9a-f]{64}/[a-z-]+\.mbtiles',value), 'Invalid object key')
    require(value.split('/')[1][:-8] in REGIONS, 'Unknown district key')
    return value


class LocalSource:
    def __init__(self,root): self.root=planner.safe_root(root)
    @contextmanager
    def open(self,object_key):
        p=planner.local_path(self.root,checked_key(object_key))
        require(stat.S_ISREG(p.lstat().st_mode),'Not a regular source file')
        with p.open('rb') as f: yield f


class RegistrySource:
    def __init__(self,root,paths): self.root=root; self.paths=paths
    @contextmanager
    def open(self,object_key):
        p=versions.file_path(self.root,self.paths[checked_key(object_key)])
        before=versions.regional.stamp(p)
        with p.open('rb') as f: yield f
        require(versions.regional.stamp(p)==before,'Source map changed')


def from_registry(root,version):
    root=planner.safe_root(root); versions.label(version)
    state=versions.read_state(root); require(version in state['versions'],'Version not registered')
    record=state['versions'][version]; versions.verify_record(root,record)
    current,_,entries=versions.inspect_bundle(root,record['bundle']); require(current==record,'Registry changed')
    data=dict(schema=SCHEMA,version=version,snapshot=record['snapshot'],regions={})
    paths={}
    for row in entries:
        region=row['region']; p=Path(row['path']); rel=p.relative_to(root).as_posix()
        require(region in REGIONS and region not in data['regions'],'Invalid district')
        data['regions'][region]={'size_bytes':p.stat().st_size,'sha256':record['files'][rel]}
        paths[key(data,region)]=rel
    return descriptor(data),RegistrySource(root,paths)


class SftpSource:
    def __init__(self,sftp,prefix=''):
        require(isinstance(prefix,str) and (not prefix or re.fullmatch(r'(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+',prefix)), 'Use a relative SFTP prefix')
        self.sftp=sftp; self.prefix=prefix
    @contextmanager
    def open(self,object_key):
        path='/'.join(filter(None,(self.prefix,checked_key(object_key))))
        with self.sftp.open(path,'rb') as f: yield f


class S3Source:
    def __init__(self,client,bucket,prefix=''):
        require(isinstance(bucket,str) and re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]',bucket),'Invalid bucket')
        require(isinstance(prefix,str) and (not prefix or re.fullmatch(r'(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+',prefix)), 'Invalid S3 prefix')
        self.client=client;self.bucket=bucket;self.prefix=prefix
    @contextmanager
    def open(self,object_key):
        obj=self.client.get_object(Bucket=self.bucket,Key='/'.join(filter(None,(self.prefix,checked_key(object_key)))))
        with closing(obj['Body']) as f: yield f


@contextmanager
def connect(args):
    if args.source=='local':
        require(args.source_root,'Local source root required')
        yield LocalSource(args.source_root); return
    if args.source=='sftp':
        import paramiko  # optional, operator-installed only
        require(args.host and args.user and args.known_hosts,'SFTP host, user and known_hosts required')
        require(1<=args.port<=65535,'Invalid port')
        with paramiko.SSHClient() as client:
            client.load_host_keys(args.known_hosts)
            client.set_missing_host_key_policy(paramiko.RejectPolicy())
            client.connect(args.host,port=args.port,username=args.user,key_filename=args.key_file,allow_agent=True,look_for_keys=True,timeout=10,banner_timeout=10,auth_timeout=15)
            with client.open_sftp() as sftp:
                sftp.get_channel().settimeout(30)
                yield SftpSource(sftp,args.prefix)
        return
    import boto3
    from botocore.config import Config
    if args.endpoint:
        u=urlsplit(args.endpoint)
        require(u.scheme=='https' and u.hostname and not u.username and not u.password and not u.query and not u.fragment,'S3 endpoint must use HTTPS without credentials')
    require(args.bucket,'S3 bucket required')
    client=boto3.client('s3',endpoint_url=args.endpoint or None,verify=True,config=Config(connect_timeout=10,read_timeout=30,retries={'max_attempts':2},ignore_configured_endpoint_urls=True))
    try: yield S3Source(client,args.bucket,args.prefix)
    finally: client.close()


def check_map(path,region,snapshot):
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        meta=dict(db.execute('SELECT name,value FROM metadata'))
    require(meta.get('format')=='pbf' and meta.get('vexa_region_id') in (region,GRAPH_REGIONS[region][0]) and meta.get('vexa_navigation_schema')=='v2' and meta.get('vexa_graph_snapshot')==snapshot and meta.get('vexa_graph_namespace')=='osm-node-v1' and not experimental_graph(meta),'Wrong district, snapshot or unsupported graph')


def copy_verified(source,data,region,target,cache):
    row=data['regions'][region]; h=hashlib.sha256(); size=0
    with source.open(key(data,region)) as src,target.open('xb') as dst:
        while True:
            block=src.read(CHUNK)
            if not block: break
            require(isinstance(block,bytes) and len(block)<=CHUNK,'Invalid source block')
            size+=len(block);require(size<=row['size_bytes'],'Package larger than descriptor')
            require(shutil.disk_usage(cache).free>=RESERVE+len(block),'Disk reserve reached')
            h.update(block);dst.write(block)
        require(size==row['size_bytes'] and h.hexdigest()==row['sha256'],'Package size or SHA-256 differs: '+region)
        dst.flush();os.fsync(dst.fileno())
    check_map(target,region,data['snapshot'])


def stage(cache,data,source,*,confirm=False):
    require(confirm is True,'Explicit staging confirmation required'); descriptor(data)
    cache=planner.safe_root(cache)
    lock=cache/'.storage165.lock'; lock.mkdir()
    try:
        final=planner.local_path(cache,folder(data));require(not final.exists(),'Target version already exists; no overwrite')
        used,pending=planner.inventory(cache);require(not pending,'Interrupted work requires inspection')
        total=sum(r['size_bytes'] for r in data['regions'].values())
        # Small allowance for eight manifests and the descriptor.
        need=total+1024*1024
        require(used+need+RESERVE<=250*planner.GIB and shutil.disk_usage(cache).free>=need+RESERVE,'Insufficient cumulative budget or disk space')
        temp=Path(tempfile.mkdtemp(prefix='.storage165-',suffix='.pending',dir=cache))
        # On errors the pending folder is kept for operator inspection, never selected.
        for rid in REGIONS:
            p=temp/(rid+'.mbtiles');copy_verified(source,data,rid,p,cache)
            manifest=publish_region(temp,rid,data['version'])
            require(manifest['sha256']==data['regions'][rid]['sha256'],'Changed during manifest creation')
        # Validate the ordinary service can open the complete set; no network or activation.
        store=DeploymentStore(str(temp))
        require(len(store.packages)==8 and len(store.graph.packs)==8 and all(p.route for p in store.graph.packs.values()),'Incomplete serving graph')
        del store
        for rid,row in data['regions'].items():
            require(planner.fingerprint(temp/(rid+'.mbtiles'))==row['sha256'],'Staged map changed')
        (temp/'storage_descriptor.json').write_bytes(encode(data))
        require(not final.exists(),'Target appeared during staging')
        temp.rename(final)
        return dict(directory=str(final),descriptor_sha256=hashlib.sha256(encode(data)).hexdigest(),regions=8,production_approved=False,published=False,runtime_switched=False)
    finally: lock.rmdir()


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    for action in ('describe','export'):
        a=sub.add_parser(action);a.add_argument('--root',required=True);a.add_argument('--version',required=True)
        if action=='export':a.add_argument('--cache',required=True);a.add_argument('--confirm-staging',action='store_true',required=True)
    a=sub.add_parser('fetch');a.add_argument('--descriptor',required=True);a.add_argument('--descriptor-sha256',required=True);a.add_argument('--cache',required=True);a.add_argument('--confirm-staging',action='store_true',required=True)
    a.add_argument('--source',choices=('local','sftp','s3'),required=True);a.add_argument('--source-root');a.add_argument('--prefix',default='');a.add_argument('--host');a.add_argument('--port',type=int,default=22);a.add_argument('--user');a.add_argument('--known-hosts');a.add_argument('--key-file');a.add_argument('--bucket');a.add_argument('--endpoint')
    args=p.parse_args()
    try:
        if args.action in ('describe','export'):
            data,source=from_registry(args.root,args.version)
            if args.action=='describe': print(encode(data).decode('utf-8'),end='');return
            report=stage(args.cache,data,source,confirm=args.confirm_staging)
        else:
            data=pinned(args.descriptor,args.descriptor_sha256)
            with connect(args) as source: report=stage(args.cache,data,source,confirm=args.confirm_staging)
        print(json.dumps(report,ensure_ascii=False,indent=2))
    except Exception as exc:
        # Do not expose SDK request URLs, headers or credentials in logs.
        p.exit(2,'Storage preparation rejected ('+type(exc).__name__+'); inspect local configuration and pending directory.\n')

if __name__=='__main__':main()
