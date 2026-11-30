#!/usr/bin/env python3
"""Build a pinned, read-only Android pkg executable and patch the temporary CI runner."""
from __future__ import annotations
import hashlib, os, shutil, struct, subprocess, tempfile, zipfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
CORE=ROOT/'ncrox-pkg-core-v2'
MEMBER='lib/arm64-v8a/libncrox_pkg.so'
ZERO='0'*64
PINS={
 'pkg_core.c':'8196534c34bb6ad9274fa9e570a4cd9efa6d806c6188aaf1125b8b058aecf98a',
 'pkg_core_part1.inc':'5e4912eaab7a5ccf8d0bf8f6ddcac2d8ef477668fa0f63cfb19afac15189b571',
 'pkg_core_part2.inc':'ca5d9e9fc61222fa83c6f58bbfb66e9942dc8f99f2ffd511dce2080c0595cd25',
}
def need(ok,msg):
 if not ok: raise RuntimeError(msg)
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def verify_elf(data):
 need(len(data)>=64 and data[:7]==b'\x7fELF\x02\x01\x01','pkg ELF must be ELF64 little-endian')
 try:
  h=struct.unpack_from('<16sHHIQQQIHHHHHH',data,0)
  _,typ,mach,ver,entry,phoff,_,_,ehsize,phentsize,phnum,_,_,_=h
  need((typ,mach,ver)==(3,183,1) and entry!=0,'pkg ELF must be AArch64 ET_DYN PIE')
  need(ehsize>=64 and phentsize==56 and phnum>0 and phoff+phentsize*phnum<=len(data),'pkg ELF program headers malformed')
  interp=None; loads=[]; dynamic=None
  for i in range(phnum):
   ptype,flags,off,vaddr,_,filesz,memsz,_=struct.unpack_from('<IIQQQQQQ',data,phoff+i*phentsize)
   need(off+filesz<=len(data),'pkg ELF segment out of bounds')
   if ptype==1:
    need(filesz<=memsz,'pkg ELF PT_LOAD filesz exceeds memsz'); loads.append((off,vaddr,filesz,flags))
   elif ptype==2: dynamic=(off,filesz)
   elif ptype==3: interp=data[off:off+filesz].rstrip(b'\0')
  need(interp==b'/system/bin/linker64','pkg ELF must use Android ARM64 linker')
  need(any((fl&1) and va<=entry<va+n and off+(entry-va)<off+n for off,va,n,fl in loads),'pkg ELF entry not in executable PT_LOAD')
  need(dynamic and dynamic[1]%16==0,'pkg ELF missing PT_DYNAMIC')
  off,n=dynamic; strtab=strsz=None; needed=[]; terminated=False
  for pos in range(off,off+n,16):
   tag,val=struct.unpack_from('<qQ',data,pos)
   if tag==0: terminated=True; break
   if tag==1: needed.append(val)
   elif tag==5: strtab=val
   elif tag==10: strsz=val
  need(terminated and strtab is not None and strsz is not None,'pkg ELF dynamic strings missing')
  stroff=next((o+strtab-v for o,v,l,_ in loads if v<=strtab and strtab-v<l),None)
  need(stroff is not None and stroff+strsz<=len(data),'pkg ELF dynamic strings out of bounds')
  names=[]
  for idx in needed:
   need(idx<strsz,'pkg ELF dependency offset out of bounds'); end=data.find(b'\0',stroff+idx,stroff+strsz)
   need(end>=0,'pkg ELF dependency unterminated'); names.append(data[stroff+idx:end].decode('ascii'))
  need('libc.so' in names and 'libc.so.6' not in names,'pkg ELF must link to Android Bionic libc.so')
 except (struct.error,UnicodeDecodeError) as e: raise RuntimeError('malformed pkg ELF: '+str(e)) from e

def verify_core_pins():
 for name,digest in PINS.items():
  p=CORE/name; need(p.is_file() and not p.is_symlink() and sha(p)==digest,'pinned pkg core source changed: '+name)
def compile_pkg(clang,output):
 verify_core_pins(); clang=Path(clang); output=Path(output)
 output.parent.mkdir(parents=True,exist_ok=True)
 run=[str(clang),'--target=aarch64-linux-android29','-std=c11','-O2','-Wall','-Wextra','-Werror','-D_FORTIFY_SOURCE=2','-fPIE','-pie','-Wl,-z,relro,-z,now','-Wl,--build-id=none',f'-DPKG_CATALOG_SHA256="{ZERO}"',str(HERE/'pkg_android_entry.c'),'-o',str(output)]
 subprocess.run(run,check=True)
 verify_elf(output.read_bytes()); output.chmod(0o755); return output

def apply_pkg_overlay(stage,clang):
 stage=Path(stage); dest=stage/MEMBER
 with tempfile.TemporaryDirectory(prefix='ncrox-pkg-core-') as td:
  compiled=compile_pkg(clang,Path(td)/'libncrox_pkg.so')
  dest.parent.mkdir(parents=True,exist_ok=True)
  need(not dest.exists() and not dest.is_symlink(),'refusing existing pkg native member')
  shutil.copy2(compiled,dest); dest.chmod(0o755)
  need(sha(dest)==sha(compiled) and dest.stat().st_mode&0o111,'pkg native staging verification failed')

def patch_runner(root):
    root=Path(root); work=root/'output/ncrox-ci-work'; hooks=work/'native_hooks.py'; build=work/'build_combined.py'
    need(hooks.is_file() and build.is_file(),'restored Bash/Python/Git runner missing')
    h=hooks.read_text(); b=build.read_text()
    if 'PkgRuntime;->configure(' in h or 'PkgRuntime.java' in b or 'libncrox_pkg.so' in b:
        raise SystemExit('pkg hook already present; refusing duplicate patch')
    old="GIT = 'invoke-static {v0, p1}, Lcom/ncrox/satanachia/NativeGitRuntime;->configure(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;'\n"
    need(h.count(old)==1,'native_hooks GIT anchor mismatch')
    h=h.replace(old,old+"PKG = 'invoke-static {v0, p1}, Lorg/ncrox/pkg/PkgRuntime;->configure(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;'\n")
    old="expected = (NATIVE.replace('{p1}', '{v0}'), PYTHON, GIT)"
    need(h.count(old)==1,'native_hooks validation anchor mismatch')
    h=h.replace(old,"expected = (NATIVE.replace('{p1}', '{v0}'), PYTHON, GIT, PKG)")
    old=r"+ '    move-result-object p1\n\n    ' + GIT + '\n    move-result-object p1')"
    new=r"+ '    move-result-object p1\n\n    ' + GIT + '\n    move-result-object p1\n\n    ' + PKG + '\n    move-result-object p1')"
    need(h.count(old)==1,'native_hooks setup insertion anchor mismatch')
    h=h.replace(old,new)
    candidates=['prod=[GITJAVA,bootstrap,*PYJAVA[1:]]','prod=[GITJAVA,bootstrap,*PYJAVA[1:],CLONEJAVA]']
    matches=[x for x in candidates if b.count(x)==1]
    need(len(matches)==1,'builder DEX source anchor mismatch')
    old=matches[0]
    b=b.replace(old,old[:-1]+",ROOT/'ncrox-pkg-core-android-v1/PkgRuntime.java']")
    markers=["(b'NativeGitRuntime',b'PythonBashBootstrap',b'PythonCliNativePlan')","(b'NativeGitRuntime',b'PythonBashBootstrap',b'PythonCliNativePlan',b'InitialCloneRuntime')"]
    matches=[x for x in markers if b.count(x)==1]
    need(len(matches)==1,'builder DEX marker anchor mismatch')
    old=matches[0]
    b=b.replace(old,old[:-1]+",b'PkgRuntime')")
    old='        apply_python(stage)\n'
    new=("        apply_python(stage)\n        ndk=Path(os.environ.get('ANDROID_NDK_HOME') or (Path(os.environ['ANDROID_HOME'])/'ndk/27.2.12479018'))\n"
         "        from pathlib import Path as _P\n        from sys import path as _sys_path\n"
         "        _sys_path.insert(0,str(ROOT/'ncrox-pkg-core-android-v1'))\n"
         "        from pkg_android_build import apply_pkg_overlay\n"
         "        clang=ndk/'toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang'\n"
         "        apply_pkg_overlay(stage,clang)\n")
    need(b.count(old)==1,'builder stage insertion anchor mismatch')
    b=b.replace(old,new)
    old="need('lib/arm64-v8a/libgit.so' in names and 'lib/arm64-v8a/libpython_exec.so' in names,'APK missing native payload')"
    need(b.count(old)==1,'builder APK payload anchor mismatch')
    b=b.replace(old,old+"\n            need('lib/arm64-v8a/libncrox_pkg.so' in names,'APK missing pkg core')\n            need(any(b'PkgRuntime' in z.read(n) for n in names if n.endswith('.dex')),'APK DEX missing pkg integration')\n            from pkg_android_build import verify_elf\n            verify_elf(z.read('lib/arm64-v8a/libncrox_pkg.so'))")
    hooks.write_text(h); build.write_text(b)

def main():
 import argparse
 ap=argparse.ArgumentParser(); ap.add_argument('--root',type=Path,default=ROOT); ap.add_argument('--patch-runner',action='store_true'); ap.add_argument('--clang'); a=ap.parse_args()
 verify_core_pins()
 if a.patch_runner: patch_runner(a.root)
 if a.clang:
  with tempfile.TemporaryDirectory() as td: compile_pkg(a.clang,Path(td)/'pkg.so')
 print('pkg core Android checks passed; zero catalog pin; install/remove disabled')
if __name__=='__main__': main()
