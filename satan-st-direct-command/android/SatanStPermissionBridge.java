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
import android.util.Log;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.StandardOpenOption;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.attribute.PosixFilePermission;
import java.nio.file.attribute.PosixFilePermissions;
import java.util.EnumSet;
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
        if (request != null && request.settingsWasOpened && request.activityPausedAfterSettings) {
            // The API result after leaving Settings is the sole grant authority.
            request.finish(isStoragePermissionGranted() ? "GRANTED\n" : "DENIED\n");
        }
        startServerOnce();
    }

    public static void onActivityPaused(Activity activity) {
        if (activity != null && resumedActivity == activity) {
            resumedActivity = null;
            Pending request = pending;
            if (request != null && request.settingsWasOpened) request.activityPausedAfterSettings = true;
        }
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
        Pending request = null;
        try (LocalSocket socket = client) {
            Credentials peer = socket.getPeerCredentials();
            if (peer == null || peer.getUid() != Process.myUid()) {
                write(socket.getOutputStream(), "DENIED\n");
                return;
            }
            socket.setSoTimeout(5000);
            InputStream input = socket.getInputStream();
            byte[] expected = "REQUEST_STORAGE_V1\n".getBytes(StandardCharsets.US_ASCII);
            for (byte value : expected) {
                int received = input.read();
                if (received < 0 || received != (value & 0xff)) {
                    write(socket.getOutputStream(), "ERROR\n");
                    return;
                }
            }
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
                write(socket.getOutputStream(), "UNSUPPORTED\n");
                return;
            }
            if (isStoragePermissionGranted()) {
                write(socket.getOutputStream(), "GRANTED\n");
                return;
            }
            request = new Pending(socket.getOutputStream());
            synchronized (LOCK) {
                if (pending != null) {
                    write(socket.getOutputStream(), "BUSY\n");
                    return;
                }
                pending = request;
            }
            final Pending requestState = request;
            boolean posted = MAIN.post(new Runnable() {
                @Override public void run() { openSettingsForRequest(requestState); }
            });
            if (!posted || !request.done.await(REQUEST_TIMEOUT_SECONDS, TimeUnit.SECONDS))
                request.finish("TIMEOUT\n");
        } catch (Exception e) {
            Log.w(TAG, "Permission request failed closed", e);
            if (request != null) request.finish("ERROR\n");
        } finally {
            if (request != null) synchronized (LOCK) { if (pending == request) pending = null; }
        }
    }

    private static void openSettingsForRequest(Pending request) {
        synchronized (LOCK) {
            if (pending != request) {
                request.finish("TIMEOUT\n");
                return;
            }
        }
        Activity activity = resumedActivity;
        if (activity == null || activity.isFinishing() || activity.isDestroyed()) {
            request.finish("NO_ACTIVITY\n");
            return;
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            request.finish("UNSUPPORTED\n");
            return;
        }
        if (isStoragePermissionGranted()) {
            request.finish("GRANTED\n");
            return;
        }
        request.settingsWasOpened = true;
        request.activityPausedAfterSettings = false;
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
        volatile boolean activityPausedAfterSettings;
        Pending(OutputStream output) { this.output = output; }
        synchronized void finish(String response) {
            if (done.getCount() == 0) return;
            try { write(output, response); }
            catch (IOException e) { Log.w(TAG, "Could not answer satan-st", e); }
            finally { done.countDown(); }
        }
    }

    /** Safely add only the alias; any configuration failure leaves Bash launch unchanged. */
    public static LinuxRuntime.Launch configureLaunch(Activity activity, LinuxRuntime.Launch original) {
        if (activity == null || original == null || original.env == null || original.args == null)
            return original;
        try {
            // Check the original lexical path before any canonicalization; a symlinked
            // HOME must not be converted into an apparently safe target directory.
            File home = new File(activity.getFilesDir(), "home").getAbsoluteFile();
            if (!isSafeDirectory(home)) return original;
            LinkedHashMap<String, String> env = new LinkedHashMap<>();
            String homeValue = null;
            String pathValue = null;
            for (String item : original.env) {
                if (item == null) return original;
                int equals = item.indexOf('=');
                if (equals <= 0) return original;
                String key = item.substring(0, equals);
                String value = item.substring(equals + 1);
                if (env.containsKey(key)) return original;
                env.put(key, value);
                if ("HOME".equals(key)) homeValue = value;
                if ("PATH".equals(key)) pathValue = value;
            }
            // HOME may use only the canonical spelling or Android's fixed legacy app-data alias.
            // Whitelist the spelling before canonical resolution so arbitrary symlink-controlled
            // HOME paths are never followed. Android maps /data/data/<pkg> to /data/user/0/<pkg>.
            if (homeValue == null || pathValue == null) return original;
            File suppliedHome = new File(homeValue);
            String packageName = activity.getPackageName();
            String legacyHomePath = new File(new File("/data/data", packageName),
                    "files/home").getPath();
            String userZeroHomePath = new File(new File("/data/user/0", packageName),
                    "files/home").getPath();
            boolean canonicalHomeValue = homeValue.equals(home.getPath());
            boolean legacyHomeValue = homeValue.equals(legacyHomePath);
            boolean canonicalUserZeroHome = home.getPath().equals(userZeroHomePath);
            if (!suppliedHome.isAbsolute() || (!canonicalHomeValue && !legacyHomeValue)
                    || (legacyHomeValue && !canonicalUserZeroHome)
                    || !suppliedHome.getCanonicalFile().equals(home)
                    || !isSafePath(pathValue, home, packageName)) return original;

            File nativeDir = new File(activity.getApplicationInfo().nativeLibraryDir);
            if (!installCommand(home, nativeDir)) return original;
            boolean interactiveBash = isInteractiveBashLaunch(original, nativeDir);
            if (!installShellCommands(home, nativeDir)) return original;
            // Do not canonicalize PATH entries or HOME/bin here: canonical resolution would
            // follow arbitrary PATH symlinks. The native installer independently uses openat
            // with O_NOFOLLOW for HOME/bin; append its canonical-parent spelling only.
            env.put("HOME", home.getPath());
            String binPath = new File(home, "bin").getAbsolutePath();
            String legacyBinPath = new File(suppliedHome, "bin").getPath();
            boolean pathHasBin = false;
            for (String part : pathValue.split(":", -1))
                if (part.equals(binPath) || part.equals(legacyBinPath)) pathHasBin = true;
            // Only the verified interactive Bash PTY receives this prompt.
            if (interactiveBash) env.put("PS1", "0───────~$[ ");
            // Append without changing command resolution order.
            if (!pathHasBin) env.put("PATH", pathValue + ":" + binPath);
            if (pathHasBin && canonicalHomeValue && !interactiveBash) return original;
            String[] envp = new String[env.size()];
            int index = 0;
            for (Map.Entry<String, String> entry : env.entrySet())
                envp[index++] = entry.getKey() + "=" + entry.getValue();
            return new LinuxRuntime.Launch(original.exe, original.cwd, original.args.clone(), envp);
        } catch (Exception | LinkageError e) {
            Log.w(TAG, "Could not configure satan-st; Bash launch inputs remain untouched", e);
            return original;
        }
    }

    /** Called at the foreground PTY handoff; explicit command/script modes are excluded. */
    private static boolean isInteractiveBashLaunch(LinuxRuntime.Launch launch, File nativeDir) {
        if (launch == null || launch.exe == null || launch.args == null) return false;
        try {
            File bash = new File(nativeDir, "libbash.so").getAbsoluteFile();
            File executable = new File(launch.exe);
            if (Files.isSymbolicLink(bash.toPath()) || !bash.isFile() || !bash.canExecute()
                    || !bash.getCanonicalFile().equals(bash) || !executable.isAbsolute()
                    || !executable.getCanonicalFile().equals(bash)) return false;
            for (int i=0; i<launch.args.length; i++) {
                String arg=launch.args[i];
                if (arg == null || arg.equals("-c") || arg.equals("-s")
                        || arg.equals("--command") || arg.startsWith("--command=")) return false;
                if (arg.startsWith("-") && !arg.startsWith("--") && arg.length()>1
                        && arg.indexOf('c',1)>=0) return false;
                if (!arg.startsWith("-") && !(i==0 && (arg.equals("bash")
                        || arg.equals("libbash.so") || arg.endsWith("/libbash.so"))) return false;
            }
            return true;
        } catch (Exception | LinkageError e) { return false; }
    }

    /** Installs only absent commands below the already-validated private HOME/bin. */
    private static boolean installShellCommands(File home, File nativeDir) {
        try {
            File bin=new File(home, "bin").getCanonicalFile();
            if (!isSafeDirectory(bin) || !bin.getParentFile().equals(home)) return false;
            File bash=new File(nativeDir, "libbash.so").getAbsoluteFile();
            if (Files.isSymbolicLink(bash.toPath()) || !isArm64Pie(bash)
                    || !bash.getCanonicalFile().equals(bash)) return false;
            File alias=new File(bin, "bash");
            if (Files.exists(alias.toPath(), LinkOption.NOFOLLOW_LINKS)) {
                if (!Files.isSymbolicLink(alias.toPath()) || !alias.getCanonicalFile().equals(bash)) return false;
            } else {
                try { Files.createSymbolicLink(alias.toPath(), bash.toPath()); }
                catch (FileAlreadyExistsException raced) {
                    if (!Files.isSymbolicLink(alias.toPath()) || !alias.getCanonicalFile().equals(bash)) return false;
                }
            }
            return ensureFallback(bin, "clear", "#!/system/bin/sh" + ((char)10)
                    + "printf '\\033[H\\033[2J'" + ((char)10))
                    && ensureFallback(bin, "ls", "#!/system/bin/sh" + ((char)10)
                    + "exec /system/bin/ls \"$@\"" + ((char)10));
        } catch (Exception | LinkageError e) {
            Log.w(TAG, "Could not install shell conveniences; existing files were preserved", e);
            return false;
        }
    }

    private static boolean ensureFallback(File bin, String name, String body) throws IOException {
        File file=new File(bin,name);
        if (Files.exists(file.toPath(), LinkOption.NOFOLLOW_LINKS)) return true;
        boolean created=false;
        try {
            Files.createFile(file.toPath(), PosixFilePermissions.asFileAttribute(EnumSet.of(
                    PosixFilePermission.OWNER_READ, PosixFilePermission.OWNER_WRITE,
                    PosixFilePermission.OWNER_EXECUTE)));
            created=true;
            Files.write(file.toPath(), body.getBytes(StandardCharsets.UTF_8),
                    StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS);
            return !Files.isSymbolicLink(file.toPath()) && file.isFile() && file.canExecute();
        } catch (FileAlreadyExistsException raced) { return true; }
        catch (IOException | RuntimeException | LinkageError e) {
            if (created && !Files.isSymbolicLink(file.toPath()))
                try { Files.deleteIfExists(file.toPath()); } catch (IOException ignored) { }
            throw e;
        }
    }

    private static boolean isSafeDirectory(File directory) throws IOException {
        return directory.isDirectory() && !Files.isSymbolicLink(directory.toPath())
                && directory.getCanonicalFile().equals(directory.getAbsoluteFile());
    }

    /**
     * Preserve the original canonical-path rule, with one narrow exception for the exact
     * PythonBootstrap /data/data/<package>/files/home/.local/bin entry on Android user 0.
     */
    private static boolean isSafePath(String path, File canonicalHome, String packageName)
            throws IOException {
        if (path.length() == 0) return false;
        File home = canonicalHome.getAbsoluteFile();
        File localBin = new File(home, ".local/bin").getAbsoluteFile();
        boolean canonicalLocalBin = localBin.getCanonicalFile().equals(localBin);
        String expectedUserZeroHome = new File(new File("/data/user/0", packageName),
                "files/home").getPath();
        boolean homeIsUserZero = home.getPath().equals(expectedUserZeroHome);
        String legacyLocalBinPath = new File(
                new File(new File("/data/data", packageName), "files/home"),
                ".local/bin").getPath();
        boolean exactLegacyLocalBin = homeIsUserZero && canonicalLocalBin
                && new File(legacyLocalBinPath).getCanonicalFile().equals(localBin);

        for (String part : path.split(":", -1)) {
            if (part.length() == 0 || part.indexOf('\0') >= 0) return false;
            File entry = new File(part);
            if (!entry.isAbsolute()) return false;
            if (part.equals(legacyLocalBinPath)) {
                if (!exactLegacyLocalBin) return false;
            } else if (!entry.getCanonicalFile().equals(entry.getAbsoluteFile())) {
                return false;
            }
        }
        return true;
    }

    private static boolean isArm64Pie(File file) {
        if (!file.isFile() || !file.canExecute() || Files.isSymbolicLink(file.toPath())) return false;
        try (FileInputStream input = new FileInputStream(file)) {
            byte[] header = new byte[20];
            int offset = 0;
            while (offset < header.length) {
                int count = input.read(header, offset, header.length - offset);
                if (count < 0) return false;
                offset += count;
            }
            return (header[0] & 255) == 0x7f && header[1] == 'E' && header[2] == 'L'
                    && header[3] == 'F' && header[4] == 2 && header[5] == 1
                    && header[16] == 3 && header[17] == 0
                    && (header[18] & 255) == 183 && header[19] == 0;
        } catch (IOException e) {
            return false;
        }
    }

    private static boolean runNative(File executable, String... arguments) {
        java.lang.Process process = null;
        try {
            String[] command = new String[arguments.length + 1];
            command[0] = executable.getAbsolutePath();
            System.arraycopy(arguments, 0, command, 1, arguments.length);
            process = new ProcessBuilder(command).redirectErrorStream(true).start();
            if (!process.waitFor(3, TimeUnit.SECONDS)) {
                process.destroyForcibly();
                return false;
            }
            try (InputStream output = process.getInputStream()) {
                byte[] buffer = new byte[256];
                int total = 0;
                int count;
                while ((count = output.read(buffer)) >= 0) {
                    total += count;
                    if (total > 4096) return false;
                }
            }
            return process.exitValue() == 0;
        } catch (Exception | LinkageError e) {
            if (process != null) process.destroyForcibly();
            return false;
        }
    }

    /** Create only a fresh, verified symlink via the helper's openat/symlinkat path. */
    public static boolean installCommand(File home, File nativeLibraryDir) {
        if (home == null || nativeLibraryDir == null) return false;
        try {
            File canonicalHome = home.getCanonicalFile();
            File canonicalNativeDir = nativeLibraryDir.getCanonicalFile();
            if (!isSafeDirectory(canonicalHome) || !isSafeDirectory(canonicalNativeDir)
                    || !canonicalHome.equals(home.getAbsoluteFile())
                    || !canonicalNativeDir.equals(nativeLibraryDir.getAbsoluteFile())) return false;
            File nativeCommand = new File(canonicalNativeDir, "libsatan-st.so").getAbsoluteFile();
            if (!nativeCommand.getCanonicalFile().equals(nativeCommand) || !isArm64Pie(nativeCommand))
                return false;
            // Detects extractNativeLibs/noexec/ELF-loader failures without touching the terminal launch.
            if (!runNative(nativeCommand, "--self-check")) return false;
            if (!runNative(nativeCommand, "--install-alias", canonicalHome.getPath(), nativeCommand.getPath()))
                return false;
            File bin = new File(canonicalHome, "bin");
            File command = new File(bin, "satan-st");
            return isSafeDirectory(bin) && Files.isSymbolicLink(command.toPath())
                    && command.getCanonicalFile().equals(nativeCommand);
        } catch (Exception | LinkageError e) {
            Log.w(TAG, "Could not install satan-st; existing files were preserved", e);
            return false;
        }
    }
}
