package com.ncrox.satanachia;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.provider.Settings;
import android.system.Os;
import android.util.Log;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.Toast;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

/** Explicit user-triggered all-files-access flow and fail-closed permission receipt. */
public final class SatanStPermissionBridge {
    private static final String TAG = "SatanStBridge";
    private static final String STATE = "permission.state";
    private SatanStPermissionBridge() {}

    /** Called only from the Activity lifecycle; it never launches a permission screen. */
    public static void onActivityResumed(Activity activity) {
        if (activity == null) return;
        try {
            boolean granted = Build.VERSION.SDK_INT >= Build.VERSION_CODES.R
                    && Environment.isExternalStorageManager();
            writeState(activity, granted);
        } catch (Exception | LinkageError e) {
            Log.w(TAG, "Could not verify storage permission; satan-st remains disabled", e);
        }
    }

    /** Add a visible action to the terminal UI; permission is requested only after a tap. */
    public static void addPermissionButton(final Activity activity, LinearLayout container) {
        if (activity == null || container == null) return;
        Button button = new Button(activity);
        button.setText("Permissão de armazenamento");
        button.setAllCaps(false);
        button.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View view) { requestFromUser(activity); }
        });
        container.addView(button);
    }

    private static void requestFromUser(final Activity activity) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            Toast.makeText(activity, "Permissão de armazenamento não suportada nesta versão.", Toast.LENGTH_LONG).show();
            return;
        }
        if (Environment.isExternalStorageManager()) {
            onActivityResumed(activity);
            Toast.makeText(activity, "Permissão já concedida. Execute satan-st no terminal.", Toast.LENGTH_LONG).show();
            return;
        }
        new AlertDialog.Builder(activity)
                .setTitle("Acesso ao armazenamento")
                .setMessage("O comando satan-st cria um link para o armazenamento compartilhado. A permissão especial só será aberta se você confirmar; o link não substitui nenhum arquivo existente.")
                .setNegativeButton("Cancelar", null)
                .setPositiveButton("Abrir configurações", (dialog, which) -> {
                    try {
                        Intent intent = new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                                Uri.parse("package:" + activity.getPackageName()));
                        activity.startActivity(intent);
                    } catch (Exception | LinkageError e) {
                        Log.w(TAG, "Could not open app-specific storage settings", e);
                        Toast.makeText(activity, "Não foi possível abrir as configurações.", Toast.LENGTH_LONG).show();
                    }
                }).show();
    }

    private static File privateHome(Activity activity) throws Exception {
        File root = activity.getFilesDir().getCanonicalFile();
        File home = new File(root, "home");
        if (!home.exists() && !home.mkdir()) throw new java.io.IOException("private home unavailable");
        if (!home.isDirectory() || !home.getCanonicalFile().equals(home.getAbsoluteFile())
                || !home.getCanonicalFile().getParentFile().equals(root))
            throw new java.io.IOException("private home is not a plain app directory");
        return home;
    }

    private static File stateDir(Activity activity) throws Exception {
        File home = privateHome(activity);
        File dir = new File(home, ".satan-st-bridge");
        if (!dir.exists() && !dir.mkdir()) throw new java.io.IOException("bridge directory unavailable");
        if (!dir.isDirectory() || !dir.getCanonicalFile().equals(dir.getAbsoluteFile())
                || !dir.getCanonicalFile().getParentFile().equals(home))
            throw new java.io.IOException("bridge directory is not a plain private directory");
        return dir;
    }

    private static void writeState(Activity activity, boolean granted) throws Exception {
        File dir = stateDir(activity);
        File destination = new File(dir, STATE);
        if (destination.exists() && !destination.getCanonicalFile().equals(destination.getAbsoluteFile()))
            throw new java.io.IOException("permission state is not a plain app-private file");
        File temp = File.createTempFile("permission-state-", ".tmp", dir);
        try {
            byte[] bytes = (granted ? "GRANTED\n" : "DENIED\n").getBytes(StandardCharsets.US_ASCII);
            try (FileOutputStream out = new FileOutputStream(temp)) {
                out.write(bytes);
                out.getFD().sync();
            }
            if (!temp.renameTo(destination)) throw new java.io.IOException("atomic permission state update failed");
        } finally {
            if (temp.exists()) temp.delete();
        }
    }

    /**
     * Add an app-private command directory and advisory permission-state path to a launch.
     * The state file is not an authorization boundary: the native helper runs as this same
     * app UID, so Android's own storage permission enforcement remains authoritative.
     * Bash argv/cwd/exe, including its real --login startup, are preserved.
     */
    public static LinuxRuntime.Launch configureLaunch(Activity activity, LinuxRuntime.Launch original) {
        if (activity == null || original == null || original.env == null || original.args == null)
            throw new IllegalArgumentException("activity and complete launch required");
        try {
            File home = new File(activity.getFilesDir(), "home").getCanonicalFile();
            if (!home.isDirectory()) throw new java.io.IOException("private Bash home unavailable");
            String currentHome = null;
            String currentPath = "";
            LinkedHashMap<String, String> env = new LinkedHashMap<>();
            for (String item : original.env) {
                int equals = item.indexOf('=');
                if (equals <= 0) throw new IllegalArgumentException("malformed launch environment entry");
                String key = item.substring(0, equals);
                String value = item.substring(equals + 1);
                if ("HOME".equals(key)) currentHome = value;
                if ("PATH".equals(key)) currentPath = value;
                env.put(key, value);
            }
            if (currentHome != null && (!new File(currentHome).isAbsolute()
                    || !new File(currentHome).getCanonicalFile().equals(home)))
                throw new IllegalStateException("Bash HOME differs from app-private home");
            env.put("HOME", home.getAbsolutePath());

            File nativeDir = new File(activity.getApplicationInfo().nativeLibraryDir);
            if (!installCommand(home, nativeDir)) {
                Log.w(TAG, "satan-st alias not installed; existing files were preserved");
                return original;
            }
            File bin = new File(home, "bin").getCanonicalFile();
            boolean alreadyInPath = false;
            for (String part : currentPath.split(":", -1))
                if (part.equals(bin.getAbsolutePath())) alreadyInPath = true;
            String path = alreadyInPath || currentPath.length() == 0
                    ? (alreadyInPath ? currentPath : bin.getAbsolutePath())
                    : bin.getAbsolutePath() + ":" + currentPath;
            env.put("PATH", path);
            File state = new File(new File(home, ".satan-st-bridge"), STATE).getAbsoluteFile();
            env.put("SATAN_ST_PERMISSION_FILE", state.getAbsolutePath());

            String[] envp = new String[env.size()];
            int index = 0;
            for (Map.Entry<String, String> entry : env.entrySet())
                envp[index++] = entry.getKey() + "=" + entry.getValue();
            return new LinuxRuntime.Launch(original.exe, original.cwd, original.args.clone(), envp);
        } catch (Exception | LinkageError e) {
            Log.w(TAG, "Could not configure satan-st; Bash launch inputs remain untouched", e);
            if (e instanceof RuntimeException) throw (RuntimeException) e;
            throw new IllegalStateException("satan-st launch configuration failed closed", e);
        }
    }

    /** Create only a fresh alias; any pre-existing path is preserved, never overwritten. */
    public static boolean installCommand(File home, File nativeLibraryDir) {
        if (home == null || nativeLibraryDir == null) return false;
        try {
            File canonicalHome = home.getCanonicalFile();
            if (!canonicalHome.isDirectory() || !canonicalHome.equals(home.getAbsoluteFile())) return false;
            File bin = new File(canonicalHome, "bin");
            if (!bin.exists() && !bin.mkdir()) return false;
            if (!bin.isDirectory() || !bin.getCanonicalFile().equals(bin.getAbsoluteFile())) return false;
            File command = new File(bin, "satan-st");
            File nativeCommand = new File(nativeLibraryDir.getCanonicalFile(), "libsatan-st.so");
            if (!nativeCommand.isFile() || !nativeCommand.canExecute()) return false;
            if (command.exists() || java.nio.file.Files.isSymbolicLink(command.toPath()))
                return java.nio.file.Files.isSymbolicLink(command.toPath())
                        && command.getCanonicalFile().equals(nativeCommand.getCanonicalFile());
            Os.symlink(nativeCommand.getAbsolutePath(), command.getAbsolutePath());
            return java.nio.file.Files.isSymbolicLink(command.toPath())
                    && command.getCanonicalFile().equals(nativeCommand.getCanonicalFile());
        } catch (Exception | LinkageError e) {
            Log.w(TAG, "Could not install command alias; existing files were preserved", e);
            return false;
        }
    }
}
