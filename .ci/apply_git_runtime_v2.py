#!/usr/bin/env python3
"""Fail-closed CI patch: isolate the Git runtime in filesDir/git-native-runtime-v2.

Run after CI has restored the prepared overlay and before build_combined.py builds.
No Git source/binary, v1 file, symlink, or repository branch is changed by this script.
"""
from __future__ import annotations
import argparse
import difflib
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

BASE_SHA = {
    "ncrox-initial-clone-host/InitialCloneRuntime.java": "76a059073c9a1cd5fae92a7a48c03cd4fa64755c92f290ae203b8689e9f889e3",
    "ncrox-initial-clone-host/InitialCloneRuntimeHostTest.java": "c66e9b7f08798141a81ced601a79ab02232bab8bf9315cfc6c7e5246523095f9",
}
V1 = "git-native-runtime-v1"
V2 = "git-native-runtime-v2"
RUNTIME_DEFAULT = Path("output/ncrox-git-integration/prepared-overlay/java/com/ncrox/satanachia/NativeGitRuntime.java")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def replace_exact(text: str, old: str, new: str, count: int, label: str) -> str:
    actual = text.count(old)
    if actual != count or new in text:
        raise SystemExit(f"refusing source drift in {label}: expected {count} old anchors, found {actual}; v2_present={new in text}")
    return text.replace(old, new)


def transform(runtime_text: str, clone_text: str, test_text: str, check_hashes: bool) -> tuple[str, str, str]:
    for rel, text in (("ncrox-initial-clone-host/InitialCloneRuntime.java", clone_text),
                      ("ncrox-initial-clone-host/InitialCloneRuntimeHostTest.java", test_text)):
        if check_hashes and sha(text) != BASE_SHA[rel]:
            raise SystemExit(f"refusing branch/source drift: {rel} does not match FETCH_HEAD baseline")

    anchor = 'File base = new File(context.getFilesDir(), "git-native-runtime-v1");'
    if runtime_text.count(anchor) != 1 or V2 in runtime_text:
        raise SystemExit("refusing NativeGitRuntime drift: expected one v1 base path and no v2")
    runtime_out = runtime_text.replace(anchor, anchor.replace(V1, V2))

    clone_out = replace_exact(clone_text, '"git-native-runtime-v1"', '"git-native-runtime-v2"', 2,
                              "InitialCloneRuntime")

    # FETCH_HEAD test has ten v1 references: nine active v2 fixture/use paths plus
    # the one old symlink path is added below explicitly as a preservation sentinel.
    test_out = replace_exact(test_text, V1, V2, 10, "InitialCloneRuntimeHostTest")
    imp = "import java.nio.file.Files;\n"
    if test_out.count(imp) != 1 or "import java.nio.file.Path;" in test_out:
        raise SystemExit("refusing host-test import drift")
    test_out = test_out.replace(imp, imp + "import java.nio.file.Path;\n")

    fixture_anchor = '        new File(root, "git-native-runtime-v2/tmp").mkdirs();\n'
    fixture = (fixture_anchor +
        '        // Simulate the old install\'s stale alias; v2 setup must leave it untouched.\n'
        '        File legacyBin = new File(root, "git-native-runtime-v1/bin"); legacyBin.mkdirs();\n'
        '        File legacyTarget = new File(root, "legacy-target"); legacyTarget.createNewFile();\n'
        '        Files.createSymbolicLink(new File(legacyBin, "git").toPath(), legacyTarget.toPath());\n')
    if test_out.count(fixture_anchor) != 1:
        raise SystemExit("refusing host-test fixture drift")
    test_out = test_out.replace(fixture_anchor, fixture)

    success_anchor = '        ok("SUCCESS".equals(result), "successful clone publishes");\n'
    preservation = (success_anchor +
        '        Path oldAlias = new File(success, "git-native-runtime-v1/bin/git").toPath();\n'
        '        ok(Files.isSymbolicLink(oldAlias)\n'
        '                && Files.readSymbolicLink(oldAlias).equals(new File(success, "legacy-target").toPath()),\n'
        '                "legacy v1 alias and its sentinel target remain untouched");\n')
    if test_out.count(success_anchor) != 1:
        raise SystemExit("refusing host-test assertion drift")
    test_out = test_out.replace(success_anchor, preservation)

    # Ensure only the preservation fixture retains v1; all operational paths are v2.
    if test_out.count(V1) != 2 or test_out.count(V2) != 10:
        raise SystemExit(f"postcondition failed: v1={test_out.count(V1)}, v2={test_out.count(V2)}")
    return runtime_out, clone_out, test_out


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    except BaseException:
        try: os.unlink(name)
        except OSError: pass
        raise


def patch_text(items: list[tuple[str, str, str]]) -> str:
    chunks = []
    for name, old, new in items:
        chunks.extend(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                           fromfile="a/" + name, tofile="b/" + name))
    return "".join(chunks)


def self_test(repo: Path, diagnosis: Path) -> None:
    def git_show(rel: str) -> str:
        return subprocess.check_output(["git", "-C", str(repo), "show", "FETCH_HEAD:" + rel], text=True)
    clone_rel = "ncrox-initial-clone-host/InitialCloneRuntime.java"
    test_rel = "ncrox-initial-clone-host/InitialCloneRuntimeHostTest.java"
    clone, test = git_show(clone_rel), git_show(test_rel)
    # NativeGitRuntime is generated/restored CI input, not tracked in FETCH_HEAD.
    # Use the supplied prepared source only to verify the single path anchor;
    # reverse its v2 path to model the current CI v1 source for the exact diff.
    supplied = read(diagnosis / "java/NativeGitRuntime.java")
    src_anchor = 'File base = new File(context.getFilesDir(), "git-native-runtime-v2");'
    if supplied.count(src_anchor) != 1:
        raise SystemExit("candidate NativeGitRuntime lacks the expected unique base-path anchor")
    runtime = supplied.replace(src_anchor, src_anchor.replace(V2, V1))
    routed, cloned, tested = transform(runtime, clone, test, check_hashes=True)
    if routed.replace(V2, V1) != runtime:
        raise SystemExit("runtime patch changed text outside the directory literal")
    if cloned.replace(V2, V1) != clone:
        raise SystemExit("clone patch changed text outside the two directory literals")
    diff = patch_text([
        ("output/ncrox-git-integration/prepared-overlay/java/com/ncrox/satanachia/NativeGitRuntime.java", runtime, routed),
        (clone_rel, clone, cloned),
        (test_rel, test, tested),
    ])
    out = diagnosis / "git-runtime-v2-minimal.patch"
    atomic_write(out, diff)
    print("PASS: FETCH_HEAD host sources/hash anchors validated")
    print("PASS: only runtime path literals + stale-v1 preservation regression changed")
    print(f"Wrote {out}")


def apply(root: Path, runtime_path: Path) -> None:
    paths = [runtime_path, root / "ncrox-initial-clone-host/InitialCloneRuntime.java",
             root / "ncrox-initial-clone-host/InitialCloneRuntimeHostTest.java"]
    if any(not p.is_file() for p in paths):
        raise SystemExit("refusing: one or more expected CI input files are missing")
    texts = [read(p) for p in paths]
    changed = transform(*texts, check_hashes=True)
    # All validation is complete before any write; replacements are atomic per file.
    for p, text in zip(paths, changed):
        atomic_write(p, text)
    print("PASS: Git runtime + clone host + regression test now use v2; v1 untouched")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=Path("."), help="CI workspace root")
    ap.add_argument("--runtime", type=Path, default=None, help="restored NativeGitRuntime.java")
    ap.add_argument("--self-test", action="store_true", help="validate against local git show FETCH_HEAD and emit minimal patch")
    ap.add_argument("--diagnosis", type=Path, default=None)
    a = ap.parse_args()
    root = a.root.resolve()
    diag = (a.diagnosis or (root / "output/ncrox-git-runtime-v2-diagnosis")).resolve()
    if a.self_test:
        self_test(root, diag)
    else:
        runtime = a.runtime or (root / RUNTIME_DEFAULT)
        if not runtime.is_absolute(): runtime = root / runtime
        apply(root, runtime)

if __name__ == "__main__":
    main()
