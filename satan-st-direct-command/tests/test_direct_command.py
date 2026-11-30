from __future__ import annotations
import os
import pathlib
import socket
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "native" / "satan_st_safe.c"
JAVA_PATH = ROOT / "android" / "SatanStPermissionBridge.java"
PATCH_PATH = ROOT / "apply_direct_command_smali.py"
SOCKET_NAME = "ncrox.satanachia.satan-st.permission.v1"

class DirectCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory(prefix="satan-st-direct-build-")
        cls.binary = pathlib.Path(cls.build.name) / "satan-st"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        "-DSATAN_ST_TESTING", str(SOURCE), "-o", str(cls.binary)],
                       check=True, capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls): cls.build.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="satan-st-direct-home-")
        self.root = pathlib.Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)

    def tearDown(self): self.tmp.cleanup()

    def env(self, **extra):
        return {**os.environ, "HOME": str(self.home), **extra}

    def start_bridge(self, response=b"GRANTED\n", delay=0):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind("\0" + SOCKET_NAME)
        server.listen(1)
        done, errors, received = threading.Event(), [], []
        def serve():
            try:
                conn, _ = server.accept()
                with conn:
                    data = b""
                    conn.settimeout(3)
                    while not data.endswith(b"\n") and len(data) < 128:
                        chunk = conn.recv(128)
                        if not chunk: break
                        data += chunk
                    received.append(data)
                    if delay: time.sleep(delay)
                    conn.sendall(response)
            except Exception as exc: errors.append(repr(exc))
            finally:
                done.set()
                server.close()
        thread = threading.Thread(target=serve, daemon=True); thread.start()
        return done, errors, received, thread

    def run_command(self, **extra):
        return subprocess.run([str(self.binary)], env=self.env(**extra), capture_output=True,
                              text=True, timeout=8)

    def test_fresh_grant_creates_only_expected_link_without_receipt(self):
        done, errors, received, thread = self.start_bridge()
        result = self.run_command(SATAN_ST_PERMISSION_FILE=str(self.home / "permission.state"))
        self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertEqual([b"REQUEST_STORAGE_V1\n"], received)
        self.assertEqual(0, result.returncode, result.stderr)
        link = self.home / "storage" / "shared"
        self.assertTrue(link.is_symlink()); self.assertEqual("/storage/emulated/0", os.readlink(link))
        self.assertEqual(["shared"], sorted(p.name for p in link.parent.iterdir()))
        self.assertFalse((self.home / "permission.state").exists())

    def test_denial_creates_nothing_even_with_forged_old_receipt(self):
        # Legacy env/file must not skip a new live OS/bridge decision.
        legacy = self.home / "permission.state"; legacy.write_text("GRANTED\n")
        done, errors, received, thread = self.start_bridge(b"DENIED\n")
        result = self.run_command(SATAN_ST_PERMISSION_FILE=str(legacy))
        self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertEqual([b"REQUEST_STORAGE_V1\n"], received)
        self.assertEqual(9, result.returncode); self.assertFalse((self.home / "storage").exists())
        self.assertEqual("GRANTED\n", legacy.read_text())

    def test_missing_bridge_and_unrecognized_reply_fail_closed(self):
        result = self.run_command()
        self.assertEqual(9, result.returncode); self.assertFalse((self.home / "storage").exists())
        done, errors, _, thread = self.start_bridge(b"GRANTED\r\n")
        result = self.run_command()
        self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertEqual(9, result.returncode)
        self.assertFalse((self.home / "storage").exists())

    def test_extra_or_partial_protocol_data_is_rejected(self):
        for reply in (b"GRANTED\nEXTRA\n", b"GRANT", b"", b"TIMEOUT\n"):
            # Empty replies still need a listener to prevent connect-retry delays.
            done, errors, _, thread = self.start_bridge(reply)
            result = self.run_command()
            self.assertTrue(done.wait(2)); thread.join(timeout=1)
            self.assertEqual([], errors); self.assertEqual(9, result.returncode, repr(reply))
            self.assertFalse((self.home / "storage").exists())

    def test_existing_user_file_directory_or_symlink_is_never_replaced(self):
        done, errors, _, thread = self.start_bridge()
        storage = self.home / "storage"; storage.mkdir(); target = storage / "shared"
        target.write_text("user data")
        result = self.run_command(); self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertEqual(8, result.returncode)
        self.assertEqual("user data", target.read_text()); self.assertFalse(target.is_symlink())
        target.unlink(); target.mkdir()
        done, errors, _, thread = self.start_bridge()
        result = self.run_command(); self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertEqual(8, result.returncode); self.assertTrue(target.is_dir())

    def test_storage_symlink_and_home_symlink_are_rejected_without_touching_outside(self):
        outside = self.root / "outside"; outside.mkdir(); marker = outside / "keep"; marker.write_text("safe")
        (self.home / "storage").symlink_to(outside, target_is_directory=True)
        done, errors, _, thread = self.start_bridge(); result = self.run_command()
        self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertNotEqual(0, result.returncode); self.assertEqual("safe", marker.read_text())
        (self.home / "storage").unlink()
        alias = self.root / "home-alias"; alias.symlink_to(self.home, target_is_directory=True)
        done, errors, _, thread = self.start_bridge()
        result = subprocess.run([str(self.binary)], env={**os.environ, "HOME": str(alias)},
                                capture_output=True, text=True, timeout=8)
        self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertNotEqual(0, result.returncode)
        self.assertFalse((self.home / "storage").exists()); self.assertEqual("safe", marker.read_text())

    def test_repeated_granted_run_is_idempotent(self):
        done, errors, _, thread = self.start_bridge(); first = self.run_command()
        self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertEqual(0, first.returncode)
        done, errors, _, thread = self.start_bridge(); second = self.run_command()
        self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertEqual(0, second.returncode)
        self.assertIn("já existe", second.stdout)
        self.assertEqual("/storage/emulated/0", os.readlink(self.home / "storage" / "shared"))

    def test_helper_waits_for_reply_and_ignores_permission_state(self):
        done, errors, received, thread = self.start_bridge(delay=0.15)
        start = time.monotonic(); result = self.run_command()
        elapsed = time.monotonic() - start
        self.assertTrue(done.wait(2)); thread.join(timeout=1)
        self.assertEqual([], errors); self.assertEqual(0, result.returncode)
        self.assertGreaterEqual(elapsed, 0.12); self.assertEqual([b"REQUEST_STORAGE_V1\n"], received)

    def test_java_bridge_has_fresh_os_authority_and_no_cached_receipt_or_button(self):
        java = JAVA_PATH.read_text(encoding="utf-8")
        for token in (f'"{SOCKET_NAME}"', '"REQUEST_STORAGE_V1\\n"', 'getPeerCredentials()',
                      'peer.getUid() != Process.myUid()', 'Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION',
                      'activity.startActivity(intent)', 'Environment.isExternalStorageManager()',
                      'request.finish(isStoragePermissionGranted() ? "GRANTED\\n" : "DENIED\\n")'):
            self.assertIn(token, java)
        for forbidden in ("permission.state", "SATAN_ST_PERMISSION_FILE", "addPermissionButton", "writeState("):
            self.assertNotIn(forbidden, java)
        self.assertIn("onActivityPaused(Activity activity)", java)
        self.assertIn("original.args.clone()", java)
        c = SOURCE.read_text(encoding="utf-8")
        self.assertNotIn("permission_verified", c); self.assertNotIn("SATAN_ST_PERMISSION_FILE", c)
        self.assertIn('if (!request_android_permission())', c)
        self.assertIn('memcmp(response, "GRANTED\\n", sizeof("GRANTED\\n") - 1) == 0', c)

    def test_smali_patcher_targets_final_git_launch_transform_and_is_idempotent(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("direct_smali", ROOT / "apply_direct_command_smali.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        fixture = ('.class public Lcom/ncrox/satanachia/PtyActivity;\n.super Landroid/app/Activity;\n'
                   '.method private startTerminal(Lcom/ncrox/satanachia/LinuxRuntime$Launch;)V\n'
                   '    .locals 9\n'
                   '    invoke-static {p0, p1}, Lorg/ncrox/python/PythonBashBootstrap;->launch(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;\n'
                   '    move-result-object p1\n'
                   '    invoke-static {p0, p1}, Lcom/ncrox/satanachia/NativeGitRuntime;->configure(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;\n'
                   '    move-result-object p1\n'
                   '    new-instance v0, Lcom/termux/terminal/TerminalSession;\n'
                   '    return-void\n.end method\n')
        patched = mod.patch_activity(fixture)
        self.assertIn(mod.ON_RESUME_CALL, patched); self.assertIn(mod.ON_PAUSE_CALL, patched)
        self.assertIn(mod.CONFIGURE_CALL, patched); self.assertNotIn('addPermissionButton', patched)
        self.assertLess(patched.index("PythonBashBootstrap;->launch"), patched.index(mod.GIT_CONFIGURE_CALL))
        self.assertLess(patched.index(mod.GIT_CONFIGURE_CALL), patched.index(mod.CONFIGURE_CALL))
        self.assertLess(patched.index(mod.CONFIGURE_CALL), patched.index("new-instance v0, Lcom/termux/terminal/TerminalSession;"))
        self.assertEqual(patched, mod.patch_activity(patched))

    def test_smali_patcher_fails_closed_without_final_git_hook_or_result(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("direct_smali", ROOT / "apply_direct_command_smali.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        py_only = ('.class public Lcom/ncrox/satanachia/PtyActivity;\n'
                   '.method private startTerminal(Lcom/ncrox/satanachia/LinuxRuntime$Launch;)V\n'
                   '    invoke-static {p0, p1}, Lorg/ncrox/python/PythonBashBootstrap;->launch(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;\n'
                   '    move-result-object p1\n.end method\n')
        with self.assertRaisesRegex(mod.PatchError, 'NativeGitRuntime.configure'):
            mod.patch_activity(py_only)
        bad_result = py_only.replace(
            '    move-result-object p1\n.end method',
            '    invoke-static {p0, p1}, Lcom/ncrox/satanachia/NativeGitRuntime;->configure(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;\n.end method')
        with self.assertRaisesRegex(mod.PatchError, 'result must immediately feed p1'):
            mod.patch_activity(bad_result)

    def test_actual_git_python_direct_smali_composition(self):
        import importlib.util, shutil
        workroot = ROOT.parent
        builder_path = workroot / "output/ncrox-ci-work/build_combined.py"
        spec = importlib.util.spec_from_file_location("combined_builder", builder_path)
        builder = importlib.util.module_from_spec(spec); spec.loader.exec_module(builder)
        direct_spec = importlib.util.spec_from_file_location("direct_smali", ROOT / "apply_direct_command_smali.py")
        direct = importlib.util.module_from_spec(direct_spec); direct_spec.loader.exec_module(direct)
        with tempfile.TemporaryDirectory(prefix="satan-st-smali-compose-") as td:
            stage = pathlib.Path(td)
            for rel in ("PtyActivity.smali", "NativeBashRuntime.smali", "LinuxRuntime.smali", "LinuxRuntime$Launch.smali"):
                src = builder.BASE / "smali/com/ncrox/satanachia" / rel
                dst = stage / "smali/com/ncrox/satanachia" / rel
                dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(src, dst)
            subprocess.run(["patch", "--batch", "--forward", "-p1", "-d", str(stage), "-i", str(builder.PATCH)],
                           check=True, capture_output=True, text=True)
            builder.patch_python_smali(stage)
            bash_path = stage / "smali/com/ncrox/satanachia/NativeBashRuntime.smali"
            bash_before = bash_path.read_bytes()
            direct.patch_project(stage)
            activity = (stage / "smali/com/ncrox/satanachia/PtyActivity.smali").read_text()
            self.assertLess(activity.index("PythonBashBootstrap;->launch"), activity.index(direct.GIT_CONFIGURE_CALL))
            self.assertLess(activity.index(direct.GIT_CONFIGURE_CALL), activity.index(direct.CONFIGURE_CALL))
            self.assertLess(activity.index(direct.CONFIGURE_CALL), activity.index("TerminalSession;-><init>"))
            self.assertEqual(activity, direct.patch_activity(activity))
            self.assertEqual(bash_before, bash_path.read_bytes(), "direct patch must not alter Bash/login code")
            self.assertIn('const-string v6, "--login"', bash_before.decode())
            self.assertNotIn("addPermissionButton", activity)

    def test_combined_builder_selects_direct_sources_without_changing_workflow(self):
        builder = (ROOT.parent / "output/ncrox-ci-work/build_combined.py").read_text()
        self.assertIn("satan-st-direct-command", builder)
        self.assertIn("apply_direct_command_smali.py", builder)
        self.assertNotIn("satan-st-safe-helper'/'satan_st_safe.c", builder)
        self.assertIn("PythonBashBootstrap", builder); self.assertIn("NativeGitRuntime", builder)

    def test_bridge_peer_is_authenticated_and_not_by_proc_or_reply(self):
        c = SOURCE.read_text(encoding="utf-8")
        auth = c.index("static int authenticate_bridge")
        request = c.index('static const char request[] = "REQUEST_STORAGE_V1\\n"')
        self.assertLess(auth, request)
        for token in ("getsockopt(fd, SOL_SOCKET, SO_PEERCRED", "peer.pid <= 0",
                      "peer.uid != getuid()", "peer.uid != geteuid()"):
            self.assertIn(token, c)
        self.assertNotIn("/proc/", c)

    def test_split_extra_bytes_after_grant_are_rejected(self):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind("\0" + SOCKET_NAME)
        server.listen(1)
        done, errors = threading.Event(), []

        def serve():
            try:
                conn, _ = server.accept()
                with conn:
                    data = b""
                    while not data.endswith(b"\n") and len(data) < 128:
                        data += conn.recv(128)
                    self.assertEqual(b"REQUEST_STORAGE_V1\n", data)
                    conn.sendall(b"GRANTED\n")
                    time.sleep(0.1)
                    conn.sendall(b"EXTRA\n")
            except Exception as exc: errors.append(repr(exc))
            finally: done.set(); server.close()
        threading.Thread(target=serve, daemon=True).start()
        result = self.run_command()
        self.assertTrue(done.wait(2)); self.assertEqual([], errors)
        self.assertEqual(9, result.returncode)
        self.assertFalse((self.home / "storage").exists())

    def test_native_self_check_and_alias_install_are_safe_and_idempotent(self):
        probe = subprocess.run([str(self.binary), "--self-check"], capture_output=True, timeout=2)
        self.assertEqual(0, probe.returncode)
        native_dir = self.root / "native"
        native_dir.mkdir(mode=0o700)
        native = native_dir / "libsatan-st.so"
        native.write_bytes(b"ELF-test-placeholder")
        native.chmod(0o700)
        install = subprocess.run([str(self.binary), "--install-alias", str(self.home), str(native)],
                                 capture_output=True, timeout=2)
        self.assertEqual(0, install.returncode, install.stderr)
        alias = self.home / "bin" / "satan-st"
        self.assertTrue(alias.is_symlink()); self.assertEqual(str(native), os.readlink(alias))
        again = subprocess.run([str(self.binary), "--install-alias", str(self.home), str(native)],
                               capture_output=True, timeout=2)
        self.assertEqual(0, again.returncode, again.stderr)
        self.assertEqual(str(native), os.readlink(alias))

    def test_alias_installer_preserves_existing_entries_and_rejects_symlink_directories(self):
        native_dir = self.root / "native"
        native_dir.mkdir(mode=0o700)
        native = native_dir / "libsatan-st.so"
        native.write_bytes(b"ELF-test-placeholder"); native.chmod(0o700)
        bindir = self.home / "bin"; bindir.mkdir(mode=0o700)
        existing = bindir / "satan-st"; existing.write_text("keep user file")
        result = subprocess.run([str(self.binary), "--install-alias", str(self.home), str(native)],
                                capture_output=True, timeout=2)
        self.assertNotEqual(0, result.returncode)
        self.assertEqual("keep user file", existing.read_text())

        outside = self.root / "outside"; outside.mkdir(mode=0o700)
        target = outside / "marker"; target.write_text("preserve")
        (bindir / "satan-st").unlink(); bindir.rmdir()
        (self.home / "bin").symlink_to(outside, target_is_directory=True)
        result = subprocess.run([str(self.binary), "--install-alias", str(self.home), str(native)],
                                capture_output=True, timeout=2)
        self.assertNotEqual(0, result.returncode)
        self.assertEqual("preserve", target.read_text())
        self.assertFalse((outside / "satan-st").exists())

    def test_launch_configuration_is_best_effort_and_preserves_home_and_path(self):
        java = JAVA_PATH.read_text(encoding="utf-8")
        configure = java[java.index("public static LinuxRuntime.Launch configureLaunch"):]
        self.assertIn("return original;", configure)
        self.assertIn("if (!installCommand(home, nativeDir)) return original;", configure)
        self.assertIn('env.put("PATH", pathValue + ":" + binPath)', configure)
        self.assertNotIn('env.put("HOME"', configure)
        self.assertNotIn("new IllegalStateException", configure)
        self.assertIn("original.args.clone()", configure)
        self.assertIn("!entry.isAbsolute()", configure)
        self.assertIn("entry.getCanonicalFile().equals(entry.getAbsoluteFile())", configure)
        self.assertIn('runNative(nativeCommand, "--self-check")', configure)
        self.assertIn("header[4] == 2", configure)
        self.assertIn("(header[18] & 255) == 183", configure)
        self.assertIn("ProcessBuilder(command)", configure)
        self.assertIn("process.destroyForcibly()", configure)

    def test_settings_return_requires_a_real_pause_and_fresh_api_check(self):
        java = JAVA_PATH.read_text(encoding="utf-8")
        self.assertIn("request.settingsWasOpened && request.activityPausedAfterSettings", java)
        self.assertIn("request.activityPausedAfterSettings = true", java)
        self.assertIn('request.finish(isStoragePermissionGranted() ? "GRANTED\\n" : "DENIED\\n");', java)
        self.assertIn("private static final Semaphore CLIENT_LIMIT = new Semaphore(4)", java)
        self.assertIn("synchronized (LOCK)", java)
        old = (ROOT / "android" / "SatanStDirectPermissionBridge.java").read_text(encoding="utf-8")
        self.assertIn("SatanStPermissionBridge.onActivityResumed(activity)", old)
        self.assertNotIn("new LocalServerSocket", old)

if __name__ == "__main__": unittest.main(verbosity=2)
