package com.ncrox.satanachia;

import android.content.Context;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.channels.SeekableByteChannel;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

/** One-time, non-blocking initial checkout using the already packaged Bionic Git. */
final class InitialCloneRuntime {
    static final String REPOSITORY = "https://github.com/N3CR0-X/ncrox.git";
    static final String DESTINATION = "ncrox";
    static final String LOG_NAME = "ncrox-initial-clone.log";
    static final String ATTEMPT_FILE = "ncrox-initial-clone-attempts";
    static final int MAX_ATTEMPTS = 3;
    static final long TIMEOUT_MS = 10L * 60L * 1000L;
    private static final long KILL_GRACE_MS = 2000L;
    private static final int MAX_LOG_BYTES = 256 * 1024;
    private static final AtomicBoolean SCHEDULED = new AtomicBoolean(false);

    interface ProcessStarter {
        Process start(List<String> command, File cwd, Map<String, String> environment) throws IOException;
    }

    private static final ProcessStarter SYSTEM_STARTER = new ProcessStarter() {
        @Override public Process start(List<String> command, File cwd, Map<String, String> environment) throws IOException {
            ProcessBuilder builder = new ProcessBuilder(command);
            builder.directory(cwd);
            builder.environment().clear();
            builder.environment().putAll(environment);
            builder.redirectErrorStream(true);
            return builder.start();
        }
    };

    private InitialCloneRuntime() {}

    /** Called during setup only to enqueue work; it never waits for Git or network I/O. */
    static void schedule(final Context context, final File git, final File helper, final String[] configuredEnvironment) {
        if (context == null || git == null || !SCHEDULED.compareAndSet(false, true)) return;
        final File files = context.getFilesDir();
        Thread worker = new Thread(new Runnable() {
            @Override public void run() {
                try {
                    if (helper == null || !helper.isFile() || !helper.canExecute())
                        throw new IOException("clone helper missing or not executable");
                    File target = new File(files, DESTINATION);
                if (!Files.exists(target.toPath(), LinkOption.NOFOLLOW_LINKS) && !claimAttempt(files)) {
                    new LogWriter(files).line("ATTEMPT_LIMIT_REACHED max=" + MAX_ATTEMPTS + "; destination preserved");
                    return;
                }
                performClone(files, git, helper, configuredEnvironment, new GroupProcessStarter(helper), TIMEOUT_MS);
                } catch (Exception ignored) {
                    // performClone records ordinary failures; never fail terminal startup.
                } finally {
                    SCHEDULED.set(false);
                }
            }
        }, "ncrox-initial-clone");
        worker.setDaemon(true);
        try {
            worker.start();
        } catch (RuntimeException e) {
            SCHEDULED.set(false);
            try { new LogWriter(files).line("SCHEDULE_FAILED " + safeMessage(e)); }
            catch (Exception ignored) {}
        }
    }

    /** Persistent, serialized retry budget; unsafe state fails closed. */
    static boolean claimAttempt(File filesDir) throws IOException {
        Path root = filesDir.toPath().toAbsolutePath().normalize();
        if (Files.isSymbolicLink(root) || !Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS)) throw new IOException("filesDir is missing or unsafe");
        Path state = root.resolve(ATTEMPT_FILE);
        try (FileChannel channel = FileChannel.open(state, StandardOpenOption.CREATE, StandardOpenOption.READ, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS); FileLock lock = channel.lock()) {
            if (channel.size() > 8) throw new IOException("clone attempt state invalid");
            ByteBuffer data = ByteBuffer.allocate(9); channel.position(0); while (channel.read(data) > 0) { } data.flip();
            String text = StandardCharsets.US_ASCII.decode(data).toString().trim(); int used = 0;
            if (!text.isEmpty()) { try { used = Integer.parseInt(text); } catch (NumberFormatException e) { throw new IOException("clone attempt state invalid", e); } }
            if (used < 0 || used > MAX_ATTEMPTS) throw new IOException("clone attempt state out of range");
            if (used >= MAX_ATTEMPTS) return false;
            byte[] next = Integer.toString(used + 1).getBytes(StandardCharsets.US_ASCII); channel.truncate(0); channel.position(0);
            ByteBuffer output = ByteBuffer.wrap(next); while (output.hasRemaining()) channel.write(output); channel.force(true); return true;
        }
    }

    /** Package-private synchronous seam used only by host regression tests. */
    static String performClone(File filesDir, File git, File helper, String[] configuredEnvironment,
                               ProcessStarter starter, long timeoutMs) {
        LogWriter log = null;
        File stage = null;
        try {
            Path files = filesDir.toPath().toAbsolutePath().normalize();
            if (Files.isSymbolicLink(files) || !Files.isDirectory(files, LinkOption.NOFOLLOW_LINKS))
                throw new IOException("filesDir is missing or not a regular directory");
            File canonicalFiles = filesDir.getCanonicalFile();
            log = new LogWriter(canonicalFiles);
            File destination = new File(canonicalFiles, DESTINATION);
            Path target = destination.toPath();
            if (Files.exists(target, LinkOption.NOFOLLOW_LINKS)) {
                if (Files.isSymbolicLink(target) || !Files.isDirectory(target, LinkOption.NOFOLLOW_LINKS)) {
                    log.line("REFUSED existing destination is not a regular directory; preserved: " + destination.getName());
                    return "REFUSED_EXISTING";
                }
                log.line("SKIP existing destination preserved: " + destination.getName());
                return "SKIP_EXISTING";
            }

            if (helper == null || !helper.isFile() || !helper.canExecute())
                throw new IOException("native clone helper unavailable");
            File runtime = new File(canonicalFiles, "git-native-runtime-v1");
            File tmp = new File(runtime, "tmp");
            File home = new File(canonicalFiles, "git-clone-home");
            File templates = new File(runtime, ".empty-git-templates-" + UUID.randomUUID().toString());
            requirePrivateDirectory(runtime);
            requirePrivateDirectory(tmp);
            requirePrivateDirectory(home);
            createEmptyTemplateDirectory(runtime, templates);
            File expectedGit = new File(loaderPath(configuredEnvironment), "libgit.so").getCanonicalFile();
            if (git == null || !git.isFile() || !git.canExecute()
                    || !git.getCanonicalFile().equals(expectedGit))
                throw new IOException("native Git executable unavailable or alias target changed");

            stage = new File(canonicalFiles, ".ncrox-clone-stage-" + UUID.randomUUID().toString());
            if (Files.exists(stage.toPath(), LinkOption.NOFOLLOW_LINKS))
                throw new IOException("unique staging path unexpectedly exists");
            Map<String, String> env = cloneEnvironment(configuredEnvironment, home, tmp, templates);
            List<String> command = new ArrayList<String>(Arrays.asList(
                    git.getAbsolutePath(), "clone", "--depth=1", "--", REPOSITORY, stage.getAbsolutePath()));
            verifyEmptyTemplateDirectory(runtime, templates);
            log.line("START repository=" + REPOSITORY + " destination=" + destination.getName()
                    + " staging=" + stage.getName() + " timeout_ms=" + timeoutMs);
            Process process = starter.start(command, canonicalFiles, env);
            AtomicInteger childSignal = new AtomicInteger(0);
            Thread drain = drainOutput(process.getInputStream(), log, childSignal);
            boolean completed = process.waitFor(timeoutMs, TimeUnit.MILLISECONDS);
            if (!completed) {
                log.line("TIMEOUT; terminating Git process");
                process.destroy();
                process.waitFor(KILL_GRACE_MS, TimeUnit.MILLISECONDS);
                // Always signal the process group after the grace period: the Git parent may exit
                // while a remote helper remains alive with the staging directory open.
                process.destroyForcibly();
                boolean rootStopped = process.waitFor(KILL_GRACE_MS, TimeUnit.MILLISECONDS);
                drain.join(KILL_GRACE_MS);
                if (!rootStopped || (process instanceof GroupManagedProcess
                        && !((GroupManagedProcess) process).terminationVerified())) {
                    log.line("FAILED timeout termination unverified; staging retained: " + stage.getName());
                    return "TIMEOUT_UNVERIFIED";
                }
                log.line("FAILED timeout; process group signaled; staging retained: " + stage.getName());
                return "TIMEOUT";
            }
            drain.join(KILL_GRACE_MS);
            int code = process.exitValue();
            if (code != 0) {
                int signal = childSignal.get();
                String detail = signal > 0
                        ? " git_signal=" + signal + "(" + signalName(signal) + ")"
                        : (code == 139 ? " signal_status=unknown(no native signal marker)" : "");
                log.line("FAILED git_exit=" + code + detail + "; staging retained: " + stage.getName());
                return "GIT_FAILED";
            }
            verifyFreshClone(stage);
            // renameat2(RENAME_NOREPLACE) is mandatory; helper fails closed on ENOSYS/unsupported FS.
            publishNoReplace(helper, stage, destination);
            log.line("SUCCESS clone published: " + destination.getName());
            return "SUCCESS";
        } catch (Exception e) {
            if (log != null) {
                try { log.line("FAILED " + safeMessage(e) + (stage == null ? "" : "; staging retained: " + stage.getName())); }
                catch (Exception ignored) {}
            }
            return "FAILED";
        }
    }

    private static void publishNoReplace(File helper, File stage, File destination) throws IOException, InterruptedException {
        Process p = new ProcessBuilder(helper.getAbsolutePath(), "--rename-noreplace",
                stage.getAbsolutePath(), destination.getAbsolutePath()).redirectErrorStream(true).start();
        if (!p.waitFor(5, TimeUnit.SECONDS)) {
            p.destroyForcibly();
            throw new IOException("no-replace publication helper timed out");
        }
        if (p.exitValue() != 0) throw new IOException("atomic no-replace publication unsupported or target raced; preserved");
    }

    /** Native helper creates a process group before exec; TERM/KILL target Git and its helpers. */
    static final class GroupProcessStarter implements ProcessStarter {
        private final File helper;
        GroupProcessStarter(File helper) { this.helper = helper; }
        @Override public Process start(List<String> command, File cwd, Map<String, String> environment) throws IOException {
            List<String> wrapped = new ArrayList<String>();
            wrapped.add(helper.getAbsolutePath()); wrapped.add("--run"); wrapped.addAll(command);
            ProcessBuilder builder = new ProcessBuilder(wrapped).directory(cwd).redirectErrorStream(true);
            builder.environment().clear(); builder.environment().putAll(environment);
            Process child = builder.start();
            InputStream stream = child.getInputStream();
            StringBuilder header = new StringBuilder();
            int b;
            while ((b = stream.read()) != -1 && b != '\n' && header.length() < 64) header.append((char)b);
            String prefix = "NCROX_PID:";
            if (b != '\n' || !header.toString().startsWith(prefix)) {
                child.destroyForcibly();
                throw new IOException("native process-group launcher handshake failed");
            }
            long pid;
            try { pid = Long.parseLong(header.substring(prefix.length())); }
            catch (NumberFormatException e) { child.destroyForcibly(); throw new IOException("invalid launcher PID", e); }
            if (pid <= 1L) { child.destroyForcibly(); throw new IOException("unsafe launcher PID"); }
            return new GroupManagedProcess(child, helper, pid);
        }
    }

    static final class GroupManagedProcess extends Process {
        private final Process child; private final File helper; private final long pid;
        private volatile boolean signalFailure;
        GroupManagedProcess(Process child, File helper, long pid) { this.child = child; this.helper = helper; this.pid = pid; }
        private void signal(String how) {
            try {
                Process s = new ProcessBuilder(helper.getAbsolutePath(), "--signal-group", Long.toString(pid), how)
                        .redirectErrorStream(true).start();
                if (!s.waitFor(2, TimeUnit.SECONDS)) { s.destroyForcibly(); signalFailure = true; }
                else if (s.exitValue() != 0) signalFailure = true;
            } catch (Exception e) { signalFailure = true; }
        }
        boolean terminationVerified() { return !signalFailure; }
        @Override public void destroy() { signal("TERM"); }
        @Override public Process destroyForcibly() { signal("KILL"); return this; }
        @Override public OutputStream getOutputStream() { return child.getOutputStream(); }
        @Override public InputStream getInputStream() { return child.getInputStream(); }
        @Override public InputStream getErrorStream() { return child.getErrorStream(); }
        @Override public int waitFor() throws InterruptedException { return child.waitFor(); }
        @Override public boolean waitFor(long timeout, TimeUnit unit) throws InterruptedException { return child.waitFor(timeout, unit); }
        @Override public int exitValue() { return child.exitValue(); }
        @Override public boolean isAlive() { return child.isAlive(); }
    }

    private static String loaderPath(String[] configured) throws IOException {
        String path = parse(configured).get("LD_LIBRARY_PATH");
        if (empty(path)) throw new IOException("native Git loader path missing");
        return path;
    }

    private static Map<String, String> cloneEnvironment(String[] configured, File home, File tmp, File templates) throws IOException {
        verifyEmptyTemplateDirectory(templates.getParentFile(), templates);
        Map<String, String> source = parse(configured);
        String loader = source.get("LD_LIBRARY_PATH");
        String execPath = source.get("GIT_EXEC_PATH");
        String ca = source.get("GIT_SSL_CAINFO");
        if (empty(loader) || empty(execPath) || empty(ca)) throw new IOException("verified Git runtime environment is incomplete");
        Map<String, String> env = new HashMap<String, String>();
        env.put("PATH", new File(new File(new File(home.getParentFile(), "git-native-runtime-v1"), "bin"), "git").getParent()
                + ":/system/bin:/system/xbin");
        env.put("LD_LIBRARY_PATH", loader);
        env.put("GIT_EXEC_PATH", execPath);
        env.put("GIT_TEMPLATE_DIR", templates.getCanonicalPath());
        env.put("GIT_SSL_CAINFO", ca);
        env.put("GIT_CONFIG_NOSYSTEM", "1");
        env.put("GIT_CONFIG_GLOBAL", "/dev/null");
        env.put("GIT_TERMINAL_PROMPT", "0");
        env.put("GIT_ALLOW_PROTOCOL", "https");
        env.put("GIT_HTTP_LOW_SPEED_LIMIT", "1024");
        env.put("GIT_HTTP_LOW_SPEED_TIME", "30");
        env.put("GIT_CONFIG_COUNT", "2");
        env.put("GIT_CONFIG_KEY_0", "http.sslVerify");
        env.put("GIT_CONFIG_VALUE_0", "true");
        env.put("GIT_CONFIG_KEY_1", "http.sslCAInfo");
        env.put("GIT_CONFIG_VALUE_1", ca);
        env.put("HOME", home.getAbsolutePath());
        env.put("TMPDIR", tmp.getAbsolutePath());
        return env;
    }

    private static Map<String, String> parse(String[] values) throws IOException {
        Map<String, String> map = new HashMap<String, String>();
        if (values == null) return map;
        for (String value : values) {
            if (value == null) continue;
            int i = value.indexOf('=');
            if (i <= 0) throw new IOException("malformed Git runtime environment");
            map.put(value.substring(0, i), value.substring(i + 1));
        }
        return map;
    }

    private static void createEmptyTemplateDirectory(File runtime, File templates) throws IOException {
        Path parent = runtime.toPath().toAbsolutePath().normalize();
        Path path = templates.toPath().toAbsolutePath().normalize();
        if (!parent.equals(path.getParent())) throw new IOException("Git templates path escaped private runtime");
        try {
            Files.createDirectory(path);
        } catch (java.nio.file.FileAlreadyExistsException e) {
            throw new IOException("unique Git templates path already exists", e);
        }
        verifyEmptyTemplateDirectory(runtime, templates);
    }

    private static void verifyEmptyTemplateDirectory(File runtime, File templates) throws IOException {
        Path parent = runtime.toPath().toAbsolutePath().normalize();
        Path path = templates.toPath().toAbsolutePath().normalize();
        if (!parent.equals(path.getParent()) || Files.isSymbolicLink(parent)
                || !Files.isDirectory(parent, LinkOption.NOFOLLOW_LINKS)
                || Files.isSymbolicLink(path) || !Files.isDirectory(path, LinkOption.NOFOLLOW_LINKS)
                || !path.equals(path.toRealPath(LinkOption.NOFOLLOW_LINKS)))
            throw new IOException("Git templates path is not a real private directory");
        try (java.nio.file.DirectoryStream<Path> contents = Files.newDirectoryStream(path)) {
            if (contents.iterator().hasNext()) throw new IOException("Git templates directory is not empty");
        }
    }

    private static String signalName(int signal) {
        if (signal == 4) return "SIGILL";
        if (signal == 6) return "SIGABRT";
        if (signal == 7) return "SIGBUS";
        if (signal == 8) return "SIGFPE";
        if (signal == 9) return "SIGKILL";
        if (signal == 11) return "SIGSEGV";
        if (signal == 15) return "SIGTERM";
        return "SIG" + signal;
    }

    private static void requirePrivateDirectory(File dir) throws IOException {
        Path path = dir.toPath().toAbsolutePath().normalize();
        if (Files.exists(path, LinkOption.NOFOLLOW_LINKS)) {
            if (Files.isSymbolicLink(path) || !Files.isDirectory(path, LinkOption.NOFOLLOW_LINKS))
                throw new IOException("reserved private path is not a regular directory: " + dir.getName());
        } else if (!dir.mkdir() && !Files.isDirectory(path, LinkOption.NOFOLLOW_LINKS)) {
            throw new IOException("cannot create private directory: " + dir.getName());
        }
    }

    private static void verifyFreshClone(File stage) throws IOException {
        Path root = stage.toPath().toAbsolutePath().normalize();
        if (Files.isSymbolicLink(root) || !Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS))
            throw new IOException("Git did not create a regular staging directory");
        File metadata = new File(stage, ".git");
        File config = new File(metadata, "config");
        if (Files.isSymbolicLink(metadata.toPath()) || !Files.isDirectory(metadata.toPath(), LinkOption.NOFOLLOW_LINKS)
                || Files.isSymbolicLink(config.toPath()) || !Files.isRegularFile(config.toPath(), LinkOption.NOFOLLOW_LINKS))
            throw new IOException("staging checkout lacks regular Git metadata");
        String text = new String(Files.readAllBytes(config.toPath()), StandardCharsets.UTF_8);
        if (!text.contains("url = " + REPOSITORY)) throw new IOException("staging remote URL differs from pinned repository");
    }

    private static Thread drainOutput(final InputStream input, final LogWriter log, final AtomicInteger childSignal) {
        Thread t = new Thread(new Runnable() {
            @Override public void run() {
                ByteArrayOutputStream line = new ByteArrayOutputStream();
                byte[] buffer = new byte[4096];
                try {
                    int count;
                    while ((count = input.read(buffer)) != -1) {
                        for (int i = 0; i < count; i++) {
                            if (buffer[i] == '\n' || line.size() >= 2048) {
                                logOutputLine(line.toByteArray(), log, childSignal);
                                line.reset();
                            } else if (buffer[i] != '\r') line.write(buffer[i]);
                        }
                    }
                    if (line.size() > 0) logOutputLine(line.toByteArray(), log, childSignal);
                } catch (Exception e) {
                    try { log.line("LOG_DRAIN_ERROR " + safeMessage(e)); } catch (Exception ignored) {}
                } finally {
                    try { input.close(); } catch (IOException ignored) {}
                }
            }
        }, "ncrox-clone-log-drain");
        t.setDaemon(true);
        t.start();
        return t;
    }

    private static void logOutputLine(byte[] bytes, LogWriter log, AtomicInteger childSignal) throws IOException {
        String text = new String(bytes, StandardCharsets.UTF_8);
        String prefix = "NCROX_CHILD_SIGNAL:";
        if (text.startsWith(prefix)) {
            String value = text.substring(prefix.length());
            try {
                int signal = Integer.parseInt(value);
                if (signal > 0 && signal < 128) {
                    childSignal.compareAndSet(0, signal);
                    log.line("GIT_CHILD_TERMINATED_BY_SIGNAL signal=" + signal + "(" + signalName(signal) + ")");
                    return;
                }
            } catch (NumberFormatException ignored) { }
            log.line("GIT_CHILD_SIGNAL_MARKER_INVALID");
            return;
        }
        log.line("GIT " + text);
    }

    private static String safeMessage(Exception e) {
        String message = e.getMessage();
        if (message == null) message = e.getClass().getSimpleName();
        return message.replace('\n', ' ').replace('\r', ' ');
    }

    private static boolean empty(String value) { return value == null || value.length() == 0; }

    private static final class LogWriter {
        private final File file;
        private long bytes;
        LogWriter(File filesDir) throws IOException {
            file = new File(filesDir, LOG_NAME);
            Path p = file.toPath();
            if (Files.exists(p, LinkOption.NOFOLLOW_LINKS)) {
                if (Files.isSymbolicLink(p) || !Files.isRegularFile(p, LinkOption.NOFOLLOW_LINKS))
                    throw new IOException("clone log path is not a regular file");
                bytes = Files.size(p);
            }
        }
        synchronized void line(String message) throws IOException {
            byte[] data = (System.currentTimeMillis() + " " + message + "\n").getBytes(StandardCharsets.UTF_8);
            if (bytes >= MAX_LOG_BYTES) return;
            if (data.length > MAX_LOG_BYTES - bytes) data = Arrays.copyOf(data, (int)(MAX_LOG_BYTES - bytes));
            Path p = file.toPath();
            try (SeekableByteChannel channel = Files.newByteChannel(p,
                    StandardOpenOption.CREATE, StandardOpenOption.WRITE, StandardOpenOption.APPEND, LinkOption.NOFOLLOW_LINKS)) {
                channel.write(ByteBuffer.wrap(data));
            }
            bytes += data.length;
        }
    }
}
