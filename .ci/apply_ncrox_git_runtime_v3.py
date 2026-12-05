#!/usr/bin/env python3
"""Apply the pinned fail-closed Git runtime v3 overlay and emit safe diagnostics."""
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
MESSAGE = "CI parallel126 Git runtime v3 retry1"
PATCH_GZ = ".ci/ncrox-git-runtime-v3.patch.gz.b64"
PATCH_GZ_SHA256 = "8688c95c74e5e737c81fa4a52f5486340ebfbf17eb3006795e5f728e07db89a6"
PATCH_SHA256 = "010443833a6a7034585c8bb66f411fe70456cb568fbd8eeffebddcab65b7107a"
INPUTS = {
    PATCH_GZ: "7cb8e901c21e5218a5f893110ea66eeadd5e8d499a619adcd5e738f38f641597",
    "output/ncrox-git-integration/prepared-overlay/java/com/ncrox/satanachia/NativeGitRuntime.java": "4e848c503f17f00c20b3faea5f90936ad130ab397264701f9f6b6a547edc23da",
    # This is the real file after apply_git_runtime_v2.py, not the branch fixture.
    "ncrox-initial-clone-host/InitialCloneRuntime.java": "6e344cd1edbc892e37ba4b56ee93b4f1171c154398ee152a9fcac8a25de8a9ec",
    # step05 composes pkg after clone; pin the complete builder input.
    "output/ncrox-ci-work/build_combined.py": "4696b2a4c0e2d104bc5a92f38d63f4f50ba9a84845ca881b1775096bf659d8ef",
}
OUTPUTS = {
    "output/ncrox-git-integration/prepared-overlay/java/com/ncrox/satanachia/NativeGitRuntime.java": "d3a76c76008e166901e4fd3706f08f2df5ff4aeb5b65e755ba260ef6d5fd0e55",
    "ncrox-initial-clone-host/InitialCloneRuntime.java": "1ca19a1e2b351f85b3f63ffee5ca66ef766a3cb66c7b1dc285a739c01dd25d0b",
    "output/ncrox-ci-work/build_combined.py": "4b616c47d19e49f144ee3fca7140d0ffe92527e5981af6bd0523e7b24dcca818",
    "ncrox-initial-clone-host/NativeGitRuntimeV3Paths.java": "42f7dce90716f9e166ae9ce2afc1f8bfb127d360a9f14ece8aedf9967f5a67c5",
}
DIAGNOSTICS = []


def checked_file(relative, digest):
    path = ROOT / relative
    if path.is_symlink() or not path.is_file():
        record = {"path": relative, "expected_sha256": digest, "actual_sha256": None,
                  "status": "symlink" if path.is_symlink() else "missing"}
        DIAGNOSTICS.append(record)
        print("v3-check " + json.dumps(record, sort_keys=True))
        raise SystemExit("missing/unsafe v3 input or output: " + relative)
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    record = {"path": relative, "expected_sha256": digest, "actual_sha256": actual,
              "status": "match" if actual == digest else "mismatch"}
    DIAGNOSTICS.append(record)
    print("v3-check " + json.dumps(record, sort_keys=True))
    if actual != digest:
        raise SystemExit(f"SHA-256 mismatch for {relative}: expected={digest} actual={actual}")
    return path


def emit_diagnostics():
    payload = {"format": 1, "branch": os.environ.get("GITHUB_REF"),
               "head_commit_message": MESSAGE, "checks": DIAGNOSTICS}
    try:
        temp = Path(os.environ.get("RUNNER_TEMP", "/tmp")).resolve()
        temp.mkdir(parents=True, exist_ok=True)
        report = temp / "ncrox-git-runtime-v3-diagnostics.json"
        report.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            lines = ["## Git runtime v3 overlay diagnostics", "", "| Path/stage | Status | Expected SHA-256 | Actual SHA-256 |", "|---|---|---|---|"]
            for row in DIAGNOSTICS:
                lines.append(f"| `{row.get('path', row.get('stage', 'guard'))}` | {row.get('status', 'info')} | `{row.get('expected_sha256', '')}` | `{row.get('actual_sha256', '')}` |")
            with open(summary, "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        print("Git runtime v3 diagnostic artifact: " + str(report))
    except Exception as exc:
        print("::warning::Could not write v3 diagnostic report: " + str(exc))


def main():
    try:
        ref = os.environ.get("GITHUB_REF")
        if ref != "refs/heads/" + BRANCH:
            raise SystemExit("unexpected branch; refusing Git runtime v3 overlay")
        event_path = Path(os.environ["GITHUB_EVENT_PATH"])
        event = json.loads(event_path.read_text(encoding="utf-8"))
        if event.get("head_commit", {}).get("message") != MESSAGE:
            raise SystemExit("unexpected CI trigger; refusing Git runtime v3 overlay")

        paths = {name: checked_file(name, digest) for name, digest in INPUTS.items()}
        compressed = base64.b64decode(paths[PATCH_GZ].read_bytes().strip(), validate=True)
        if hashlib.sha256(compressed).hexdigest() != PATCH_GZ_SHA256:
            raise SystemExit("compressed patch SHA-256 mismatch")
        patch = gzip.decompress(compressed)
        if hashlib.sha256(patch).hexdigest() != PATCH_SHA256:
            raise SystemExit("decompressed patch SHA-256 mismatch")

        runner_temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix="ncrox-v3-patch-", dir=runner_temp) as temp_dir:
            patch_path = Path(temp_dir) / "ncrox-git-runtime-v3.patch"
            patch_path.write_bytes(patch)
            for mode, label in (("--check", "git apply --check"), (None, "git apply")):
                args = ["git", "apply"]
                if mode:
                    args.append(mode)
                args.extend(["--whitespace=error", str(patch_path)])
                result = subprocess.run(args, cwd=ROOT, text=True, capture_output=True)
                DIAGNOSTICS.append({"stage": label, "status": "pass" if result.returncode == 0 else "failure",
                                    "returncode": result.returncode, "stdout": result.stdout[-3000:],
                                    "stderr": result.stderr[-3000:]})
                if result.returncode != 0:
                    detail = (result.stderr or result.stdout or "no git output").strip()[-1200:]
                    raise SystemExit(label + " failed: " + detail)
                if result.stdout:
                    print(result.stdout.rstrip())
                if result.stderr:
                    print(result.stderr.rstrip())

        for relative, digest in OUTPUTS.items():
            checked_file(relative, digest)
        print("PASS: v3 overlay hashes, post-v2 real inputs, and git apply --check")
    except BaseException as exc:
        detail = str(exc).replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        DIAGNOSTICS.append({"stage": "failure", "status": "failure", "message": str(exc)})
        print("::error title=Git runtime v3 diagnostic::" + detail)
        raise
    finally:
        emit_diagnostics()


if __name__ == "__main__":
    main()
