package org.ncrox.pkg;

import android.content.Context;
import com.ncrox.satanachia.LinuxRuntime;
import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Map;

/** Installs a data-only pkg command in Bash's inherited-function environment. */
public final class PkgRuntime {
    private static final String NATIVE_NAME = "libncrox_pkg.so";
    private static final String FN_KEY = "BASH_FUNC_pkg%%";
    private static final String FN_VALUE = "() { \"$NCROX_PKG_NATIVE\" \"$@\"; }";

    private PkgRuntime() {}

    public static LinuxRuntime.Launch configure(Context context, LinuxRuntime.Launch launch) throws IOException {
        if (context == null || launch == null || launch.env == null || launch.cwd == null)
            throw new IOException("pkg setup: missing Bash launch context");
        File app = context.getFilesDir().getCanonicalFile();
        File home = new File(launch.cwd).getCanonicalFile();
        if (!home.isDirectory() || !inside(app, home)) throw new IOException("pkg setup: Bash HOME outside app files");
        File prefix = new File(home, ".local");
        if (!prefix.exists() && !prefix.mkdir()) throw new IOException("pkg setup: cannot create app-private PREFIX");
        if (!prefix.isDirectory() || !inside(home, prefix.getCanonicalFile())) throw new IOException("pkg setup: unsafe PREFIX");
        File libDir = new File(context.getApplicationInfo().nativeLibraryDir).getCanonicalFile();
        File nativePkg = new File(libDir, NATIVE_NAME);
        if (!nativePkg.isFile() || !nativePkg.canExecute() || !nativePkg.getCanonicalFile().getParentFile().equals(libDir))
            throw new IOException("pkg setup: packaged executable missing/non-executable");

        Map<String,String> env = new HashMap<>();
        for (String item : launch.env) {
            int at = item.indexOf('=');
            if (at > 0) env.put(item.substring(0, at), item.substring(at + 1));
        }
        env.put("PREFIX", prefix.getAbsolutePath());
        env.put("NCROX_PKG_NATIVE", nativePkg.getAbsolutePath());
        env.put(FN_KEY, FN_VALUE);
        ArrayList<String> entries = new ArrayList<>();
        for (Map.Entry<String,String> e : env.entrySet()) entries.add(e.getKey() + "=" + e.getValue());
        String[] resultEnv = entries.toArray(new String[0]);
        return new LinuxRuntime.Launch(launch.exe, launch.cwd, launch.args.clone(), resultEnv);
    }

    private static boolean inside(File parent, File child) throws IOException {
        String p = parent.getCanonicalPath();
        String c = child.getCanonicalPath();
        return c.equals(p) || c.startsWith(p + File.separator);
    }
}
