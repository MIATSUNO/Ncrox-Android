#!/usr/bin/env python3
"""Read-only static guard for the Android CI workflow; no app code is run."""
from pathlib import Path
import re
import sys

workflow = Path(".github/workflows/ncrox-android.yml")
text = workflow.read_text(encoding="utf-8")
required = [
    "contents: read",
    "9ee4241395e22be29969473af824b1a08028b5fb",
    "ncrox-pkg-core-android-v1/pkg_android_build.py",
    "unittest discover -s ncrox-pkg-core-android-v1",
    "ncrox-builder-compat/patch_clone_pkg_chain.py",
    "InitialCloneRuntime.schedule(context, git",
    "org.ncrox.parallel124",
    "1.2.2",
    "output/ncrox-ci-work/out/Satanachia-Ncrox.apk",
    "zipalign",
    "retention-days: 7",
    "ncrox-ci-test.p12",
    "rm -f",
]
missing = [value for value in required if value not in text]
if missing:
    print("Missing active CI safeguards/contracts:", *missing, sep="\n - ", file=sys.stderr)
    raise SystemExit(1)
if re.search(r"satan[-_]st|satanst", text, re.IGNORECASE):
    raise SystemExit("Unreviewed satan-st integration appears in active workflow")
if "Satanachia.apk" in text or "package=\"com.ncrox.satanachia\"" in text:
    raise SystemExit("Original APK identity or release target referenced")
print(f"PASS: {len(required)} static contracts; pkg and initial-clone chain retained")
print("PASS: active workflow does not integrate satan-st or target original APK")
print("SCOPE: no builder, APK output, signing, release, install, or device test")
