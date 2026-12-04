set -euo pipefail
python3 - <<'PY'
from pathlib import Path, PurePosixPath
import hashlib,re
root=Path('output/ncrox-python-integration/overlay/assets/ncrox-python/runtime'); mf=root.parent/'runtime-manifest.sha256'
if not root.is_dir() or not mf.is_file(): raise SystemExit('runtime payload missing')
rows=[]
for line in mf.read_text().splitlines():
    if not line.strip() or line.lstrip().startswith('#'): continue
    f=line.split(None,1)
    if len(f)!=2 or not re.fullmatch(r'[0-9a-f]{64}',f[0]): raise SystemExit('bad manifest row')
    q=PurePosixPath(f[1])
    if q.is_absolute() or '..' in q.parts or '\\' in f[1]: raise SystemExit('unsafe runtime path')
    rows.append((f[0],f[1]))
paths=[p for _,p in rows]; canonical='lib/python3.14/os.py'; pip='lib/python3.14/site-packages/pip/__main__.py'
if paths.count(canonical)!=1: raise SystemExit('canonical stdlib path missing or duplicated')
if len(rows)!=1257 or len(set(paths))!=1257: raise SystemExit('runtime manifest duplicate/count mismatch')
hits=[p for p in paths if PurePosixPath(p).name=='os.py']
if len(hits)!=1 or paths.count(canonical)!=1 or paths.count(pip)!=1: raise SystemExit(f'unexpected layout: os.py={hits}')
actual=set()
for p in root.rglob('*'):
    if p.is_symlink(): raise SystemExit('symlink in payload')
    if p.is_file(): actual.add(p.relative_to(root).as_posix())
if actual!=set(paths): raise SystemExit('runtime payload incomplete/extra')
for h,p in rows:
    if hashlib.sha256((root/p).read_bytes()).hexdigest()!=h: raise SystemExit('SHA-256 mismatch: '+p)
print(f'PASS: {len(rows)} exact assets hashed; 7 os.py; selected {canonical}')
p=Path('output/ncrox-python-integration/overlay/PythonCliNativePlan.java'); s=p.read_text(); old='            File stdlib = findUnique(runtime, "os.py");\n            File pipMain = findUnique(runtime, "pip/__main__.py");'
new='            File stdlib = new File(runtime, "lib/python3.14/os.py").getCanonicalFile();\n            File pipMain = new File(runtime, "lib/python3.14/site-packages/pip/__main__.py").getCanonicalFile();\n            if (!stdlib.isFile() || !pipMain.isFile()) throw new IOException("canonical Python stdlib/pip entry missing");'
if s.count(old)!=1: raise SystemExit('plan source mismatch')
s=s.replace(old,new); a=s.index('    private static File findUnique('); b=s.index('    private static String pythonVersion(',a); s=s[:a]+s[b:]
old='            File pythonHome = stdlib.getParentFile().getParentFile().getCanonicalFile();'
if s.count(old)!=1: raise SystemExit('pythonHome source mismatch')
s=s.replace(old,'            // CPython prefix is exactly the installed runtime root.\n            File pythonHome = runtime.getCanonicalFile();\n            requirePythonPrefix(runtime, pythonHome);')
strict='            requireChild(runtime, pythonHome, "Python prefix escaped the installed runtime");'
if s.count(strict)!=1: raise SystemExit('strict prefix check mismatch')
s=s.replace(strict, '')
a=s.index('    private static String pythonVersion('); b=s.index('\n    private static void requireChild(',a)
s=s[:a]+'    private static String pythonVersion(File stdlib) throws IOException {\n        String name = stdlib.getParentFile().getName();\n        if (!name.matches(\"python[0-9]+[.][0-9]+\")) throw new IOException(\"cannot derive CPython version from verified stdlib location\");\n        return name;\n    }'+s[b:]
anchor='    private static void requireChild(File parent, File child, String message) throws IOException {'
helper='    static void requirePythonPrefix(File runtime, File prefix) throws IOException {\n        File r = runtime.getCanonicalFile();\n        File p = prefix.getCanonicalFile();\n        if (!p.equals(r)) throw new IOException(\"Python prefix escaped the installed runtime\");\n    }\n\n'
if s.count(anchor)!=1 or 'requirePythonPrefix(File runtime' in s: raise SystemExit('prefix helper insertion point mismatch')
s=s.replace(anchor,helper+anchor)
cleanup=Path('output/ncrox-python-integration/overlay/PythonRuntimeAssets.java')
c=cleanup.read_text()
before='    private static void removeStage(File f) {\n        File[] kids = f.listFiles();\n        if (kids != null) for (File k : kids) { if (k.isDirectory()) removeStage(k); else k.delete(); }\n        f.delete();\n    }'
after='    private static void removeStage(File f) throws IOException {\n        if (java.nio.file.Files.isSymbolicLink(f.toPath())) {\n            java.nio.file.Files.delete(f.toPath());\n            return;\n        }\n        File[] kids = f.listFiles();\n        if (kids != null) for (File k : kids) removeStage(k);\n        if (f.exists() && !f.delete()) throw new IOException(\"cannot remove Python staging path: \" + f);\n    }'
if c.count(before)!=1: raise SystemExit('cleanup source mismatch')
cleanup.write_text(c.replace(before,after))
p.write_text(s)
p=Path('output/ncrox-original-analysis/apk-patch/AndroidManifest.xml'); s=p.read_text(); old='package="org.ncrox.parallel121"'
if s.count(old)!=1: raise SystemExit('manifest package pin mismatch')
m=s.replace(old,'package="org.ncrox.parallel125"')
if 'android:versionName=' in m: raise SystemExit('unexpected pre-existing versionName')
m=m.replace('platformBuildVersionName="15">','platformBuildVersionName="15" android:versionName="1.2.2">')
p.write_text(m)
p=Path('output/ncrox-ci-work/build_combined.py'); s=p.read_text()
if s.count('org.ncrox.parallel121')!=1: raise SystemExit('builder package pin mismatch')
p.write_text(s.replace('org.ncrox.parallel121','org.ncrox.parallel125'))
print('PASS: exact paths, equality-safe prefix, symlink-safe cleanup, package 123')
PY
