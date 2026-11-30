# Android pkg core integration v1

Isolated APK overlay. The exact core source is SHA-256 pinned in `pkg_android_build.py`; the Android binary compiles with an all-zero catalog digest. Android exposes only `pkg status`, `pkg list`, and `pkg abi`. `install`, `remove`, and other mutating or unsupported operations exit disabled. No Store, network catalog, file installation, or user-data executable writes are included.

The executable is an AArch64 ELF64 PIE linked to `/system/bin/linker64` and Bionic, packaged only as `lib/arm64-v8a/libncrox_pkg.so` so Android's native-library extraction path is used. Bash receives a function through its inherited-function environment, while `PkgRuntime` confirms the resolved executable is inside `nativeLibraryDir` and PREFIX is private under Bash HOME. This is static/build assurance, not Android runtime proof.
