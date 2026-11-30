# satan-st direct-command integration (isolated)

This subtree is the source of the direct-command integration in the local, isolated `ncrox-satan-st-work` copy. The prototype sources are saved in the public Ncrox-Android working branch. They do not modify the app source input, official workflow, `main`, or any APK. Components were cross-compiled in isolated CI; the integrated APK has not been built or tested on Android.

## Implemented locally

- `android/SatanStPermissionBridge.java`: included by the local combined builder. `PtyActivity.onResume()` starts the same-UID abstract Unix-socket server; `onPause()` clears the foreground Activity reference. When the typed native command requests storage access, the bridge validates the peer UID and protocol, checks `Environment.isExternalStorageManager()` live, and either returns a fresh grant or opens the app-specific Android settings page from the resumed Activity. On return, `onResume()` checks the Android API again and replies to the waiting command. There is no persisted permission receipt/cache, permission button, or UI view. The pending request only correlates the socket exchange; it does not represent authority.
- `native/satan_st_safe.c`: every run requires an exact `GRANTED\n` response from the app bridge; legacy env vars/receipt files are ignored. Before trusting any response it verifies the connected server UID with Linux `SO_PEERCRED` (never `/proc`); trailing or malformed protocol data fails closed. Only then it securely creates `~/storage` if absent and `~/storage/shared -> /storage/emulated/0` with `openat`/`O_NOFOLLOW`/pinned directory FDs. Existing content is never replaced.
- The launcher accepts only the app-private canonical Bash `HOME` and a safe absolute `PATH`; it preserves `HOME`, appends the alias directory rather than reordering the existing `PATH`, and leaves the original launch unchanged on any configuration failure. The native helper is checked for executable ARM64 PIE ELF and actually run from `nativeLibraryDir` before creating the alias, so missing/non-extractable/noexec packaging fails closed. A package/manifest inspection is still required; this is not proof that APK extraction/loading will work on Android.
- `apply_direct_command_smali.py`: fail-closed, idempotent patcher for `PtyActivity`, adds only `onResume`/`onPause` and the launch configurator call. It adds no permission button and leaves Bash `--login` argv intact.
- `output/ncrox-ci-work/build_combined.py`: local builder now sources the direct Java/C/smali files above, instead of the earlier receipt-based bridge/helper. Its Git/Python composition and existing app-interface/source-copy flow remain otherwise as before; the package-manager code is not edited by this patch.

## Host verification

Run `python3 -m unittest discover -s ncrox-satan-st-work/satan-st-direct-command/tests -v` from the workspace. The suite compiles the native helper with warnings-as-errors and uses a local abstract-socket stub; it covers live request/deny, stale forged receipt ignored, malformed/extra replies, no bridge, existing files/directories, symlinked HOME/storage, no-overwrite/idempotence, delayed reply, Java source contracts and smali patch idempotence/login preservation. These tests are host simulations/static source checks, not Android UI/OS integration tests.

## Still required before an APK can be considered usable

1. Compile the merged Java/Dex and native helper in the actual Android SDK/NDK build. Isolated Java/API35 and native ARM64/API29 compilation passed in GitHub Actions run 46499089663. This does not compile the merged APK.
2. Inspect resulting manifest and APK contents (including `MANAGE_EXTERNAL_STORAGE`, `extractNativeLibs`, executable helper packaging, DEX/API references); run APK signing/alignment/verification.
3. Install on an Android 11+ ARM64 device and exercise grant, denial, cancel, Settings return, activity pause/resume, timeout, repeated invocation, already-granted permission, missing/restricted Settings activity, and actual creation/preservation under app's exact Bash HOME.
4. Verify PTY shell command launch and ensure Python exported hooks and Git clone remain functional in the composed APK; confirm Bash truly remains `--login` and terminal appearance/buttons are unchanged.
5. Check Android distribution policy before public release. Do not publish an untested APK.

The last build-level and device-level validations above remain blockers; no APK was produced by this task.

## Trust boundary
The local socket checks the peer UID; it does not authenticate one process against another process sharing the application's UID. A same-UID process can impersonate the bridge or client. The bridge is not a security boundary against code already running in the terminal, and a forged reply cannot grant Android system permissions. Do not represent the socket as proof of user consent against same-UID code. Device validation, packaged APK inspection, lifecycle, permission-denial and distribution review remain required.
