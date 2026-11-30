import os, pathlib, shutil, subprocess, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
HERE=pathlib.Path(__file__).resolve().parent
class Integration(unittest.TestCase):
 def test_read_only_front_end_builds_and_reports_fail_closed(self):
  cc=shutil.which('cc')
  if not cc: self.skipTest('host compiler unavailable')
  with tempfile.TemporaryDirectory() as td:
   exe=pathlib.Path(td)/'pkg'
   subprocess.run([cc,'-std=c11','-Wall','-Wextra','-Werror','-O2','-DPKG_CATALOG_SHA256="'+'0'*64+'"',str(HERE/'pkg_android_entry.c'),'-o',str(exe)],check=True)
   prefix=pathlib.Path(td)/'prefix'; prefix.mkdir(); env=os.environ.copy(); env['PREFIX']=str(prefix)
   for command, expected in [('abi','x86_64'),('status','executable_install=disabled'),('list','No installed packages.')]:
    p=subprocess.run([str(exe),command],env=env,text=True,capture_output=True)
    self.assertEqual(p.returncode,0,p.stderr); self.assertIn(expected,p.stdout)
   for command in [('install','x','1','/tmp/x'),('remove','x','1')]:
    p=subprocess.run([str(exe),*command],env=env,text=True,capture_output=True)
    self.assertEqual(p.returncode,3); self.assertIn('disabled',p.stderr)
   self.assertFalse((pathlib.Path(td)/'prefix'/'libexec').exists())
 def test_java_exports_function_and_extracted_lib_only(self):
  s=(HERE/'PkgRuntime.java').read_text()
  self.assertIn('BASH_FUNC_pkg%%',s); self.assertIn('nativeLibraryDir',s); self.assertIn('NCROX_PKG_NATIVE',s)
  self.assertNotIn('getFilesDir(), NATIVE_NAME',s)
 def test_builder_patch_is_fail_closed_on_duplicate(self):
  import importlib.util
  spec=importlib.util.spec_from_file_location('pkg_android_build',HERE/'pkg_android_build.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
  with tempfile.TemporaryDirectory() as td:
   root=pathlib.Path(td); work=root/'output/ncrox-ci-work'; work.mkdir(parents=True)
   (work/'native_hooks.py').write_text('already PkgRuntime;->configure('); (work/'build_combined.py').write_text('')
   with self.assertRaises(SystemExit): m.patch_runner(root)
if __name__=='__main__': unittest.main(verbosity=2)
