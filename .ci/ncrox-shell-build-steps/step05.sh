set -euo pipefail
python3 - <<'PY'
from pathlib import Path
p = Path('output/ncrox-git-integration/prepared-overlay/java/com/ncrox/satanachia/NativeGitRuntime.java')
s = p.read_text()
anchor = '            return new LinuxRuntime.Launch(launch.exe, launch.cwd, launch.args, entries);'
if s.count(anchor) != 1: raise SystemExit('Git launch anchor differs; refusing integration')
if 'GIT_TEMPLATE_DIR' in s or 'emptyTemplateDirectory' in s:
  raise SystemExit('Git template isolation already present; refusing duplicate integration')
env_anchor = '            Map<String, String> env = parseEnvironment(launch.env);'
if s.count(env_anchor) != 1: raise SystemExit('Git environment anchor differs')
s = s.replace(env_anchor, env_anchor + '\n            File templates = emptyTemplateDirectory(base);\n            env.put("GIT_TEMPLATE_DIR", templates.getCanonicalPath());')
method_anchor = '    private static void directory(File dir) throws IOException {'
if s.count(method_anchor) != 1: raise SystemExit('Git directory helper anchor differs')
method = '''    private static File emptyTemplateDirectory(File base) throws IOException {
        File templates = childDirectory(base, "empty-git-templates");
        Path path = templates.toPath().toAbsolutePath().normalize();
        Path parent = base.toPath().toAbsolutePath().normalize();
        if (!parent.equals(path.getParent()) || Files.isSymbolicLink(path)
                || !Files.isDirectory(path, LinkOption.NOFOLLOW_LINKS)
                || !path.equals(path.toRealPath(LinkOption.NOFOLLOW_LINKS)))
            throw new IOException("Git template directory is not a real private directory");
        try (java.nio.file.DirectoryStream<Path> entries = Files.newDirectoryStream(path)) {
            if (entries.iterator().hasNext()) throw new IOException("Git template directory must remain empty");
        }
        return templates;
    }

'''
s = s.replace(method_anchor, method + method_anchor)
clone = '            InitialCloneRuntime.schedule(context, git, new File(nativeDir, "libncroxclone.so"), entries);\n'
patched = s.replace(anchor, clone + anchor)
if patched.count('env.put("GIT_TEMPLATE_DIR", templates.getCanonicalPath());') != 1 or patched.count('private static File emptyTemplateDirectory(') != 1:
  raise SystemExit('Git template isolation insertion mismatch')
p.write_text(patched)
PY
python3 ncrox-initial-clone-host/patch_combined_builder.py output/ncrox-ci-work/build_combined.py --self-test
python3 ncrox-initial-clone-host/patch_combined_builder.py output/ncrox-ci-work/build_combined.py
python3 ncrox-pkg-core-android-v1/pkg_android_build.py --root "$GITHUB_WORKSPACE" --patch-runner
