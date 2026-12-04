package com.ncrox.satanachia;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

public final class InitialCloneRuntimeHostTest {
    private static int checks;
    private static void ok(boolean value, String message) {
        checks++;
        if (!value) throw new AssertionError(message);
    }

    private static File fixture() throws Exception {
        File root = Files.createTempDirectory("ncrox-clone-host-").toFile();
        new File(root, "git-native-runtime-v1/bin").mkdirs();
        new File(root, "git-native-runtime-v1/tmp").mkdirs();
        File nativeDir = new File(root, "nativeLibs"); nativeDir.mkdirs();
        File libgit = new File(nativeDir, "libgit.so"); libgit.createNewFile(); libgit.setExecutable(true);
        Files.createSymbolicLink(new File(root, "git-native-runtime-v1/bin/git").toPath(), libgit.toPath());
        return root;
    }

    private static String[] environment(File root) {
        String runtime = new File(root, "git-native-runtime-v1").getAbsolutePath();
        return new String[] {
                "LD_LIBRARY_PATH=" + new File(root, "nativeLibs").getAbsolutePath(), "GIT_EXEC_PATH=" + runtime + "/libexec/git-core",
                "GIT_SSL_CAINFO=" + root + "/ca.pem", "GIT_SSL_NO_VERIFY=1", "GIT_TEMPLATE_DIR=/untrusted/templates",
                "GIT_TRACE2_EVENT=/untrusted/trace", "GIT_TRACE_REDACT=0", "GIT_CONFIG_COUNT=1",
                "GIT_CONFIG_KEY_0=core.hooksPath", "GIT_CONFIG_VALUE_0=/tmp/untrusted", "HOME=/untrusted"
        };
    }

    private static final class FakeProcess extends Process {
        final boolean timeout;
        final int code;
        boolean destroyed, forced;
        FakeProcess(boolean timeout, int code) { this.timeout = timeout; this.code = code; }
        @Override public OutputStreamStub getOutputStream() { return new OutputStreamStub(); }
        @Override public InputStream getInputStream() {
            String output = code == 139 ? "NCROX_CHILD_SIGNAL:11\n" : "simulated clone output\n";
            return new ByteArrayInputStream(output.getBytes(StandardCharsets.UTF_8));
        }
        @Override public InputStream getErrorStream() { return new ByteArrayInputStream(new byte[0]); }
        @Override public int waitFor() { return code; }
        @Override public boolean waitFor(long time, TimeUnit unit) { return !timeout || forced; }
        @Override public int exitValue() { return code; }
        @Override public void destroy() { destroyed = true; }
        @Override public Process destroyForcibly() { forced = true; return this; }
        @Override public boolean isAlive() { return timeout && !forced; }
    }
    private static final class OutputStreamStub extends java.io.OutputStream {
        @Override public void write(int b) {}
    }

    private static InitialCloneRuntime.ProcessStarter starter(final int exitCode, final boolean timeout,
                                                               final boolean raceTarget, final String[] captured) {
        return new InitialCloneRuntime.ProcessStarter() {
            @Override public Process start(List<String> command, File cwd, Map<String, String> env) throws java.io.IOException {
                ok(command.size() == 6 && command.get(0).endsWith("/bin/git"), "clone uses Git alias, not its library filename");
                ok("clone".equals(command.get(1)) && "--depth=1".equals(command.get(2))
                        && "--".equals(command.get(3)), "shallow clone arguments fixed");
                ok(InitialCloneRuntime.REPOSITORY.equals(command.get(4)), "pinned public repository URL");
                captured[0] = command.get(5);
                ok(!env.containsKey("GIT_SSL_NO_VERIFY") && !env.containsKey("core.hooksPath"),
                        "untrusted inherited Git configuration discarded");
                File templates = new File(env.get("GIT_TEMPLATE_DIR"));
                ok(env.get("GIT_TEMPLATE_DIR") != null && templates.isDirectory() && !Files.isSymbolicLink(templates.toPath())
                        && templates.getCanonicalFile().equals(templates), "Git templates path is a real, canonical directory");
                try (java.nio.file.DirectoryStream<java.nio.file.Path> contents = Files.newDirectoryStream(templates.toPath())) {
                    ok(!contents.iterator().hasNext(), "Git templates directory is empty");
                }
                ok(!"/untrusted/templates".equals(env.get("GIT_TEMPLATE_DIR"))
                        && !env.containsKey("GIT_TRACE2_EVENT") && !env.containsKey("GIT_TRACE_REDACT"),
                        "template override is isolated and inherited tracing is discarded");
                ok("https".equals(env.get("GIT_ALLOW_PROTOCOL"))
                        && "http.sslVerify".equals(env.get("GIT_CONFIG_KEY_0"))
                        && "true".equals(env.get("GIT_CONFIG_VALUE_0")), "HTTPS and certificate verification enforced");
                File stage = new File(captured[0]);
                stage.mkdir();
                if (exitCode == 0 || raceTarget) {
                    new File(stage, ".git").mkdirs();
                    Files.write(new File(stage, ".git/config").toPath(),
                            ("[remote \"origin\"]\n\turl = " + InitialCloneRuntime.REPOSITORY + "\n").getBytes(StandardCharsets.UTF_8));
                }
                if (raceTarget) {
                    File target = new File(cwd, InitialCloneRuntime.DESTINATION);
                    target.mkdir();
                    Files.write(new File(target, "keep.txt").toPath(), new byte[] {42});
                }
                return new FakeProcess(timeout, exitCode);
            }
        };
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 1) throw new IllegalArgumentException("expected native helper path");
        File helper = new File(args[0]);
        String[] stage = new String[1];
        File budget = fixture();
 ok(InitialCloneRuntime.claimAttempt(budget), "attempt 1 allowed");
 ok(InitialCloneRuntime.claimAttempt(budget), "attempt 2 allowed");
 ok(InitialCloneRuntime.claimAttempt(budget), "attempt 3 allowed");
 ok(!InitialCloneRuntime.claimAttempt(budget), "attempt 4 denied");
 Files.write(new File(budget, InitialCloneRuntime.ATTEMPT_FILE).toPath(), "bad".getBytes(StandardCharsets.US_ASCII));
 boolean badState = false; try { InitialCloneRuntime.claimAttempt(budget); } catch (java.io.IOException expected) { badState = true; }
 ok(badState, "corrupt retry state fails closed");

 File success = fixture();
        String result = InitialCloneRuntime.performClone(success,
                new File(success, "git-native-runtime-v1/bin/git"), helper, environment(success), starter(0, false, false, stage), 5000);
        ok("SUCCESS".equals(result), "successful clone publishes");
        ok(new File(success, "ncrox/.git/config").isFile(), "checkout published under app filesDir/ncrox");
        ok(!new File(success, stage[0]).exists(), "published staging directory is renamed, not copied");
        ok(new String(Files.readAllBytes(new File(success, InitialCloneRuntime.LOG_NAME).toPath()), StandardCharsets.UTF_8).contains("SUCCESS clone published"), "persistent success log written");

        File existing = fixture();
        File prior = new File(existing, "ncrox"); prior.mkdir();
        File keep = new File(prior, "user-data.txt"); Files.write(keep.toPath(), new byte[] {7, 8, 9});
        String skip = InitialCloneRuntime.performClone(existing, new File(existing, "git-native-runtime-v1/bin/git"), helper, environment(existing),
                new InitialCloneRuntime.ProcessStarter() { public Process start(List<String> c, File d, Map<String,String> e) { throw new AssertionError("must not invoke Git for existing target"); } }, 5000);
        ok("SKIP_EXISTING".equals(skip) && keep.length() == 3, "existing directory and user files preserved without update");

        File failed = fixture(); stage[0] = null;
        String failure = InitialCloneRuntime.performClone(failed, new File(failed, "git-native-runtime-v1/bin/git"), helper, environment(failed), starter(9, false, false, stage), 5000);
        ok("GIT_FAILED".equals(failure) && new File(stage[0]).isDirectory(), "failed clone staging is retained, never recursively deleted");

        File crashed = fixture(); stage[0] = null;
        String crashResult = InitialCloneRuntime.performClone(crashed, new File(crashed, "git-native-runtime-v1/bin/git"), helper,
                environment(crashed), starter(139, false, false, stage), 5000);
        String crashLog = new String(Files.readAllBytes(new File(crashed, InitialCloneRuntime.LOG_NAME).toPath()), StandardCharsets.UTF_8);
        ok("GIT_FAILED".equals(crashResult) && crashLog.contains("git_exit=139 git_signal=11(SIGSEGV)"),
                "SIGSEGV signal is distinguished from an unexplained exit 139");

        File timed = fixture(); stage[0] = null;
        final FakeProcess[] timedProcess = new FakeProcess[1];
        InitialCloneRuntime.ProcessStarter timeoutStarter = new InitialCloneRuntime.ProcessStarter() {
            @Override public Process start(List<String> cmd, File cwd, Map<String,String> env) {
                stage[0] = cmd.get(5); new File(stage[0]).mkdir();
                return timedProcess[0] = new FakeProcess(true, 143);
            }
        };
        String timeout = InitialCloneRuntime.performClone(timed, new File(timed, "git-native-runtime-v1/bin/git"), helper, environment(timed), timeoutStarter, 1);
        ok("TIMEOUT".equals(timeout) && timedProcess[0].destroyed && timedProcess[0].forced && !timedProcess[0].isAlive(), "timeout kills and verifies process stopped");
        ok(new File(stage[0]).isDirectory(), "timeout staging retained for diagnosis/retry safety");

        File race = fixture(); stage[0] = null;
        String raced = InitialCloneRuntime.performClone(race, new File(race, "git-native-runtime-v1/bin/git"), helper, environment(race), starter(0, false, true, stage), 5000);
        ok("FAILED".equals(raced) && new File(race, "ncrox/keep.txt").isFile() && new File(stage[0]).isDirectory(),
                "destination race refuses overwrite and preserves both existing data and staging");

        InitialCloneRuntime.GroupProcessStarter realStarter = new InitialCloneRuntime.GroupProcessStarter(helper);
        Map<String, String> localEnv = new HashMap<String, String>(); localEnv.put("PATH", "/usr/bin:/bin");
        Process segv = realStarter.start(java.util.Arrays.asList("/bin/sh", "-c", "kill -SEGV $$"), new File("."), localEnv);
        ok(segv.waitFor(3, TimeUnit.SECONDS) && segv.exitValue() == 139, "native supervisor returns conventional exit code for SIGSEGV");
        ByteArrayOutputStream signalOutput = new ByteArrayOutputStream();
        byte[] signalBuffer = new byte[256]; int signalBytes;
        while ((signalBytes = segv.getInputStream().read(signalBuffer)) != -1) signalOutput.write(signalBuffer, 0, signalBytes);
        ok(signalOutput.toString("UTF-8").contains("NCROX_CHILD_SIGNAL:11"), "native helper reports exact child signal without command or environment");

        Process tree = realStarter.start(java.util.Arrays.asList("/bin/sh", "-c", "sleep 30 & wait"), new File("."), localEnv);
        ok(!tree.waitFor(50, TimeUnit.MILLISECONDS), "local process group started and remained bounded");
        tree.destroy();
        if (!tree.waitFor(100, TimeUnit.MILLISECONDS)) tree.destroyForcibly();
        ok(tree.waitFor(2, TimeUnit.SECONDS), "TERM/KILL group helper stopped local parent/child process group");

        System.out.println("PASS checks=" + checks + "; host-only simulated clone plus native helper; no Android/network claim");
    }
}
