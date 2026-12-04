set -euo pipefail
python3 - <<'PY'
from pathlib import Path
p = Path('output/ncrox-git-integration/prepared-overlay/java/com/ncrox/satanachia/NativeGitRuntime.java')
s = p.read_text()
anchor = '            return new LinuxRuntime.Launch(launch.exe, launch.cwd, launch.args, entries);'
if s.count(anchor) != 1: raise SystemExit('Git launch anchor differs; refusing integration')
if 'GIT_TEMPLATE_DIR=' in s:
  raise SystemExit('Git template override already present; refusing duplicate integration')
hook = ('            for (java.util.Iterator<String> gitEnv = entries.iterator(); gitEnv.hasNext();) {\n'
        '                if (gitEnv.next().startsWith("GIT_TEMPLATE_DIR=")) gitEnv.remove();\n'
        '            }\n'
        '            entries.add("GIT_TEMPLATE_DIR=");\n')
clone = '            InitialCloneRuntime.schedule(context, git, new File(nativeDir, "libncroxclone.so"), entries);\n'
patched = s.replace(anchor, hook + clone + anchor)
if patched.count('            entries.add("GIT_TEMPLATE_DIR=");') != 1:
  raise SystemExit('Git template override insertion mismatch')
if not (patched.index('            entries.add("GIT_TEMPLATE_DIR=");') < patched.index('InitialCloneRuntime.schedule(context, git')):
  raise SystemExit('Git template override must be set before scheduling initial clone')
p.write_text(patched)
PY
python3 ncrox-initial-clone-host/patch_combined_builder.py output/ncrox-ci-work/build_combined.py --self-test
python3 ncrox-initial-clone-host/patch_combined_builder.py output/ncrox-ci-work/build_combined.py
python3 ncrox-pkg-core-android-v1/pkg_android_build.py --root "$GITHUB_WORKSPACE" --patch-runner
