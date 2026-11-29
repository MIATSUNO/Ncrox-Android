#!/usr/bin/env bash
set -euo pipefail
ROOT="${1:?source root required}"
PLAN="$ROOT/output/ncrox-python-integration/overlay/PythonCliNativePlan.java"
ASSETS="$ROOT/output/ncrox-python-integration/overlay/PythonRuntimeAssets.java"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
python3 - "$TMP" <<'PY'
from pathlib import Path
import sys
r=Path(sys.argv[1])
files={
'android/content/pm/ApplicationInfo.java':'''package android.content.pm; public class ApplicationInfo { public String nativeLibraryDir; }''',
'android/content/res/AssetManager.java':'''package android.content.res; import java.io.*; import java.util.*; public class AssetManager { private final Map<String,byte[]> m=new HashMap<>(); public void put(String p,byte[] b){m.put(p,b);} public InputStream open(String p)throws IOException{byte[] b=m.get(p); if(b==null)throw new FileNotFoundException(p); return new ByteArrayInputStream(b);} }''',
'android/content/Context.java':'''package android.content; import java.io.*; import android.content.pm.*; import android.content.res.*; public class Context { private final File f; private final AssetManager a; private final ApplicationInfo i; public Context(File f,AssetManager a,ApplicationInfo i){this.f=f;this.a=a;this.i=i;} public File getFilesDir(){return f;} public AssetManager getAssets(){return a;} public ApplicationInfo getApplicationInfo(){return i;} }''',
'android/os/Process.java':'''package android.os; public class Process { public static int myPid(){return 42;} }''',
'android/system/ErrnoException.java':'''package android.system; public class ErrnoException extends Exception { public final int errno; public ErrnoException(int e){errno=e;} }''',
'android/system/OsConstants.java':'''package android.system; public class OsConstants { public static final int S_IFMT=0170000,S_IFLNK=0120000,ENOENT=2; }''',
'android/system/StructStat.java':'''package android.system; public class StructStat { public long st_mode; public StructStat(long m){st_mode=m;} }''',
'android/system/Os.java':'''package android.system; import java.nio.file.*; import java.io.*; public class Os { public static StructStat lstat(String p)throws ErrnoException{Path x=Paths.get(p); if(!Files.exists(x,LinkOption.NOFOLLOW_LINKS))throw new ErrnoException(OsConstants.ENOENT); return new StructStat(Files.isSymbolicLink(x)?OsConstants.S_IFLNK:0100000);} public static String readlink(String p)throws ErrnoException{try{return Files.readSymbolicLink(Paths.get(p)).toString();}catch(IOException e){throw new ErrnoException(1);}} public static void unlink(String p)throws ErrnoException{try{Files.delete(Paths.get(p));}catch(IOException e){throw new ErrnoException(1);}} public static void symlink(String a,String b)throws ErrnoException{try{Files.createSymbolicLink(Paths.get(b),Paths.get(a));}catch(IOException e){throw new ErrnoException(1);}} }''',
'org/ncrox/python/TestMain.java':r'''package org.ncrox.python;
import android.content.*; import android.content.pm.*; import android.content.res.*; import java.io.*; import java.nio.file.*; import java.security.*; import java.util.*; import java.lang.reflect.*;
public class TestMain {
 static void ok(boolean b,String m){if(!b)throw new AssertionError(m);} static void write(File f,String s)throws Exception{f.getParentFile().mkdirs();Files.write(f.toPath(),s.getBytes("UTF-8"));} static String sha(File f)throws Exception{byte[] d=MessageDigest.getInstance("SHA-256").digest(Files.readAllBytes(f.toPath()));StringBuilder b=new StringBuilder();for(byte x:d)b.append(String.format("%02x",x&255));return b.toString();}
 public static void main(String[] x)throws Exception{
  File base=Files.createTempDirectory("py-plan-test").toFile(), files=new File(base,"files"); files.mkdirs(); File runtime=new File(files,"ncrox-python/runtime-3.14.10");
  File std=new File(runtime,"lib/python3.14/os.py"), pip=new File(runtime,"lib/python3.14/site-packages/pip/__main__.py");write(std,"# authentic CPython layout fixture\n");write(pip,"# pip entry\n");
  File home=new File(files,"home");home.mkdirs(); File nd=new File(base,"lib");nd.mkdirs();File launcher=new File(nd,"libpython_exec.so"),python=new File(nd,"libpython3.14.so"),ext=new File(nd,"libncrox_pyext_math.so");write(launcher,"launcher");launcher.setExecutable(true);write(python,"python");write(ext,"extension");
  AssetManager a=new AssetManager();a.put("ncrox-python/python-cli-modules.tsv",("math.so\tlibncrox_pyext_math.so\t"+sha(ext)+"\tPyInit_math\n").getBytes("UTF-8"));
  ApplicationInfo info=new ApplicationInfo();info.nativeLibraryDir=nd.getAbsolutePath(); Context c=new Context(files,a,info);
  PythonCliNativePlan.Prepared p=PythonCliNativePlan.prepare(c,runtime,home);Map<String,String> env=p.environment();
  ok(new File(env.get("NCROX_PYTHON_HOME")).getCanonicalFile().equals(runtime.getCanonicalFile()),"prefix must equal the installed runtime root");
  ok(env.get("NCROX_PYTHON_STDLIB").equals(new File(runtime,"lib/python3.14").getCanonicalPath()),"stdlib path");
  ok(new File(env.get("NCROX_PYTHON_SITE"),"pip/__main__.py").isFile(),"pip layout");
  ok(new File(runtime,".ncrox-native-modules/math.so").getCanonicalFile().equals(ext.getCanonicalFile()),"extension link");
  File escaped=new File(base,"outside-prefix");escaped.mkdirs();boolean rejected=false;try{PythonCliNativePlan.requirePythonPrefix(runtime,escaped);}catch(IOException expected){rejected=true;}ok(rejected,"outside prefix must be rejected");
  File outsideRuntime=new File(base,"outside-runtime");outsideRuntime.mkdirs();rejected=false;try{PythonCliNativePlan.prepare(c,outsideRuntime,home);}catch(IllegalStateException expected){rejected=expected.getMessage().contains("app-private");}ok(rejected,"runtime outside app-private root must be rejected");
  // Trigger cleanup against an external sentinel through a directory symlink.
  File outside=new File(base,"external");outside.mkdirs();File sentinel=new File(outside,"keep.txt");write(sentinel,"must survive");File stage=new File(base,"stage");stage.mkdirs();Files.createSymbolicLink(new File(stage,"escape").toPath(),outside.toPath());
  Method rm=PythonRuntimeAssets.class.getDeclaredMethod("removeStage",File.class);rm.setAccessible(true);rm.invoke(null,stage);
  ok(sentinel.isFile()&&new String(Files.readAllBytes(sentinel.toPath()),"UTF-8").equals("must survive"),"symlink cleanup must preserve external sentinel");ok(!stage.exists(),"staging tree removed");
  System.out.println("PASS: prepare() authentic layout, os.py/pip/prefix/root; escape negatives; symlink sentinel survives");
 }
}'''
}
for name,body in files.items():
 p=r/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(body)
PY
mkdir -p "$TMP/classes"
javac -d "$TMP/classes" $(find "$TMP/android" -name '*.java') "$PLAN" "$ASSETS" "$TMP/org/ncrox/python/TestMain.java"
java -cp "$TMP/classes" org.ncrox.python.TestMain
