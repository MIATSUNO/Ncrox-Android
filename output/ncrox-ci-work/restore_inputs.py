#!/usr/bin/env python3
"""Restore only manifest-pinned, regular files from gzip tar bundles or upload parts."""
import argparse, hashlib, json, os, re, shutil, stat, tarfile, tempfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
SCHEMA='ncrox-git-python-ci-inputs-v1'
BUNDLED=('apktool_source_project','git_sources','python_sources','build_tool_inputs')
PART_LIMIT=18*1024*1024
def digest(data): return hashlib.sha256(data).hexdigest()
def safe_rel(s):
    p=PurePosixPath(s)
    if p.is_absolute() or not p.parts or any(x in ('','..','.') for x in p.parts): raise ValueError('unsafe manifest path: '+s)
    return p

@contextmanager
def bundle_archive(bundles,name):
    """Yield a full archive, or safely join contiguous .partNNN upload chunks."""
    archive=bundles/(name+'.tar.gz')
    pieces=sorted(bundles.glob(archive.name+'.part*'))
    if archive.exists():
        if archive.is_symlink() or not stat.S_ISREG(archive.lstat().st_mode): raise ValueError('bundle is not a regular file: '+str(archive))
        if pieces: raise ValueError('both full bundle and split parts found: '+name)
        yield archive
        return
    if not pieces: raise ValueError('missing bundle: '+str(archive))
    numbered=[]
    for p in pieces:
        match=re.fullmatch(re.escape(archive.name)+r'\.part([0-9]{3})',p.name)
        if not match: raise ValueError('invalid bundle part name: '+p.name)
        numbered.append((int(match.group(1)),p))
    numbered.sort()
    if [n for n,_ in numbered]!=list(range(1,len(numbered)+1)): raise ValueError('bundle parts are missing, duplicated or out of sequence: '+name)
    for _,p in numbered:
        if p.is_symlink() or not stat.S_ISREG(p.lstat().st_mode): raise ValueError('bundle part is not a regular file: '+p.name)
        size=p.stat().st_size
        if size<=0 or size>PART_LIMIT: raise ValueError('bundle part size invalid: '+p.name)
    with tempfile.TemporaryDirectory(prefix='ncrox-bundle-') as td:
        assembled=Path(td)/(name+'.tar.gz')
        with assembled.open('wb') as out:
            for _,p in numbered:
                with p.open('rb') as src: shutil.copyfileobj(src,out,1024*1024)
        yield assembled

def restore(manifest_path,bundles,root):
    m=json.loads(manifest_path.read_text())
    if m.get('schema')!=SCHEMA: raise ValueError('unsupported input manifest schema')
    groups=m.get('groups',{})
    if set(groups)!=(set(BUNDLED)|{'runner_script'}): raise ValueError('manifest group set differs from workflow contract')
    all_paths={}
    for name,g in groups.items():
        files=g.get('files',[])
        if len(files)!=g.get('file_count'): raise ValueError(f'{name}: file_count mismatch')
        for item in files:
            rel=item.get('path',''); safe_rel(rel)
            if rel in all_paths: raise ValueError('duplicate manifest path: '+rel)
            if item.get('bytes',-1)<0 or len(item.get('sha256',''))!=64: raise ValueError('invalid size/hash: '+rel)
            all_paths[rel]=item
    root=root.resolve()
    # Ensure the checked-out, reviewed runner exactly matches the manifest pin.
    for item in groups['runner_script']['files']:
        dest=(root/safe_rel(item['path'])).resolve()
        if root not in dest.parents or not dest.is_file(): raise ValueError('runner script missing: '+item['path'])
        b=dest.read_bytes()
        if len(b)!=item['bytes'] or digest(b)!=item['sha256']: raise ValueError('runner script hash/size mismatch')
    for name in BUNDLED:
        expected={x['path']:x for x in groups[name]['files']}
        found={}
        with bundle_archive(bundles,name) as archive:
            with tarfile.open(archive,'r:gz') as tf:
                for member in tf:
                    if member.isdir(): continue
                    if not member.isfile(): raise ValueError('bundle contains non-regular entry: '+member.name)
                    rel=str(safe_rel(member.name))
                    if rel in found: raise ValueError('duplicate archive entry: '+rel)
                    if rel not in expected: raise ValueError(f'{name}: unexpected archive entry: {rel}')
                    spec=expected[rel]
                    if member.size!=spec['bytes']: raise ValueError('archive size mismatch: '+rel)
                    src=tf.extractfile(member)
                    if src is None: raise ValueError('unreadable archive entry: '+rel)
                    data=src.read(spec['bytes']+1)
                    if len(data)!=spec['bytes'] or digest(data)!=spec['sha256']: raise ValueError('archive hash/size mismatch: '+rel)
                    dest=(root/safe_rel(rel)).resolve()
                    if root not in dest.parents: raise ValueError('destination escaped workspace: '+rel)
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    if dest.exists(): raise ValueError('refusing to overwrite existing path: '+rel)
                    dest.write_bytes(data)
                    found[rel]=1
        if found.keys()!=expected.keys():
            missing=sorted(expected.keys()-found.keys())
            raise ValueError(f'{name}: missing archive entries ({len(missing)}), e.g. {missing[:3]}')
        print(f'{name}: restored and verified {len(found)} files')
    print('All input bundles and runner pin verified.')
if __name__=='__main__':
    ap=argparse.ArgumentParser(); ap.add_argument('--manifest',type=Path,required=True); ap.add_argument('--bundles',type=Path,required=True); ap.add_argument('--root',type=Path,default=Path.cwd()); a=ap.parse_args(); restore(a.manifest,a.bundles,a.root)
