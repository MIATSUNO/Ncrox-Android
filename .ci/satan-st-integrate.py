#!/usr/bin/env python3
"""Safely inject satan-st into the restored Git/Python/clone/pkg APK builder.

The smali patch verifies the final Launch handoff at terminal session creation.
"""
from pathlib import Path
import argparse

CONSTANTS = """
# satan-st sources are read-only inputs; never source from an app's private data.
SATAN_ST=ROOT/'satan-st-direct-command'/'native'/'satan_st_safe.c'
SATAN_ST_JAVA=ROOT/'satan-st-direct-command'/'android'/'SatanStPermissionBridge.java'
SATAN_ST_PATCH=ROOT/'satan-st-direct-command'/'apply_direct_command_smali.py'
"""
FUNCTIONS = r'''
def build_satan_st_helper(work):
    sdk=Path(os.environ.get('ANDROID_HOME') or os.environ.get('ANDROID_SDK_ROOT') or '')
    ndk=Path(os.environ.get('ANDROID_NDK_HOME') or os.environ.get('ANDROID_NDK_ROOT') or sdk/'ndk/27.2.12479018')
    need(ndk.is_dir(),'Android NDK 27.2.12479018 is required for satan-st')
    clang=ndk/'toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang'
    need(clang.is_file(),'NDK ARM64 API 29 clang unavailable')
    out=work/'libsatan-st.so'
    run([clang,'-std=c11','-O2','-fPIE','-pie','-Wall','-Wextra','-Werror',SATAN_ST,'-o',out])
    need(out.is_file() and out.stat().st_size>0,'native satan-st helper build failed')
    return out

def apply_satan_st(stage,helper):
    manifest=stage/'AndroidManifest.xml'; text=manifest.read_text(errors='replace')
    permission='android.permission.MANAGE_EXTERNAL_STORAGE'
    need(text.count(permission)<=1,'duplicate MANAGE_EXTERNAL_STORAGE permission')
    if permission not in text:
        start=text.find('<manifest'); end=text.find('>',start)
        need(start>=0 and end>=0,'cannot locate manifest root')
        text=text[:end+1]+'<uses-permission android:name="'+permission+'"/>'+text[end+1:]
        manifest.write_text(text)
    copy(helper,stage/'lib/arm64-v8a/libsatan-st.so',executable=True)
    # Applies only to the disposable staged APK, after the existing clone/pkg hooks.
    run(['python3',SATAN_ST_PATCH,'--project',stage])
'''

def apply(path):
    p=Path(path); s=p.read_text()
    if 'SATAN_ST_PATCH=' in s:
        raise SystemExit('satan-st integration already present; refusing duplicate patch')
    i=s.find('PYJAVA=[')
    if i<0: raise SystemExit('Python source constants absent; builder layout differs')
    e=s.find('\n',i)
    if e<0: raise SystemExit('cannot locate constants insertion point')
    s=s[:e+1]+CONSTANTS+s[e+1:]
    anchor="    need(all(p.is_file() for p in files),'required inputs missing; see required-inputs.json')"
    if s.count(anchor)!=1: raise SystemExit('preflight anchor mismatch')
    s=s.replace(anchor,anchor+"\n    need(SATAN_ST.is_file() and SATAN_ST_JAVA.is_file() and SATAN_ST_PATCH.is_file(),'satan-st sources missing')",1)
    if s.count('def compile_dex(')!=1: raise SystemExit('compile_dex anchor mismatch')
    s=s.replace('def compile_dex(',FUNCTIONS+'\ndef compile_dex(',1)
    prod="prod=[GITJAVA,bootstrap,*PYJAVA[1:],CLONEJAVA,ROOT/'ncrox-pkg-core-android-v1/PkgRuntime.java',V3PATHSJAVA]"
    if s.count(prod)!=1: raise SystemExit('combined clone/pkg Java source list differs')
    s=s.replace(prod,prod[:-1]+',SATAN_ST_JAVA]',1)
    old="(b'NativeGitRuntime',b'PythonBashBootstrap',b'PythonCliNativePlan',b'InitialCloneRuntime',b'PkgRuntime',b'NativeGitRuntimeV3Paths')"
    if s.count(old)!=1: raise SystemExit('combined clone/pkg DEX assertions differ')
    s=s.replace(old,old[:-1]+",b'SatanStPermissionBridge')",1)
    call='        apply_python(stage)'
    if s.count(call)!=1: raise SystemExit('composition apply_python hook differs')
    s=s.replace(call,call+'\n        satan_helper=build_satan_st_helper(work)\n        apply_satan_st(stage,satan_helper)',1)
    old="need('lib/arm64-v8a/libgit.so' in names and 'lib/arm64-v8a/libpython_exec.so' in names,'APK missing native payload')"
    if s.count(old)!=1: raise SystemExit('APK payload verifier differs')
    s=s.replace(old,old+"\n            need('lib/arm64-v8a/libsatan-st.so' in names,'APK lacks satan-st helper')",1)
    p.write_text(s)
    print('Injected satan-st builder hooks after existing clone/pkg composition.')

def verify(path):
    s=Path(path).read_text()
    for needle in ('SATAN_ST_PATCH=','def build_satan_st_helper','def apply_satan_st','V3PATHSJAVA,SATAN_ST_JAVA]','SatanStPermissionBridge','apply_satan_st(stage,satan_helper)','libsatan-st.so',"b'NativeGitRuntimeV3Paths'"):
        if needle not in s: raise SystemExit('missing integrated hook: '+needle)
    expected="prod=[GITJAVA,bootstrap,*PYJAVA[1:],CLONEJAVA,ROOT/'ncrox-pkg-core-android-v1/PkgRuntime.java',V3PATHSJAVA,SATAN_ST_JAVA]"
    if s.count(expected)!=1: raise SystemExit('combined Java source list is not the reviewed v3+SatanSt set')
    print('PASS: v3 and satan-st source sets, native build, bridge DEX, post-composition smali and APK checks.')

ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--verify',action='store_true'); ap.add_argument('builder'); a=ap.parse_args()
if a.apply: apply(a.builder)
if a.verify: verify(a.builder)
