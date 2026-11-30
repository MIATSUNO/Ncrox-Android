# Isolated Satanachia `pkg` runtime overlay

This directory is a self-contained patch set for branch `ncrox-git-python-ci-20261128`; it does not edit the APK workflow, main branch, Store overlay or another agent's files.

## What this patch does

- Adds an ARM64/Bionic C CLI and Bash shim with real diagnostic `help`, `status`, and read-only `list` commands. Remote `install` and `install-local` both fail closed; no package writes are enabled.
- No package data is written or installed. The prior local-data write path was disabled because TOCTOU/symlink/FIFO/staging risks were not safe to enable.
- `pkg install` (remote) returns disabled. `status` explicitly reports `catalog=UNCONFIGURED authenticated=no repositories=none executable_install=disabled`. No repo, signature, catalog, or software authenticity is implied. Payloads are never chmod'd or launched.
- Existing `pkg.py`/Java prototype is not modified; this CLI is independently linkable to the Bash command path.

## Host validation

From repo root: `python3 -m unittest discover -s ncrox-pkg-live -p 'test_*.py' -v`.
Tests compile with host `cc -Wall -Wextra -Werror` and verify diagnostics, read-only listing (no directory creation), and that both remote/local installs fail closed.

## Builder integration (not connected to workflow)

1. Restore the isolated builder and its pinned inputs using the existing restoration procedure; do not modify `.github/workflows/ncrox-android.yml`.
2. Apply `python3 ncrox-pkg-live/apply_to_builder.py --builder output/ncrox-runtime-fix/build_combined.py`. The script fails closed if either expected builder anchor is missing or the hook already exists.
3. Set `ANDROID_NDK_HOME` to an installed NDK directory containing `toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang`, then run that restored builder locally or from an explicitly separate build job. It adds `assets/ncrox-pkg/{satanachia-pkg,pkg,SHA256SUMS}` to the staged APK; this is not a workflow change.
4. To actually expose the command in the runtime, the Android setup code must, after it determines the app-private `$PREFIX` and before starting Bash, copy `assets/ncrox-pkg/satanachia-pkg` to `$PREFIX/libexec/satanachia-pkg` and `assets/ncrox-pkg/pkg` to `$PREFIX/bin/pkg`, set the executable bit on both, and preserve the APK-provided bytes. The build hook deliberately does not guess the missing setup hook/prefix location.
5. If connected later, verify on device that `pkg status` reports unconfigured/no repos and both `pkg install` and `pkg install-local` fail. This prototype does not install software.

## Limitations and Android execution investigation

No Android SDK/NDK toolchain or device was available in this workspace. The host C binary compiled and two host tests passed, but the ARM64/Bionic compile, APK asset extraction, Android linker/SELinux execution, Bash PATH hookup and on-device behavior are not verified. Current restored builder can stage assets but its setup bootstrap does not yet extract or invoke them; therefore this commit is an independently linkable integration patch, **not a claim that `pkg` is already live in an APK**. Do not publish it as a ready package manager. There is no uninstall/removal command and the patch does not overwrite or delete existing packages/data.
