"""Explicit, immutable map export to LOCAL/SFTP/S3; descriptor committed last.
No runtime activation, public ACLs, deletions of map objects, or automatic publishing.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager, closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import uuid

import map_storage165 as storage

require = storage.require
planner = storage.planner
versions = storage.versions
SCHEMA = 'vexa.map-publication-catalog.v1'
CATALOG = 'publication_catalog166.json'
PART = 64 * 1024 * 1024


def marker(data):
    return storage.folder(storage.descriptor(data)) + '/storage_descriptor.json'


def blocks(src, row, chunk=storage.CHUNK):
    """Stream exact-size chunks, checking source bytes even if a reader returns short reads."""
    h = hashlib.sha256(); remaining = row['size_bytes']
    while remaining:
        wanted = min(remaining, chunk)
        buf = bytearray()
        while len(buf) < wanted:
            part = src.read(wanted-len(buf))
            require(isinstance(part, bytes) and 0 < len(part) <= wanted-len(buf), 'Truncated or invalid source')
            buf.extend(part)
        remaining -= len(buf); h.update(buf)
        yield bytes(buf)
    require(src.read(1) == b'' and h.hexdigest() == row['sha256'], 'Source size or SHA-256 differs')


def verify_maps(target, data):
    for rid,row in data['regions'].items():
        with target.open(storage.key(data,rid)) as src:
            for _ in blocks(src,row): pass


def digest(data):
    return hashlib.sha256(storage.encode(data)).hexdigest()


class LocalTarget(storage.LocalSource):
    def begin(self, data):
        used,pending = planner.inventory(self.root)
        need = sum(r['size_bytes'] for r in data['regions'].values()) + 1024*1024
        require(not pending, 'Unfinished local work requires review')
        require(used+need+storage.RESERVE <= 250*planner.GIB and shutil.disk_usage(self.root).free >= need+storage.RESERVE, 'Insufficient local publication budget')
        planner.local_path(self.root,storage.folder(data)).mkdir()

    def upload(self,key,src,row):
        p=planner.local_path(self.root,storage.checked_key(key))
        with p.open('xb') as f:
            for b in blocks(src,row):
                require(shutil.disk_usage(self.root).free >= storage.RESERVE+len(b),'Local disk reserve reached')
                f.write(b)
            f.flush();os.fsync(f.fileno())

    def commit(self,data):
        p=planner.local_path(self.root,marker(data))
        temp=p.with_name('.descriptor-'+uuid.uuid4().hex+'.pending')
        with temp.open('xb') as f:
            f.write(storage.encode(data));f.flush();os.fsync(f.fileno())
        # Atomic creation without replacing an existing commit marker (same volume).
        os.link(temp,p)
        temp.unlink()

    def read_commit(self,data):
        p=versions.file_path(self.root,marker(data))
        with p.open('rb') as f:return f.read(65537)


class SftpTarget(storage.SftpSource):
    def path(self,k):return '/'.join(filter(None,(self.prefix,k)))

    def begin(self,data):
        # The configured prefix must already exist and be operator-controlled.
        self.sftp.mkdir(self.path(storage.folder(data)))

    def upload(self,key,src,row):
        with self.sftp.open(self.path(storage.checked_key(key)),'wx') as f:
            for b in blocks(src,row):f.write(b)
            f.flush()

    def commit(self,data):
        final=self.path(marker(data));temp=final+'.'+uuid.uuid4().hex+'.pending'
        with self.sftp.open(temp,'wx') as f:
            f.write(storage.encode(data));f.flush()
        # Standard SFTP rename, NOT posix_rename (which overwrites existing files).
        self.sftp.rename(temp,final)

    def read_commit(self,data):
        with self.sftp.open(self.path(marker(data)),'rb') as f:return f.read(65537)


class S3Target(storage.S3Source):
    def path(self,k):return '/'.join(filter(None,(self.prefix,k)))

    def put_new(self,key,body):
        self.client.put_object(Bucket=self.bucket,Key=self.path(key),Body=body,IfNoneMatch='*')

    def begin(self,data):
        # Durable exclusive claim; an interrupted release is never silently resumed.
        self.put_new(storage.folder(data)+'/_upload_started',digest(data).encode('ascii'))

    def upload(self,key,src,row):
        key=storage.checked_key(key)
        if row['size_bytes']<=PART:
            body=b''.join(blocks(src,row,PART));self.put_new(key,body);return
        args={'Bucket':self.bucket,'Key':self.path(key)}
        upload=self.client.create_multipart_upload(**args)['UploadId']
        parts=[]
        try:
            for n,b in enumerate(blocks(src,row,PART),1):
                require(n<=10000,'Multipart part limit exceeded')
                etag=self.client.upload_part(**args,UploadId=upload,PartNumber=n,Body=b)['ETag']
                parts.append({'PartNumber':n,'ETag':etag})
            # Never retry with unconditional completion on incompatible S3 providers.
            self.client.complete_multipart_upload(**args,UploadId=upload,MultipartUpload={'Parts':parts},IfNoneMatch='*')
        except BaseException:
            try:self.client.abort_multipart_upload(**args,UploadId=upload)
            except Exception:pass
            raise

    def commit(self,data):self.put_new(marker(data),storage.encode(data))

    def read_commit(self,data):
        obj=self.client.get_object(Bucket=self.bucket,Key=self.path(marker(data)))
        with closing(obj['Body']) as f:return f.read(65537)


def target_from_source(source):
    if isinstance(source,storage.LocalSource):return LocalTarget(source.root)
    if isinstance(source,storage.SftpSource):return SftpTarget(source.sftp,source.prefix)
    if isinstance(source,storage.S3Source):return S3Target(source.client,source.bucket,source.prefix)
    raise ValueError('Unsupported publication destination')


def catalog(root, destination):
    versions.label(destination)
    path=planner.local_path(root,CATALOG)
    if not path.exists():return dict(schema=SCHEMA,destination=destination,versions={})
    state=planner.read_json(versions.file_path(root,CATALOG))
    require(isinstance(state,dict) and set(state)=={'schema','destination','versions'} and state['schema']==SCHEMA and state['destination']==destination,'Catalog destination or schema differs')
    rows=state['versions'];require(isinstance(rows,dict) and len(rows)<=32,'Invalid catalog size')
    folded=set()
    for label,row in rows.items():
        versions.label(label);require(label.casefold() not in folded,'Case-colliding catalog labels');folded.add(label.casefold())
        require(isinstance(row,dict) and set(row)=={'descriptor','descriptor_sha256'},'Invalid catalog row')
        d=storage.descriptor(row['descriptor']);require(d['version']==label and digest(d)==row['descriptor_sha256'],'Catalog descriptor mismatch')
    return state


@contextmanager
def catalog_lock(root):
    lock=planner.local_path(root,'.publication166.lock');lock.mkdir()
    try:yield
    finally:lock.rmdir()


def save_catalog(root,state):
    path=planner.local_path(root,CATALOG)
    fd,name=tempfile.mkstemp(prefix='.publication166-',suffix='.pending',dir=root)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write((json.dumps(state,ensure_ascii=False,indent=2,sort_keys=True)+'\n').encode());f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


def publication(registry,version,catalog_root,destination,target,*,confirm=False,adopt=False):
    require(confirm is True,'Explicit publication confirmation required')
    root=planner.safe_root(catalog_root)
    with catalog_lock(root):
        state=catalog(root,destination)
        require(len(state['versions'])<32,'Catalog full')
        versions.label(version)
        require(version.casefold() not in {v.casefold() for v in state['versions']},'Version already cataloged')
        # Only a locally registered FIX162/163 version supplies trusted hashes.
        data,source=storage.from_registry(registry,version)
        if not adopt:
            target.begin(data)
            for rid,row in data['regions'].items():
                k=storage.key(data,rid)
                with source.open(k) as src:target.upload(k,src,row)
            verify_maps(target,data)
            target.commit(data)
        # Adopt is recovery only: exact trusted descriptor and every map re-read.
        require(target.read_commit(data)==storage.encode(data),'Remote descriptor differs from trusted version')
        if adopt:verify_maps(target,data)
        state['versions'][version]={'descriptor':data,'descriptor_sha256':digest(data)}
        save_catalog(root,state)
        return dict(version=version,descriptor_sha256=digest(data),object_prefix=storage.folder(data),regions=8,storage_committed=True,cataloged=True,production_approved=False,runtime_switched=False,public_access_enabled=False)


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    for action in ('publish','adopt','catalog'):
        a=sub.add_parser(action);a.add_argument('--catalog-root',required=True);a.add_argument('--destination',required=True)
        if action=='catalog':continue
        a.add_argument('--root',required=True);a.add_argument('--version',required=True);a.add_argument('--confirm-publication',action='store_true',required=True)
        a.add_argument('--source',choices=('local','sftp','s3'),required=True);a.add_argument('--source-root');a.add_argument('--prefix',default='');a.add_argument('--host');a.add_argument('--port',type=int,default=22);a.add_argument('--user');a.add_argument('--known-hosts');a.add_argument('--key-file');a.add_argument('--bucket');a.add_argument('--endpoint')
    args=p.parse_args()
    try:
        if args.action=='catalog':report=catalog(planner.safe_root(args.catalog_root),args.destination)
        else:
            with storage.connect(args) as s:
                report=publication(args.root,args.version,args.catalog_root,args.destination,target_from_source(s),confirm=args.confirm_publication,adopt=args.action=='adopt')
        print(json.dumps(report,ensure_ascii=False,indent=2))
    except Exception as exc:
        p.exit(2,'Publication rejected ('+type(exc).__name__+'); inspect destination and local catalog before retry.\n')

if __name__=='__main__':main()
