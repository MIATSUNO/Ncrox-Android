import os, tempfile, unittest
from pathlib import Path
PKG='org.ncrox.parallel126'
def canon(p): return Path(os.path.realpath(p))
def old(p): return p.is_dir() and not p.is_symlink() and canon(p)==p.absolute()
def fixed(p, root):
 u=root/'data/user/0'/PKG/'files'; l=root/'data/data'/PKG/'files'; p=p.absolute()
 if p not in (u,l) or not p.is_dir(): return None
 c=canon(p)
 return c if c in (u,l) and not c.is_symlink() and c.is_dir() else None
def launch(p, home, path, root, patched):
 f=fixed(p,root) if patched else (p.absolute() if old(p) else None)
 if f is None:return False
 h=f/'home'; legacy=root/'data/data'/PKG/'files/home'
 if home not in (str(h),str(legacy)) or canon(home)!=h:return False
 lb=h/'.local/bin'; ll=root/'data/data'/PKG/'files/home/.local/bin'
 for e in path.split(':'):
  if not Path(e).is_absolute():return False
  if e in (str(lb),str(ll)):
   if canon(e)!=lb:return False
  elif canon(e)!=Path(e):return False
 return (f/'git-native-runtime-v1/bin').is_dir() and lb.is_dir()
class Regression(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); self.r=Path(self.tmp.name); self.f=self.r/'data/user/0'/PKG/'files'; self.h=self.f/'home'
  (self.h/'.local/bin').mkdir(parents=True); (self.f/'git-native-runtime-v1/bin').mkdir(parents=True)
  alias=self.r/'data/data'/PKG; alias.parent.mkdir(parents=True); alias.symlink_to(self.r/'data/user/0'/PKG,target_is_directory=True)
 def tearDown(self): self.tmp.cleanup()
 def test_screenshot_environment_legacy_filesdir(self):
  p=self.r/'data/data'/PKG/'files'; home=str(p/'home')
  path=':'.join((str(self.f/'git-native-runtime-v1/bin'),str(self.h/'.local/bin'),'/system/bin'))
  self.assertFalse(old(p)); self.assertFalse(launch(p,home,path,self.r,False)); self.assertTrue(launch(p,home,path,self.r,True))
  # The exact legacy PATH spelling is also accepted only when it resolves to this HOME.
  legacy_path=path.replace(str(self.h/'.local/bin'),str(self.r/'data/data'/PKG/'files/home/.local/bin'))
  self.assertTrue(launch(p,home,legacy_path,self.r,True))
 def test_unrelated_symlink_and_home_rejected(self):
  out=self.r/'outside'; out.mkdir(); link=self.r/'data/user/0'/PKG/'evil'; link.symlink_to(out,target_is_directory=True)
  self.assertFalse(launch(self.f,str(self.h),str(link)+':'+str(self.h/'.local/bin'),self.r,True))
  self.assertFalse(launch(self.f,str(out),'/system/bin',self.r,True))
if __name__=='__main__': unittest.main(verbosity=2)
