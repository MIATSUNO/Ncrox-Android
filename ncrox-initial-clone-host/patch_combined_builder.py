#!/usr/bin/env python3
"""Fail-closed CI-only patch to package the initial-clone runtime in the isolated APK build."""
from pathlib import Path
import argparse


def patch(builder: Path) -> None:
    s = builder.read_text(encoding="utf-8")
    replacements = [
        ("PYJAVA=[PY/'PythonBashBootstrap.java',PY/'overlay/PythonRuntimeAssets.java',PY/'overlay/PythonCliNativePlan.java']",
         "PYJAVA=[PY/'PythonBashBootstrap.java',PY/'overlay/PythonRuntimeAssets.java',PY/'overlay/PythonCliNativePlan.java']\nCLONEJAVA=ROOT/'ncrox-initial-clone-host/InitialCloneRuntime.java'\nCLONEHELPER_SRC=ROOT/'ncrox-initial-clone-host/ncrox-clone-helper.c'"),
        ("files=[BASE/'AndroidManifest.xml',BASE/'smali/com/ncrox/satanachia/PtyActivity.smali',BASE/'smali/com/ncrox/satanachia/LinuxRuntime.smali',BASE/'smali/com/ncrox/satanachia/LinuxRuntime$Launch.smali',BASE/'smali/com/ncrox/satanachia/NativeBashRuntime.smali',BASE/'res/drawable/app_icon.png',PATCH,GITJAVA,GMAN,APKTOOL,FRAMEWORK/'1.apk',*PYJAVA]",
         "files=[BASE/'AndroidManifest.xml',BASE/'smali/com/ncrox/satanachia/PtyActivity.smali',BASE/'smali/com/ncrox/satanachia/LinuxRuntime.smali',BASE/'smali/com/ncrox/satanachia/LinuxRuntime$Launch.smali',BASE/'smali/com/ncrox/satanachia/NativeBashRuntime.smali',BASE/'res/drawable/app_icon.png',PATCH,GITJAVA,GMAN,APKTOOL,FRAMEWORK/'1.apk',*PYJAVA,CLONEJAVA,CLONEHELPER_SRC]"),
        ("patch=PATCH.read_text(); need('NativeGitRuntime;->configure' in patch and BASEHOOK in patch,'Git patch hook changed')",
         "patch=PATCH.read_text(); need('NativeGitRuntime;->configure' in patch and BASEHOOK in patch,'Git patch hook changed')\n    need('InitialCloneRuntime.schedule(' in GITJAVA.read_text(),'Git runtime does not schedule initial clone')"),
        ("prod=[GITJAVA,*PYJAVA]", "prod=[GITJAVA,*PYJAVA,CLONEJAVA]"),
        ("(b'NativeGitRuntime',b'PythonBashBootstrap',b'PythonCliNativePlan')", "(b'NativeGitRuntime',b'PythonBashBootstrap',b'PythonCliNativePlan',b'InitialCloneRuntime')"),
        ("        apply_python(stage)\n        icon=BASE/'res/drawable/app_icon.png'", "        apply_python(stage)\n        sdk=Path(os.environ.get('ANDROID_SDK_ROOT') or os.environ.get('ANDROID_HOME') or '/__missing__')\n        clang=sdk/'ndk/27.2.12479018/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang'\n        need(clang.is_file(),'Install pinned Android NDK 27.2.12479018')\n        helper=work/'libncroxclone.so'\n        run([clang,'-O2','-Wall','-Wextra','-Werror','-fPIE','-pie',CLONEHELPER_SRC,'-o',helper])\n        need(helper.is_file() and helper.stat().st_size>0,'clone helper compilation failed')\n        copy(helper,stage/'lib/arm64-v8a/libncroxclone.so',executable=True)\n        icon=BASE/'res/drawable/app_icon.png'"),
    ]
    for before, after in replacements:
        if s.count(before) != 1:
            raise SystemExit(f"refusing builder drift; expected exactly one anchor: {before[:110]!r}")
        s = s.replace(before, after)
    builder.write_text(s, encoding="utf-8")
    print("Patched isolated CI builder: InitialCloneRuntime DEX + pinned Bionic helper")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("builder", type=Path)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        import tempfile
        src = args.builder.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "build_combined.py"
            p.write_text(src, encoding="utf-8")
            patch(p)
            out = p.read_text(encoding="utf-8")
            for token in ("InitialCloneRuntime.java", "ncrox-clone-helper.c", "InitialCloneRuntime.schedule(", "aarch64-linux-android29-clang", "libncroxclone.so"):
                if token not in out:
                    raise SystemExit("self-test failed; missing " + token)
            if "prod=[GITJAVA,*PYJAVA,CLONEJAVA]" not in out:
                raise SystemExit("self-test failed; clone Java is not in DEX compile list")
        print("PASS: builder patch anchors and clone packaging contract")
    else:
        patch(args.builder)

if __name__ == "__main__":
    main()
