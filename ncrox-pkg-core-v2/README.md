# Satanachia Ncrox native package core (v2)

An isolated, fail-closed C core for managing **one immutable native ELF executable per package version** in the app-private `$PREFIX`. This is not the Satanachia Store UI, a general-purpose package format, or a network installer.

## Trust model

- `etc/satanachia/packages.catalog` is authenticated by a SHA-256 digest compiled into this binary as `PKG_CATALOG_SHA256`. The all-zero default deliberately makes installs unavailable. The digest must come from a trusted release/build process; do not accept a catalog and its pin from the same untrusted download.
- Catalog v1 is UTF-8/ASCII text with exact LF line endings:

  ```text
  SATANACHIA-PKG-CATALOG-V1
  <id>\t<version>\t<abi>\t<size-decimal>\t<sha256-lowercase>
  ```

  There is one record per line, no duplicate `(id, version)`, no extra fields, and size is a positive canonical decimal no larger than 64 MiB. `abi` must exactly match `pkg abi`. Android ABI includes the NDK API level, e.g. `aarch64-android-api29`.
- For an Android build, use a supported 64-bit NDK target (currently ARM64 and x86_64) and define the pin at build time, for example:

  ```sh
  "$NDK/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android29-clang" \
    -std=c11 -O2 -Wall -Wextra -Werror \
    '-DPKG_CATALOG_SHA256="<trusted-catalog-sha256>"' \
    pkg_core.c -o pkg
  ```

  Build the catalog for that exact ABI/API and include the catalog file in the same trusted app release. 32-bit Android ELF and unrecognized targets are intentionally unsupported. Host builds are for tests only.
- The catalog digest binds catalog bytes, and each record binds exact package size and file SHA-256. The installer also verifies little-endian ELF64, executable entry point, machine type, and (for dynamic Android executables) the exact Bionic interpreter (`/system/bin/linker64`). The installer never runs package scripts.
- This design has no online key rotation, catalog signature verification, dependency resolver, remote downloader, rollback policy, or package repository. Changing the catalog currently requires building a binary with a new trusted pin. A production release needs a reviewed pin/signature distribution process.

## Operations

Set `PREFIX` to the app's private, owned, non-group/world-writable runtime root. Catalog path is `$PREFIX/etc/satanachia/packages.catalog`.

```sh
pkg abi
pkg status
pkg install <id> <version> <local-native-elf-file>
pkg list
pkg remove <id> <version>
```

- Install accepts only a catalogued, matching native ELF executable. It copies into a private hidden staging directory, rechecks copied bytes and ABI, writes a receipt, fsyncs, then commits with Linux `renameat2(RENAME_NOREPLACE)`. If the atomic no-replace rename is unavailable, installation fails closed. Existing versions are never overwritten; upgrade means adding a new version.
- Removal verifies the receipt, exact directory contents, executable hash, ELF, and ABI before atomically renaming the version directory to a private hidden tombstone. Other versions remain untouched. Tombstone cleanup is best-effort after the logical removal commit; an interrupted/failed cleanup can leave hidden residual files. If validation or atomic rename fails, removal is refused and the visible version is left in place.
- The versioned executable is placed at `$PREFIX/libexec/satanachia/packages/<id>/<version>/<id>`, with `receipt.v1`. No PATH link, shell hook, or package code execution is performed by this core.
- Prefix and managed path components are opened without following symlinks and must be owned by the effective UID and not group/world writable. Files are opened no-follow and must be regular files. This protects against untrusted filesystem entries, not a malicious process running as the same app UID.

## Host verification

```sh
python3 -m unittest discover -s . -p 'test_*.py' -v
```

Tests compile with `-std=c11 -Wall -Wextra -Werror -O2` and use a trusted local catalog fixture. They cover pinned/malformed catalogs, missing or changed pins, ELF/hash checks, symlinks, unsafe writable parents, immutable versions, update/list/remove, tampering, and concurrent installs.

Host tests do **not** establish NDK/Bionic compilation, Android linker behavior, SELinux/execution policy, app integration, runtime PATH/Bash use, downloads, or behavior on a device. No APK or workflow is modified here.
