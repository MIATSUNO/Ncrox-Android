#!/usr/bin/env python3
"""Build and validate the APK-native, data-only pkg executable."""
from pathlib import Path
import hashlib, shutil, subprocess, tempfile, struct

HERE=Path(__file__).resolve().parent
MEMBER='lib/arm64-v8a/libncrox_pkg.so'

def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def verify_elf(data):
    if len(data)<64 or data[:7]!=b'\x7fELF\x02\x01\x01': raise RuntimeError('pkg is not ELF64 little-endian')
    typ,mach=struct.unpack_from('<HH',data,16)
    if typ!=3 or mach!=183: raise RuntimeError('pkg must be AArch64 PIE (ET_DYN)')
    if b'/system/bin/linker64' not in data: raise RuntimeError('pkg does not name Android ARM64 linker')

def apply_pkg_overlay(stage,clang):
    stage=Path(stage); clang=Path(clang)
    if not clang.is_file(): raise RuntimeError('NDK clang missing: '+str(clang))
    dest=stage/MEMBER
    if dest.exists() or dest.is_symlink(): raise RuntimeError('refusing conflicting pkg native-library path')
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ncrox-pkg-') as td:
        tmp=Path(td)/'libncrox_pkg.so'
        subprocess.run([str(clang),'--target=aarch64-linux-android29','-std=c11','-O2','-D_FORTIFY_SOURCE=2','-fPIE','-pie','-Wl,-z,relro,-z,now','-Wl,--build-id=none',str(HERE/'pkg.c'),'-o',str(tmp)],check=True)
        data=tmp.read_bytes(); verify_elf(data); shutil.copyfile(tmp,dest)
    dest.chmod(0o755)
    if not dest.stat().st_mode&0o111: raise RuntimeError('pkg executable mode not staged')
    print('Staged APK native-library pkg:',MEMBER,'sha256='+digest(dest))

def patch_runner(root):
    root=Path(root); runner=root/'output/ncrox-ci-work'; hooks=runner/'native_hooks.py'; build=runner/'build_combined.py'
    h=hooks.read_text(); b=build.read_text()
    if 'PkgRuntime;->configure(' in h or 'PkgRuntime.java' in b: raise SystemExit('pkg Android hook already present; refusing duplicate patch')
    old="GIT = 'invoke-static {v0, p1}, Lcom/ncrox/satanachia/NativeGitRuntime;->configure(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;'\n"
    new=old+"PKG = 'invoke-static {v0, p1}, Lorg/ncrox/pkg/PkgRuntime;->configure(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;'\n"
    if h.count(old)!=1: raise SystemExit('native_hooks GIT anchor mismatch')
    h=h.replace(old,new)
    old='expected = (NATIVE.replace(\'{p1}\', \'{v0}\'), PYTHON, GIT)'
    if h.count(old)!=1: raise SystemExit('native_hooks validation anchor mismatch')
    h=h.replace(old,'expected = (NATIVE.replace(\'{p1}\', \'{v0}\'), PYTHON, GIT, PKG)')
    old="+ '    move-result-object p1\\n\\n    ' + GIT + '\\n    move-result-object p1')"
    new="+ '    move-result-object p1\\n\\n    ' + GIT + '\\n    move-result-object p1\\n\\n    ' + PKG + '\\n    move-result-object p1')"
    if h.count(old)!=1: raise SystemExit('native_hooks setup insertion anchor mismatch')
    h=h.replace(old,new)
    old='    print(\'SELF-TEST PASS: payload hashes, test app-id guard, hook/access transformations, and classes3.dex collision policy.\')'
    # Selftest reports completion independent of call inventory; validator above now checks PKG too.
    if b.count('prod=[GITJAVA,bootstrap,*PYJAVA[1:]]')!=1: raise SystemExit('builder DEX source anchor mismatch')
    b=b.replace('prod=[GITJAVA,bootstrap,*PYJAVA[1:]]','prod=[GITJAVA,bootstrap,*PYJAVA[1:],ROOT/\'ncrox-pkg-android-v2/PkgRuntime.java\']')
    old="need(all(x in raw for x in (b'NativeGitRuntime',b'PythonBashBootstrap',b'PythonCliNativePlan')),'combined DEX missing classes')"
    if b.count(old)!=1: raise SystemExit('builder DEX validation anchor mismatch')
    b=b.replace(old,"need(all(x in raw for x in (b'NativeGitRuntime',b'PythonBashBootstrap',b'PythonCliNativePlan',b'PkgRuntime')),'combined DEX missing classes')")
    old='        apply_python(stage)\n'
    new="        apply_python(stage)\n        ndk=Path(os.environ.get('ANDROID_NDK_HOME') or (Path(os.environ['ANDROID_HOME'])/'ndk/27.2.12479018'))\n        from pathlib import Path as _P\n        from sys import path as _sys_path\n        _sys_path.insert(0,str(ROOT/'ncrox-pkg-android-v2'))\n        from pkg_android_build import apply_pkg_overlay\n        clang=ndk/'toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang'\n        apply_pkg_overlay(stage,clang)\n"
    if b.count(old)!=1: raise SystemExit('builder stage insertion anchor mismatch')
    b=b.replace(old,new)
    old="need('lib/arm64-v8a/libgit.so' in names and 'lib/arm64-v8a/libpython_exec.so' in names,'APK missing native payload')"
    if b.count(old)!=1: raise SystemExit('APK payload verifier anchor mismatch')
    b=b.replace(old,old+"\n            need('lib/arm64-v8a/libncrox_pkg.so' in names,'APK missing native pkg executable')\n            need(any(b'PkgRuntime' in z.read(n) for n in names if n.endswith('.dex')),'APK DEX missing pkg Bash integration')\n            from pkg_android_build import verify_elf\n            verify_elf(z.read('lib/arm64-v8a/libncrox_pkg.so'))")
    hooks.write_text(h); build.write_text(b)
    print('Patched restored runner: Bash function setup, Java DEX inclusion, NDK package, APK verification')

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('--root',type=Path,default=Path.cwd()); a=p.parse_args(); patch_runner(a.root)
