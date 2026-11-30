# pkg Android/Bionic runtime overlay (v2)

Isolated integration source for `ncrox-git-python-ci-20261128`; no Store code, no changes to `ncrox-pkg-core-v2`, original app package/data, icon, or `main`.

- Builds the existing diagnostic `pkg.c` as an ARM64 Android/Bionic PIE and packages it as `lib/arm64-v8a/libncrox_pkg.so`. APK native-library extraction places it beside the already-running Bionic Bash executable, avoiding `execve` from app-writable files on Android versions/filesystems that enforce no-exec/W^X there.
- DEX `PkgRuntime.configure` supplies Bash's exported `pkg` function (`BASH_FUNC_pkg%%`) and an app-private `PREFIX=$HOME/.local`. The command invokes only the extracted native library. It does not modify shell profile files or user data.
- Existing command semantics remain deliberately limited: `help`, `status`, `list`, and opaque `install-local`; remote `install` is disabled, no catalog/repo authentication, no executable package installation. No claim of installing software.
- Builder patcher fails closed on unexpected/duplicate anchors. It adds the Java class, setup call, NDK compile, DEX/APK checks. APK still uses the existing temporary CI signing key.

CI checks host Bash function import and disabled remote installs, then checks ARM64 PIE, DEX class presence, APK native member, alignment and signature. These are build/static checks, not proof of Android linker/SELinux/Bash function behavior on a device. Verify on Android before calling it device-ready.

Run `python3 -m unittest discover -s ncrox-pkg-android-v2 -p 'test_*.py' -v`.
