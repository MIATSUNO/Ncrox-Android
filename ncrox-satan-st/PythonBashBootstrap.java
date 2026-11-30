package org.ncrox.python;

import android.content.Context;
import com.ncrox.satanachia.LinuxRuntime;
import com.ncrox.satanachia.NativeBashRuntime;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * App-start hook for the existing native Bash PTY. The PTY shell is explicitly
 * interactive, but not Bash's login-shell mode: this private rc file sources the
 * user's first login profile once, then applies the app integration. This is
 * necessary because Bash does not read --rcfile for an interactive login shell.
 */
public final class PythonBashBootstrap {
    private PythonBashBootstrap() {}

    public static LinuxRuntime.Launch launch(Context context, LinuxRuntime.Launch original) {
        if (context == null || original == null) throw new IllegalArgumentException("context/launch required");
        LinuxRuntime.Launch bash = NativeBashRuntime.launch(context, original);
        File home = new File(bash.cwd);
        File runtime = PythonRuntimeAssets.install(context);
        PythonCliNativePlan.Prepared prepared = PythonCliNativePlan.prepare(context, runtime, home);
        String packageName = context.getPackageName();
        if (packageName == null || !packageName.matches("[A-Za-z0-9_]+(\\.[A-Za-z0-9_]+)+"))
            throw new IllegalStateException("Cannot identify the installed app package for satan-st");
        String satanSt = readSatanSt(context);
        File rcDir = new File(context.getFilesDir(), "ncrox-python/bashrc.d");
        File rc = installRcFile(rcDir, prepared.bashInit(), packageName, satanSt);

        LinkedHashMap<String,String> env = new LinkedHashMap<>();
        for (String item : bash.env) {
            int p = item.indexOf('=');
            if (p > 0) env.put(item.substring(0, p), item.substring(p + 1));
        }
        env.putAll(prepared.environment());
        String priorPath = env.get("PATH");
        if (priorPath == null || priorPath.isEmpty()) priorPath = "/system/bin:/system/xbin";
        env.put("PATH", new File(new File(home, ".local"), "bin").getAbsolutePath() + ":" + priorPath);
        String[] envp = new String[env.size()]; int i = 0;
        for (Map.Entry<String,String> e : env.entrySet()) envp[i++] = e.getKey() + "=" + e.getValue();

        // Keep profile loading deterministic and avoid dropping PATH, Git, or other
        // integrations from NativeBashRuntime/prepared.environment().
        String[] args = new String[] { bash.exe, "--noprofile", "--rcfile", rc.getAbsolutePath(), "-i" };
        return new LinuxRuntime.Launch(bash.exe, bash.cwd, args, envp);
    }

    private static String readSatanSt(Context context) {
        try (InputStream in = context.getAssets().open("ncrox-python/bash/satan-st");
             ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[4096];
            int count;
            while ((count = in.read(buffer)) != -1) out.write(buffer, 0, count);
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        } catch (Exception e) {
            throw new IllegalStateException("Cannot load satan-st Bash function: " + e.getMessage(), e);
        }
    }

    private static File installRcFile(File directory, String init, String packageName, String satanSt) {
        File rc = null;
        try {
            if (!directory.isDirectory() && !directory.mkdirs())
                throw new java.io.IOException("cannot create private Bash config directory");
            if (!directory.isDirectory()) throw new java.io.IOException("private Bash config path is not a directory");
            // createTempFile reserves a unique, private app-owned path atomically. Never
            // rename over a prior rc, a user dotfile, or a colliding concurrent launch.
            rc = File.createTempFile("bashrc-", ".bash", directory);
            StringBuilder body = new StringBuilder();
            body.append("# Ncrox private interactive startup; user login profile is sourced first.\n")
                .append("for _ncrox_f in \"$HOME/.bash_profile\" \"$HOME/.bash_login\" \"$HOME/.profile\"; do\n")
                .append("  if [ -r \"$_ncrox_f\" ]; then . \"$_ncrox_f\"; break; fi\n")
                .append("done\nunset _ncrox_f\n")
                .append(init).append("\n")
                .append("# Package id is supplied by Android; validated before interpolation.\n")
                .append("export SATAN_ST_PACKAGE='").append(packageName).append("'\n")
                .append(satanSt).append("\n");
            try (FileOutputStream out = new FileOutputStream(rc)) {
                out.write(body.toString().getBytes(StandardCharsets.UTF_8));
                out.getFD().sync();
            }
            return rc;
        } catch (Exception e) {
            if (rc != null) rc.delete();
            throw new IllegalStateException("Cannot prepare native Python Bash integration: " + e.getMessage(), e);
        }
    }
}
