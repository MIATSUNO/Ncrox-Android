#!/usr/bin/env python3
import argparse,base64,hashlib,io,tarfile
from pathlib import Path,PurePosixPath
SHA='fd736a6db3c1ad7ec453a4a4b38695ff29317c3e215a92f613e5e6a760ab931a'
parts=[f'part{i:02}.b64' for i in range(1,11)]
allowed={'integrated/build_combined.py','integrated/native_hooks.py','integrated/test_native_hooks.py','overlay/smali/com/ncrox/satanachia/PtyActivity.smali','overlay/smali/com/ncrox/satanachia/PtyActivity$Setup.smali','overlay/smali/com/ncrox/satanachia/PtyActivity$Setup$$ExternalSyntheticLambda1.smali','overlay/smali/com/ncrox/satanachia/NativeBashRuntime.smali'}
ignored={'store/README.md','store/pkg.py','store/tests/test_pkg.py','store/src/org/ncrox/store/PackageStore.java','store/pkg-native-prototype.c','store/test_pkg_native.py','workflow-draft/ncrox-android.yml','workflow-draft/restore_composition.py'}
def restore(folder,root):
 folder=Path(folder); root=Path(root).resolve(); fs=sorted(folder.glob('part*.b64'))
 if [x.name for x in fs]!=parts: raise SystemExit('archive fragments mismatch')
 data=base64.b64decode(''.join(x.read_text().strip() for x in fs),validate=True)
 if hashlib.sha256(data).hexdigest()!=SHA: raise SystemExit('archive SHA-256 mismatch')
 seen=set()
 with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as t:
  for m in t.getmembers():
   n=m.name; p=PurePosixPath(n)
   if n not in allowed|ignored or n in seen or not m.isfile() or p.is_absolute() or '..' in p.parts: raise SystemExit('unsafe/unexpected member '+n)
   seen.add(n)
   if n not in allowed: continue
   src=t.extractfile(m); b=src.read(m.size+1)
   if len(b)!=m.size: raise SystemExit('member size mismatch '+n)
   if n.startswith('integrated/'): dest=root/'output/ncrox-ci-work'/Path(n).relative_to('integrated')
   else: dest=root/'output/ncrox-original-analysis/bash-native-isolated'/Path(n).relative_to('overlay')
   if not dest.resolve().is_relative_to(root) or dest.is_symlink(): raise SystemExit('unsafe destination')
   dest.parent.mkdir(parents=True,exist_ok=True); dest.write_bytes(b)
 if seen!=allowed|ignored: raise SystemExit('archive inventory incomplete')
 print('Restored reviewed runner; archive SHA-256 verified; Store excluded.')
if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--parts',required=True);a.add_argument('--root',default='.');x=a.parse_args();restore(x.parts,x.root)
