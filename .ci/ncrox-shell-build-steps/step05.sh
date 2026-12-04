set -euo pipefail
python3 - <<'PY'
from pathlib import Path
p = Path('output/ncrox-git-integration/prepared-overlay/java/com/ncrox/satanachia/NativeGitRuntime.java')
s = p.read_text()
anchor = '            return new LinuxRuntime.Launch(launch.exe, launch.cwd, launch.args, entries);'
if s.count(anchor) != 1: raise SystemExit('Git launch anchor differs; refusing integration')
if 'GIT_TEMPLATE_DIR=' in s:
  raise SystemExit('Git template override already present; refusing duplicate integration')
env_anchor = '            String[] entries = new String[env.size()];'
if s.count(env_anchor) != 1: raise SystemExit('Git environment anchor differs')
s = s.replace(env_anchor, '            env.put("GIT_TEMPLATE_DIR", "");\n' + env_anchor)
clone = '            InitialCloneRuntime.schedule(context, git, new File(nativeDir, "libncroxclone.so"), entries);\n'
patched = s.replace(anchor, clone + anchor)
if patched.count('env.put("GIT_TEMPLATE_DIR", "");') != 1: raise SystemExit('Git template override insertion mismatch')
p.write_text(patched)
PY
python3 ncrox-initial-clone-host/patch_combined_builder.py output/ncrox-ci-work/build_combined.py --self-test
python3 ncrox-initial-clone-host/patch_combined_builder.py output/ncrox-ci-work/build_combined.py
python3 ncrox-pkg-core-android-v1/pkg_android_build.py --root "$GITHUB_WORKSPACE" --patch-runner
