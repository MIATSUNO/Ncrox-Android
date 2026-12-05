#!/usr/bin/env python3
import base64
import gzip
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
BRANCH = "ncrox-git-python-ci-20261128"
MESSAGE = "CI parallel126 Git runtime v3"
PATCH_GZ = ".ci/ncrox-git-runtime-v3.patch.gz.b64"
PATCH_GZ_SHA256 = "df6a5f4e591a301d2d79d57297a2f484c2c08e06f9118c0f2e62812c4e3c4ad9"
PATCH_SHA256 = "14f8ca282851dc7fb05df5652e010add6502560358d5c73461eb5cdc11438af6"
INPUTS = {
    PATCH_GZ: "3f4e31ace23f35b62a37940d6c2272996232eb905c87da11908ff16f06e8e45a",
    "output/ncrox-git-integration/prepared-overlay/java/com/ncrox/satanachia/NativeGitRuntime.java": "4e848c503f17f00c20b3faea5f90936ad130ab397264701f9f6b6a547edc23da",
    "ncrox-initial-clone-host/InitialCloneRuntime.java": "76a059073c9a1cd5fae92a7a48c03cd4fa64755c92f290ae203b8689e9f889e3",
    "output/ncrox-ci-work/build_combined.py": "490545d30fa5a2d8deafd244c8044e536f850f5f5549b9ddb0d8bec89214dffb",
}
OUTPUTS = {
    "output/ncrox-git-integration/prepared-overlay/java/com/ncrox/satanachia/NativeGitRuntime.java": "d3a76c76008e166901e4fd3706f08f2df5ff4aeb5b65e755ba260ef6d5fd0e55",
    "ncrox-initial-clone-host/InitialCloneRuntime.java": "1ca19a1e2b351f85b3f63ffee5ca66ef766a3cb66c7b1dc285a739c01dd25d0b",
    "output/ncrox-ci-work/build_combined.py": "50310a6fff731865c33db729d27a141a57a1d0a5c25b44f26438a57658b63c5d",
    "ncrox-initial-clone-host/NativeGitRuntimeV3Paths.java": "42f7dce90716f9e166ae9ce2afc1f8bfb127d360a9f14ece8aedf9967f5a67c5",
}


def checked_file(relative, digest):
    path = ROOT / relative
    if path.is_symlink() or not path.is_file():
        raise SystemExit("missing/unsafe v3 input or output: " + relative)
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    if actual != digest:
        raise SystemExit(f"SHA-256 mismatch for {relative}: {actual}")
    return path


def main():
    if os.environ.get("GITHUB_REF") != "refs/heads/" + BRANCH:
        raise SystemExit("unexpected branch; refusing Git runtime v3 overlay")
    event_path = Path(os.environ["GITHUB_EVENT_PATH"])
    event = json.loads(event_path.read_text(encoding="utf-8"))
    if event.get("head_commit", {}).get("message") != MESSAGE:
        raise SystemExit("unexpected CI trigger; refusing Git runtime v3 overlay")

    paths = {name: checked_file(name, digest) for name, digest in INPUTS.items()}
    compressed = base64.b64decode(paths[PATCH_GZ].read_bytes(), validate=True)
    if hashlib.sha256(compressed).hexdigest() != PATCH_GZ_SHA256:
        raise SystemExit("compressed patch SHA-256 mismatch")
    patch = gzip.decompress(compressed)
    if hashlib.sha256(patch).hexdigest() != PATCH_SHA256:
        raise SystemExit("decompressed patch SHA-256 mismatch")

    runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="ncrox-v3-patch-", dir=runner_temp) as temp_dir:
        patch_path = Path(temp_dir) / "ncrox-git-runtime-v3.patch"
        patch_path.write_bytes(patch)
        subprocess.run(["git", "apply", "--check", "--whitespace=error", str(patch_path)], cwd=ROOT, check=True)
        subprocess.run(["git", "apply", "--whitespace=error", str(patch_path)], cwd=ROOT, check=True)

    for relative, digest in OUTPUTS.items():
        checked_file(relative, digest)
    print("PASS: v3 overlay input/output SHA-256 and git apply --check")


if __name__ == "__main__":
    main()
