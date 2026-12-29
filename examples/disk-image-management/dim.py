#!/usr/bin/env python3
"""Partition-image-only orchestration. Never accepts physical block devices."""
import argparse, hashlib, os, stat, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def run(*args):
    if str(args[0]).startswith("partclone."):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([*map(str,args),"-L",str(Path(d)/"partclone.log")],check=True)
    else: subprocess.run([str(x) for x in args],check=True)
def image(p):
    p=Path(p).resolve(strict=True)
    if not stat.S_ISREG(p.stat().st_mode): raise ValueError('regular image files only')
    return p
def new(p):
    p=Path(p).absolute()
    if p.exists() or p.is_symlink(): raise ValueError('output must not exist')
    return p
def fs(p):
    with p.open('rb') as f: b=f.read(512)
    if b[3:11]==b'EXFAT   ': return 'exfat'
    if b[82:90]==b'FAT32   ': return 'fat32'
    raise ValueError('only FAT32/exFAT partition images supported')
def check(p): run('fsck.exfat' if fs(p)=='exfat' else 'fsck.fat','-n',p)
def cli(*args):
    env=dict(os.environ,PYTHONPATH=str(ROOT))
    subprocess.run([sys.executable,'-c','from FATtools.scripts.main import main; main()',*map(str,args)],env=env,check=True)
def manifest(p):
    with tempfile.TemporaryDirectory() as d:
        cli('cp',str(p)+'/*',d)
        return {str(x.relative_to(d)):hashlib.file_digest(x.open('rb'),'sha256').hexdigest() for x in Path(d).rglob('*') if x.is_file()}
def main():
    a=argparse.ArgumentParser(description=__doc__); a.add_argument('action',choices=['inspect','dump','restore','rebuild','deploy','verify']); a.add_argument('source'); a.add_argument('target',nargs='?'); v=a.parse_args(); s=image(v.source)
    if v.action=='inspect': print(fs(s),s.stat().st_size); check(s); return
    if not v.target: a.error('target required')
    if v.action=='verify':
        t=image(v.target); check(s); check(t)
        if manifest(s)!=manifest(t): raise ValueError('file manifests differ')
        print('File content manifests identical'); return
    t=new(v.target)
    if v.action=='restore': run('partclone.chkimg','-s',s); run('partclone.restore','-W','-s',s,'-o',t); check(t); return
    check(s); kind=fs(s)
    if v.action=='dump': run('partclone.'+kind,'-c','-s',s,'-o',t); run('partclone.chkimg','-s',t); return
    if v.action=='rebuild':
        with t.open('xb') as f: f.truncate(s.stat().st_size)
        run(*(['mkfs.exfat',t] if kind=='exfat' else ['mkfs.fat','-F','32',t])); cli('cp',str(s)+'/*',t); check(t)
        if manifest(s)!=manifest(t): raise ValueError('rebuild content mismatch')
    elif v.action=='deploy':
        with t.open('xb') as f: f.truncate(s.stat().st_size)
        run('partclone.'+kind,'-b','-s',s,'-O',t); check(t)
        if manifest(s)!=manifest(t): raise ValueError('deploy content mismatch')
if __name__=='__main__': main()
