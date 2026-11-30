#!/usr/bin/env python3
"""Add the isolated pkg asset-build hook to the restored builder (no workflow edits)."""
import argparse, pathlib, shutil
HERE=pathlib.Path(__file__).resolve().parent
IMPORT_ANCHOR="ROOT=HERE.parents[1]\n"
CALL_ANCHOR="        apply_python(stage)\n"
IMPORT="ROOT=HERE.parents[1]\nimport sys\nsys.path.insert(0,str(ROOT/'ncrox-pkg-live'))\nfrom pkg_live_build import apply_pkg_overlay\n"
CALL="        apply_python(stage)\n        ndk=pathlib.Path(__import__('os').environ.get('ANDROID_NDK_HOME',''))\n        clang=ndk/'toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang'\n        apply_pkg_overlay(stage,clang)\n"
def main():
 p=argparse.ArgumentParser();p.add_argument('--builder',required=True,type=pathlib.Path);a=p.parse_args();f=a.builder.resolve();s=f.read_text()
 if s.count(IMPORT_ANCHOR)!=1 or s.count(CALL_ANCHOR)!=1: raise SystemExit('builder anchors differ; no changes made')
 if 'from pkg_live_build import apply_pkg_overlay' in s: raise SystemExit('pkg hook already present; refusing duplicate patch')
 b=s.replace(IMPORT_ANCHOR,IMPORT).replace(CALL_ANCHOR,CALL)
 f.write_text(b);print('Patched restored builder to stage ARM64 pkg asset. APK runtime extraction/command hookup remains a separate Android setup call.')
if __name__=='__main__':main()
