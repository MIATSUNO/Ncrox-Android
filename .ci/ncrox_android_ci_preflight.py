#!/usr/bin/env python3
"""Read-only static guard for the active Android workflow; no app code is run."""
from pathlib import Path
import re
import sys

workflow = Path(".github/workflows/ncrox-android.yml")
text = workflow.read_text(encoding="utf-8")
flat = re.sub(r"\s+", " ", text)

# These assertions deliberately track contracts that exist in the published
# Android workflow. Do not couple preflight to files available only in a local
# checkout or an inactive prototype.
required = {
    "least-privilege workflow permission": "permissions: contents: read",
    "dispatchable workflow": "workflow_dispatch:",
    "pinned main-source commit": "expected_main='9ee4241395e22be29969473af824b1a08028b5fb'",
    "pinned manifest SHA-256": "5aec11dbff3cae94fadf2102f5d392ecfec765d7e1b71979f682e8793b24096e",
    "strict fragment decoding": "base64.b64decode(encoded, validate=True)",
    "manifest decompression": "gzip.decompress(",
    "manifest hash verification": "hashlib.sha256(raw).hexdigest()",
    "no overwrite of existing manifest": "refusing to overwrite an existing manifest",
    "pinned shard source integrity": "git_blob_sha(source) != expected_blob_sha[name]",
    "staged shard copy SHA-256 verification": "source_sha256 != destination_sha256",
    "no overwrite of staged bundle": "refusing to overwrite pre-existing bundle shards",
    "pkg integration from the active repository path": "python3 ncrox-pkg-core-android-v1/pkg_android_build.py --root \"$GITHUB_WORKSPACE\"",
    "pkg test suite": "python3 -m unittest discover -s ncrox-pkg-core-android-v1 -p 'test_*.py' -v",
    "pkg runner patch step": "python3 ncrox-pkg-core-android-v1/pkg_android_build.py --root \"$GITHUB_WORKSPACE\" --patch-runner",
    "initial clone runtime wiring": 'InitialCloneRuntime.schedule(context, git, new File(nativeDir, "libncroxclone.so"), entries);',
    "clone builder self-test": "ncrox-initial-clone-host/patch_combined_builder.py output/ncrox-ci-work/build_combined.py --self-test",
    "clone builder patch": "ncrox-initial-clone-host/patch_combined_builder.py output/ncrox-ci-work/build_combined.py",
    "parallel app output only": "output/ncrox-ci-work/out/Satanachia-Ncrox.apk",
    "parallel package identity": "org.ncrox.parallel124",
    "expected public app label": "application-label:'Satanachia Ncrox'",
    "aligned APK verification": "zipalign\" -c 4 \"$apk\"",
    "clone native payload verification": "lib/arm64-v8a/libncroxclone.so",
    "clone runtime DEX verification": "InitialCloneRuntime",
    "ephemeral signing-key cleanup": 'rm -f "$RUNNER_TEMP/ncrox-ci-test.p12"',
}
missing = [name for name, value in required.items() if value not in flat]
if missing:
    print("Missing active workflow safeguards/contracts:", *missing, sep="\n - ", file=sys.stderr)
    raise SystemExit(1)

# The workflow must build a separate package/artifact, never the original app.
forbidden = {
    "unreviewed satan-st integration": r"satan[-_]st|satanst",
    "original APK artifact target": r"Satanachia\.apk",
    "original installed package target": r"com\.ncrox\.satanachia",
}
violations = [name for name, pattern in forbidden.items() if re.search(pattern, text, re.IGNORECASE)]
if violations:
    print("Forbidden original-app or unreviewed integration reference:", *violations, sep="\n - ", file=sys.stderr)
    raise SystemExit(1)

print(f"PASS: {len(required)} active-workflow safeguards/contracts; pkg and initial-clone chain retained")
print("PASS: build target is a separate parallel package; original app identity/artifact is not targeted")
print("PASS: active workflow has no satan-st integration")
print("SCOPE: static only; no builder, APK output, signing, release, install, or device test")
