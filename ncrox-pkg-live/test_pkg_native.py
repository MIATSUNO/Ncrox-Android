import os, pathlib, subprocess, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parent
class PkgNative(unittest.TestCase):
 @classmethod
 def setUpClass(c):
  c.tmp=tempfile.TemporaryDirectory(); c.bin=pathlib.Path(c.tmp.name)/'pkg-native'
  subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-O2',str(ROOT/'pkg.c'),'-o',str(c.bin)],check=True)
 @classmethod
 def tearDownClass(c): c.tmp.cleanup()
 def runpkg(self,*args,prefix=None):
  env=os.environ.copy()
  if prefix is not None: env['PREFIX']=str(prefix)
  else: env.pop('PREFIX',None)
  return subprocess.run([str(self.bin),*args],env=env,text=True,capture_output=True)
 def test_help_status_list_are_diagnostic_and_read_only(self):
  with tempfile.TemporaryDirectory() as t:
   prefix=pathlib.Path(t)/'prefix'; prefix.mkdir()
   self.assertEqual(self.runpkg('help').returncode,0)
   r=self.runpkg('status',prefix=prefix); self.assertEqual(r.returncode,0); self.assertIn('authenticated=no',r.stdout); self.assertIn('local_write=disabled',r.stdout)
   r=self.runpkg('list',prefix=prefix); self.assertEqual(r.returncode,0); self.assertIn('No managed packages',r.stdout)
   self.assertFalse((prefix/'var').exists(),'list must not create package directories')
 def test_remote_and_local_install_fail_closed(self):
  with tempfile.TemporaryDirectory() as t:
   src=pathlib.Path(t)/'sample';src.write_text('harmless')
   r=self.runpkg('install','demo'); self.assertEqual(r.returncode,3);self.assertIn('disabled',r.stderr)
   r=self.runpkg('install-local','demo','1.0',str(src));self.assertEqual(r.returncode,3);self.assertIn('disabled',r.stderr)
   self.assertFalse((pathlib.Path(t)/'prefix').exists())
if __name__=='__main__': unittest.main()
