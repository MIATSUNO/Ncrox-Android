#!/usr/bin/env python3
"""Fail-closed CI overlay; only edits the disposable decoded APK/build workspace."""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

PINS = {
    "builder": "957602be0b56e46aec0c03fa4f04a4c4286c8cb8e3d8b797a96c3db50fe5d9f0",
    "hooks": "f86f878659d2b97cca66cf2e04ca0d123dc14acd2ccfd6c3ed5a51741a39870a",
    "manifest": "98c0ba1ccd05674be2a997d236c7ba41f6b82efa29b07749d7f6e8fb62509ea3",
    "bootstrap_before": "7b91d5ec91154844a66a3a2962b94419ae1ffa5d68e00c4d20176515c31a423e",
    "bootstrap_source": "56673af50c1641d80708da6797766cde3f08494b9d2fb4a80f68d50c71d64c5b",
    "bootstrap_input": "05c933e1b1006b90cfff1c7f2c329d76df50538f3d8ce09af6aa958fb5e7f3ae",
    "bootstrap_compiled": "f204ba29f96a001bd5d2357ae47273d3da9cd6a01e751ac22f242fa0000a5df4",
    "satan_st": "a4aa94cc05ecbea102ba3e3ab39f0e9da6ddb65a8365ea35dc6c7739946138cd",
}
PERMISSION = "android.permission.MANAGE_EXTERNAL_STORAGE"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def need(ok: bool, why: str) -> None:
    if not ok:
        raise SystemExit("satan-st overlay refused: " + why)


# The current bootstrap preserves the incoming PATH, while the pinned active hook
# still matches its prior literal form. Re-express only that exact block so the
# hook can apply its equivalent PATH-preserving replacement in the real build.
CURRENT_PATH_BLOCK = '''        String priorPath = env.get("PATH");
        if (priorPath == null || priorPath.isEmpty()) priorPath = "/system/bin:/system/xbin";
        env.put("PATH", new File(new File(home, ".local"), "bin").getAbsolutePath() + ":" + priorPath);'''
HOOK_PATH_BLOCK = '''        env.put("PATH", new File(new File(home, ".local"), "bin").getAbsolutePath()
                + ":/system/bin:/system/xbin");'''


def compatible_bootstrap(source: Path) -> bytes:
    text = source.read_text(encoding="utf-8")
    need(text.count(CURRENT_PATH_BLOCK) == 1,
         "current bootstrap PATH block drifted; refusing hook adaptation")
    adapted = text.replace(CURRENT_PATH_BLOCK, HOOK_PATH_BLOCK)
    data = adapted.encode("utf-8")
    need(hashlib.sha256(data).hexdigest() == PINS["bootstrap_input"],
         "adapted current bootstrap differs from reviewed hook input")
    return data


def checked(root: Path, rel: str, *, must_exist: bool = True) -> Path:
    p = root / rel
    need(p.resolve().is_relative_to(root), "path escapes CI workspace: " + rel)
    cur = root
    for part in Path(rel).parts:
        cur = cur / part
        need(not cur.is_symlink(), "symlink path refused: " + rel)
    if must_exist:
        need(p.is_file(), "required file missing: " + rel)
    return p


def atomic_replace(path: Path, data: bytes) -> None:
    fd, temp_name = tempfile.mkstemp(prefix=".satan-st-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp_name, path)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)


def safe_mkdirs(root: Path, rel: str) -> Path:
    cur = root
    for part in Path(rel).parts:
        cur = cur / part
        need(not cur.is_symlink(), "symlink directory refused: " + str(cur.relative_to(root)))
        if not cur.exists():
            cur.mkdir()
        need(not cur.is_symlink() and cur.is_dir(), "unsafe/non-directory path: " + str(cur.relative_to(root)))
    need(cur.resolve().is_relative_to(root), "directory escaped CI workspace: " + rel)
    return cur


def staged_file(path: Path, data: bytes) -> Path:
    fd, name = tempfile.mkstemp(prefix=".satan-st-stage-", dir=path.parent)
    tmp = Path(name)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    return tmp


def apply(root: Path, source_dir: Path) -> None:
    root = root.resolve(strict=True)
    raw_source = source_dir if source_dir.is_absolute() else root / source_dir
    need(not raw_source.is_symlink(), "overlay source directory cannot be a symlink")
    source_dir = raw_source.resolve(strict=True)
    need(source_dir.is_relative_to(root), "overlay source directory must be inside the isolated workspace")

    builder = checked(root, "output/ncrox-ci-work/build_combined.py")
    hooks = checked(root, "output/ncrox-ci-work/native_hooks.py")
    manifest = checked(root, "output/ncrox-original-analysis/apk-patch/AndroidManifest.xml")
    bootstrap = checked(root, "output/ncrox-python-integration/PythonBashBootstrap.java")
    bash_func = checked(root, str((source_dir / "satan-st.bash").relative_to(root)))
    java_after = checked(root, str((source_dir / "PythonBashBootstrap.java").relative_to(root)))

    for label, path, expected in (
        ("active composition builder", builder, PINS["builder"]),
        ("restored native hooks", hooks, PINS["hooks"]),
        ("unpatched base manifest", manifest, PINS["manifest"]),
        ("pinned Python bootstrap", bootstrap, PINS["bootstrap_before"]),
        ("reviewed satan-st function", bash_func, PINS["satan_st"]),
        ("current bootstrap overlay source", java_after, PINS["bootstrap_source"]),
    ):
        need(sha(path) == expected, label + " SHA-256 mismatch")

    btxt = builder.read_text(encoding="utf-8")
    need("PYASSET=PY/'overlay/assets'" in btxt, "builder asset root changed")
    need("for p in PYASSET.rglob('*')" in btxt and "copy(p,stage/'assets'/p.relative_to(PYASSET))" in btxt,
         "builder no longer packages the verified Python asset tree")
    htxt = hooks.read_text(encoding="utf-8")
    need("PkgRuntime" not in htxt and "NativeGitRuntime" in htxt,
         "unexpected package/runner patch state before overlay")
    jtxt = java_after.read_text(encoding="utf-8")
    for marker in ('context.getAssets().open("ncrox-python/bash/satan-st")',
                   'export SATAN_ST_PACKAGE', 'installRcFile('):
        need(marker in jtxt, "bootstrap overlay missing required marker: " + marker)
    subprocess.run(["bash", "-n", str(bash_func)], check=True)

    # Adapt the newest preserved-PATH bootstrap to the exact input contract of
    # the pinned hook, then prove the real hook restores equivalent semantics.
    java_input = compatible_bootstrap(java_after)
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("active_native_hooks", hooks)
    need(spec is not None and spec.loader is not None, "cannot load pinned native_hooks")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory(prefix="satan-st-bootstrap-check-") as td:
        compat_source = Path(td) / "PythonBashBootstrap.input.java"
        transformed = Path(td) / "PythonBashBootstrap.java"
        compat_source.write_bytes(java_input)
        module.prepare_python(compat_source, transformed)
        compiled_text = transformed.read_text(encoding="utf-8")
        need(sha(transformed) == PINS["bootstrap_compiled"],
             "active bootstrap transformation differs from reviewed output")
        need("LinuxRuntime.Launch bash = original;" in compiled_text
             and 'env.containsKey("PATH")' in compiled_text,
             "active bootstrap transformation lost launcher/PATH contract")

    text = manifest.read_text(encoding="utf-8")
    need(text.count("<manifest") == 1 and text.count("</manifest>") == 1,
         "manifest root is not unique")
    need(PERMISSION not in text, "storage permission already present; refusing duplicate patch")
    root_start = re.search(r"<manifest\b[^>]*>", text)
    need(root_start is not None, "cannot find manifest opening tag")
    updated_manifest = (text[:root_start.end()]
                        + f'\n    <uses-permission android:name="{PERMISSION}"/>\n'
                        + text[root_start.end():]).encode("utf-8")

    asset_rel = "output/ncrox-python-integration/overlay/assets/ncrox-python/bash/satan-st"
    asset = checked(root, asset_rel, must_exist=False)
    need(not asset.exists() and not asset.is_symlink(), "satan-st asset destination already exists")
    asset_parent = safe_mkdirs(root, str(Path(asset_rel).parent))
    need(asset_parent == asset.parent and not asset.exists() and not asset.is_symlink(),
         "asset destination changed during preflight")

    # Stage all outputs before mutating any input. Existing bootstrap/manifest
    # are replaced atomically; the new asset uses link(2) so a race cannot clobber.
    original_bootstrap, original_manifest = bootstrap.read_bytes(), manifest.read_bytes()
    temps: list[Path] = []
    committed_bootstrap = committed_manifest = created_asset = False
    try:
        t_boot = staged_file(bootstrap, java_input); temps.append(t_boot)
        t_manifest = staged_file(manifest, updated_manifest); temps.append(t_manifest)
        t_asset = staged_file(asset, bash_func.read_bytes()); temps.append(t_asset)
        need(sha(builder) == PINS["builder"] and sha(hooks) == PINS["hooks"],
             "active composition changed after preflight")
        need(sha(manifest) == PINS["manifest"] and sha(bootstrap) == PINS["bootstrap_before"],
             "staging inputs changed after preflight")
        need(not asset.exists() and not asset.is_symlink(), "asset destination appeared before commit")
        os.replace(t_boot, bootstrap); committed_bootstrap = True
        os.replace(t_manifest, manifest); committed_manifest = True
        os.link(t_asset, asset); created_asset = True
        t_asset.unlink()
        need(sha(asset) == PINS["satan_st"] and sha(bootstrap) == PINS["bootstrap_input"],
             "staged file hash mismatch")
        need(PERMISSION in manifest.read_text(encoding="utf-8"), "manifest permission staging failed")
    except Exception:
        if created_asset and asset.exists() and sha(asset) == PINS["satan_st"]:
            asset.unlink()
        if committed_manifest:
            atomic_replace(manifest, original_manifest)
        if committed_bootstrap:
            atomic_replace(bootstrap, original_bootstrap)
        raise
    finally:
        for tmp in temps:
            if tmp.exists(): tmp.unlink()
    print("PASS: staged current satan-st; only manifest, Python bootstrap, and one asset changed")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path.cwd(), help="isolated GitHub Actions workspace")
    ap.add_argument("--source-dir", type=Path, help="defaults to ROOT/ncrox-satan-st")
    a = ap.parse_args()
    root = a.root.resolve()
    source = a.source_dir or (root / "ncrox-satan-st")
    apply(root, source)


if __name__ == "__main__":
    main()
