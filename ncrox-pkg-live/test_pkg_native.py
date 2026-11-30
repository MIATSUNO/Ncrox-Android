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
 def test_status_fail_closed(self):
  r=self.runpkg('status'); self.assertEqual(r.returncode,0); self.assertIn('authenticated=no',r.stdout); self.assertIn('repositories=none',r.stdout)
  r=self.runpkg('install','demo'); self.assertEqual(r.returncode,3); self.assertIn('disabled',r.stderr)
 def test_local_data_install_and_no_overwrite(self):
  with tempfile.TemporaryDirectory() as t:
   t=pathlib.Path(t); prefix=t/'prefix'; prefix.mkdir(); src=t/'sample'; src.write_bytes(b'opaque user data')
   r=self.runpkg('install-local','demo.tool','1.0.0',str(src),prefix=prefix); self.assertEqual(r.returncode,0,r.stderr)
   dst=prefix/'var/lib/satanachia/pkg-data/demo.tool/1.0.0/payload.bin'; self.assertEqual(dst.read_bytes(),src.read_bytes()); self.assertEqual(dst.stat().st_mode&0o777,0o600)
   r=self.runpkg('install-local','demo.tool','1.0.0',str(src),prefix=prefix); self.assertNotEqual(r.returncode,0)
   self.assertEqual(dst.read_bytes(),src.read_bytes())
   r=self.runpkg('list',prefix=prefix); self.assertIn('local-data-untrusted',r.stdout)
 def test_symlink_input_and_invalid_path_refused(self):
  with tempfile.TemporaryDirectory() as t:
   t=pathlib.Path(t); prefix=t/'prefix';prefix.mkdir();src=t/'target';src.write_text('no');ln=t/'link';ln.symlink_to(src)
   self.assertNotEqual(self.runpkg('install-local','demo','1',str(ln),prefix=prefix).returncode,0)
   self.assertNotEqual(self.runpkg('install-local','../escape','1',str(src),prefix=prefix).returncode,0)
if __name__=='__main__': unittest.main()
