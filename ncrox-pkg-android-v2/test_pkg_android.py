import os, pathlib, shutil, subprocess, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class Integration(unittest.TestCase):
 def test_imported_bash_function_calls_data_only_cli(self):
  bash=shutil.which('bash'); cc=shutil.which('cc')
  if not bash or not cc: self.skipTest('host bash/cc unavailable')
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); exe=root/'libncrox_pkg.so'; prefix=root/'prefix'; prefix.mkdir()
   subprocess.run([cc,'-std=c11',' -O2'.strip(),'-D_FORTIFY_SOURCE=2','-fPIE','-pie',str(ROOT/'ncrox-pkg-android-v2/pkg.c'),'-o',str(exe)],check=True)
   env=os.environ.copy(); env.update({'PREFIX':str(prefix),'NCROX_PKG_NATIVE':str(exe),'BASH_FUNC_pkg%%':'() { "$NCROX_PKG_NATIVE" "$@"; }'})
   r=subprocess.run([bash,'--noprofile','--norc','-c','pkg status'],env=env,text=True,capture_output=True)
   self.assertEqual(r.returncode,0,r.stderr); self.assertIn('catalog=UNCONFIGURED authenticated=no repositories=none executable_install=disabled',r.stdout)
   r=subprocess.run([bash,'--noprofile','--norc','-c','pkg install any'],env=env,text=True,capture_output=True)
   self.assertNotEqual(r.returncode,0); self.assertIn('remote install disabled',r.stderr)
   self.assertFalse((prefix/'var').exists())
 def test_builder_patch_fails_closed_on_duplicate(self):
  import importlib.util
  spec=importlib.util.spec_from_file_location('pkg_android_build',ROOT/'ncrox-pkg-android-v2/pkg_android_build.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); (root/'output/ncrox-ci-work').mkdir(parents=True)
   (root/'output/ncrox-ci-work/native_hooks.py').write_text('already PkgRuntime;->configure(')
   (root/'output/ncrox-ci-work/build_combined.py').write_text('')
   with self.assertRaises(SystemExit): m.patch_runner(root)
if __name__=='__main__': unittest.main(verbosity=2)
