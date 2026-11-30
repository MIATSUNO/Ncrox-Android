#!/usr/bin/env python3
"""Builder hook: cross-compile the data-only pkg CLI and stage it as APK assets."""
from pathlib import Path
import hashlib, shutil, subprocess, tempfile
HERE=Path(__file__).resolve().parent

def apply_pkg_overlay(stage, clang):
    stage=Path(stage); clang=Path(clang); out=stage/'assets/ncrox-pkg'
    if not clang.is_file(): raise RuntimeError('NDK clang missing: '+str(clang))
    out.mkdir(parents=True,exist_ok=True)
    binary=out/'satanachia-pkg'
    with tempfile.TemporaryDirectory(prefix='ncrox-pkg-') as td:
        tmp=Path(td)/'satanachia-pkg'
        subprocess.run([str(clang),'--target=aarch64-linux-android29','-O2','-D_FORTIFY_SOURCE=2','-fPIE','-pie','-Wl,-z,relro,-z,now',str(HERE/'pkg.c'),'-o',str(tmp)],check=True)
        data=tmp.read_bytes()
        if data[:5]!=b'\x7fELF\x02' or data[18:20]!=b'\xb7\x00': raise RuntimeError('pkg output is not ARM64 ELF')
        shutil.copy2(tmp,binary)
    shutil.copy2(HERE/'pkg.sh',out/'pkg')
    (out/'SHA256SUMS').write_text(hashlib.sha256(binary.read_bytes()).hexdigest()+'  satanachia-pkg\n')
    print('Staged data-only pkg assets; runtime extraction still required:',out)
