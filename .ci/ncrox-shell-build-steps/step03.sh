python3 - <<'PY'
from pathlib import Path
p = Path('output/ncrox-python-integration/overlay/PythonCliNativePlan.java')
s = p.read_text()
old = 'Os.unlink(link.getAbsolutePath());'
new = 'java.nio.file.Files.delete(link.toPath());'
if s.count(old) != 1:
    raise SystemExit('Unexpected source, refusing patch')
p.write_text(s.replace(old, new))
# APK ZIP Unix mode is not used by Android's package installer. Require
# extraction in the source manifest and validate execution on-device later.
q = Path('output/ncrox-ci-work/build_combined.py')
t = q.read_text()
before = "        need((info.external_attr>>16)&0o111,'APK Bash ZIP entry is not executable')"
after = "        need('android:extractNativeLibs=\"true\"' in (BASE/'AndroidManifest.xml').read_text(), 'Native library extraction is required; device execution still needs testing')"
if t.count(before) != 1:
    raise SystemExit('Unexpected APK verifier, refusing patch')
t = t.replace(before, after).replace('pinned SHA-256, executable APK entry.', 'pinned SHA-256; device execution not verified.')
q.write_text(t)
PY
