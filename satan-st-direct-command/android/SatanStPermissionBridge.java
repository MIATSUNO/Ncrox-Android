package com.ncrox.satanachia;

import android.app.Activity;
import android.content.Intent;
import android.net.Credentials;
import android.net.LocalServerSocket;
import android.net.LocalSocket;
import android.net.Uri;
import android.os.Build;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.os.Process;
import android.provider.Settings;
import android.system.Os;
import android.util.Log;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Semaphore;
import java.util.concurrent.TimeUnit;

/** Fresh, OS-checked handoff from the typed command to the foreground Activity. */
public final class SatanStPermissionBridge {
    public static final String SOCKET_NAME = "ncrox.satanachia.satan-st.permission.v1";
    private static final String TAG = "SatanStBridge";
    private static final long REQUEST_TIMEOUT_SECONDS = 300;
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final Object LOCK = new Object();
    private static final Semaphore CLIENT_LIMIT = new Semaphore(4);
    private static volatile Activity resumedActivity;
    private static volatile Pending pending;
    private static volatile boolean serverStarted;

    private SatanStPermissionBridge() {}

    /** Lifecycle hook only; no view/button and no cached permission receipt. */
    public static void onActivityResumed(Activity activity) {
        if (activity == null) return;
        resumedActivity = activity;
        Pending request = pending;
        if (request != null && request.settingsWasOpened) {
            // The API result on this return is the sole grant authority.
            request.finish(isStoragePermissionGranted() ? "GRANTED\n" : "DENIED\n");
        }
        startServerOnce();
    }

    public static void onActivityPaused(Activity activity) {
        if (activity != null && resumedActivity == activity) resumedActivity = null;
    }

    public static void onActivityDestroyed(Activity activity) {
        onActivityPaused(activity);
    }

    private static boolean isStoragePermissionGranted() {
        try {
            return Build.VERSION.SDK_INT >= Build.VERSION_CODES.R
                    && Environment.isExternalStorageManager();
        } catch (RuntimeException | LinkageError e) {
            Log.w(TAG, "Could not verify current Android storage permission", e);
            return false;
        }
    }

    private static void startServerOnce() {
        synchronized (LOCK) {
            if (serverStarted) return;
            serverStarted = true;
        }
        Thread thread = new Thread(new Runnable() {
            @Override public void run() { serveForever(); }
        }, "satan-st-permission-socket");
        thread.setDaemon(true);
        thread.start();
    }

    private static void serveForever() {
        try (LocalServerSocket server = new LocalServerSocket(SOCKET_NAME)) {
            while (true) {
                final LocalSocket client = server.accept();
                if (!CLIENT_LIMIT.tryAcquire()) {
                    client.close();
                    continue;
                }
                try {
                    Thread worker = new Thread(new Runnable() {
                        @Override public void run() {
                            try { handle(client); }
                            finally { CLIENT_LIMIT.release(); }
                        }
                    }, "satan-st-permission-client");
                    worker.setDaemon(true);
                    worker.start();
                } catch (RuntimeException | Error e) {
                    CLIENT_LIMIT.release();
                    try { client.close(); } catch (IOException ignored) { }
                    throw e;
                }
            }
        } catch (IOException | RuntimeException e) {
            Log.e(TAG, "Permission socket unavailable; satan-st fails closed", e);
            synchronized (LOCK) { serverStarted = false; }
        }
    }

    private static void handle(LocalSocket client) {
        try (LocalSocket socket = client) {
            Credentials peer = socket.getPeerCredentials();
            if (peer == null || peer.getUid() != Process.myUid()) {
                write(socket.getOutputStream(), "DENIED\n");
                return;
            }
            socket.setSoTimeout(5000);
            InputStream input = socket.getInputStream();
            byte[] expected = "REQUEST_STORAGE_V1\n".getBytes(StandardCharsets.US_ASCII);
            boolean valid = true;
            for (byte value : expected) {
                int received = input.read();
                if (received < 0 || received != (value & 0xff)) { valid = false; break; }
            }
            if (!valid) {
                write(socket.getOutputStream(), "ERROR\n");
                return;
            }
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
                write(socket.getOutputStream(), "UNSUPPORTED\n");
                return;
            }
            // A live Android API check permits the already-granted case without stale state.
            if (isStoragePermissionGranted()) {
                write(socket.getOutputStream(), "GRANTED\n");
                return;
            }
            final Pending request = new Pending(socket.getOutputStream());
            synchronized (LOCK) {
                if (pending != null) {
                    write(socket.getOutputStream(), "BUSY\n");
                    return;
                }
                pending = request;
            }
            boolean posted = MAIN.post(new Runnable() {
                @Override public void run() { openSettingsForRequest(request); }
            });
            if (!posted || !request.done.await(REQUEST_TIMEOUT_SECONDS, TimeUnit.SECONDS))
                request.finish("TIMEOUT\n");
            synchronized (LOCK) { if (pending == request) pending = null; }
        } catch (Exception e) {
            Log.w(TAG, "Permission request failed closed", e);
        }
    }

    private static void openSettingsForRequest(Pending request) {
        Activity activity = resumedActivity;
        if (activity == null || activity.isFinishing() || activity.isDestroyed()) {
            request.finish("NO_ACTIVITY\n");
            return;
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            request.finish("UNSUPPORTED\n");
            return;
        }
        // Close the race where Settings was granted before this UI runnable executed.
        if (isStoragePermissionGranted()) {
            request.finish("GRANTED\n");
            return;
        }
        request.settingsWasOpened = true;
        try {
            Intent intent = new Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                    Uri.parse("package:" + activity.getPackageName()));
            activity.startActivity(intent);
        } catch (Exception | LinkageError e) {
            Log.w(TAG, "Could not open app-specific storage settings", e);
            request.finish("ERROR\n");
        }
    }

    private static void write(OutputStream output, String value) throws IOException {
        output.write(value.getBytes(StandardCharsets.US_ASCII));
        output.flush();
    }

    private static final class Pending {
        final OutputStream output;
        final CountDownLatch done = new CountDownLatch(1);
        volatile boolean settingsWasOpened;
        Pending(OutputStream output) { this.output = output; }
        synchronized void finish(String response) {
            if (done.getCount() == 0) return;
            try { write(output, response); }
            catch (IOException e) { Log.w(TAG, "Could not answer satan-st", e); }
            finally { done.countDown(); }
        }
    }

    /** Add the command alias to PATH, preserving Bash exe/cwd/argv and all existing env. */
    public static LinuxRuntime.Launch configureLaunch(Activity activity, LinuxRuntime.Launch original) {
        if (activity == null || original == null || original.env == null || original.args == null)
            throw new IllegalArgumentException("activity and complete launch required");
        try {
            File home = new File(activity.getFilesDir(), "home").getCanonicalFile();
            if (!home.isDirectory()) throw new IOException("private Bash home unavailable");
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
            if (!installCommand(home, nativeDir))
                Log.w(TAG, "satan-st alias not installed; existing files were preserved");
            File bin = new File(home, "bin").getCanonicalFile();
            boolean alreadyInPath = false;
            for (String part : currentPath.split(":", -1))
                if (part.equals(bin.getAbsolutePath())) alreadyInPath = true;
            String path = alreadyInPath || currentPath.length() == 0
                    ? (alreadyInPath ? currentPath : bin.getAbsolutePath())
                    : bin.getAbsolutePath() + ":" + currentPath;
            env.put("PATH", path);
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

    /** Install only a fresh alias; never replace any existing user entry. */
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
