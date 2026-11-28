#!/usr/bin/env python3
"""Restore and verify the chunked Ncrox CI input bundle in a checkout."""
import argparse, base64, hashlib, json, os, pathlib, re, sys, tarfile, tempfile

BASE = pathlib.Path(__file__).resolve().parent
PARTS = BASE / "parts"
MANIFEST = BASE / "required-inputs.json"

def sha256_stream(f):
    h = hashlib.sha256()
    while True:
        b = f.read(1024 * 1024)
        if not b: break
        h.update(b)
    return h.hexdigest()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo-root", default=".")
    args = ap.parse_args()
    root = pathlib.Path(args.repo_root).resolve()
    idx = json.loads((PARTS / "index.json").read_text())
    manifest = json.loads(MANIFEST.read_text())
    expected = {x["path"]: x for group in manifest["groups"].values() for x in group["files"]}
    if idx.get("schema") != "ncrox-chunked-tar-v1" or idx.get("input_count") != len(expected):
        raise SystemExit("Bundle index/required-inputs mismatch")
    archive_hash = hashlib.sha256()
    with tempfile.NamedTemporaryFile(prefix="ncrox-inputs-", suffix=".tar.gz") as archive:
        for part in idx["parts"]:
            name = part["name"]
            if not re.fullmatch(r"part-[0-9]{4,6}\.b64", name): raise SystemExit("Unsafe part name")
            p = PARTS / name
            encoded = p.read_bytes()
            if len(encoded) != part["base64_bytes"]: raise SystemExit(f"Part length mismatch: {name}")
            raw = base64.b64decode(encoded, validate=True)
            if len(raw) != part["bytes"] or hashlib.sha256(raw).hexdigest() != part["sha256"]:
                raise SystemExit(f"Part checksum mismatch: {name}")
            archive.write(raw); archive_hash.update(raw)
        archive.flush()
        if archive_hash.hexdigest() != idx["archive_sha256"]: raise SystemExit("Archive SHA-256 mismatch")
        archive.seek(0)
        seen = set()
        with tarfile.open(fileobj=archive, mode="r:gz") as tf:
            for member in tf:
                name = member.name
                if name not in expected or name in seen or not member.isfile():
                    raise SystemExit(f"Unexpected/duplicate/non-file archive member: {name}")
                target = (root / name).resolve()
                if not target.is_relative_to(root): raise SystemExit(f"Path escapes checkout: {name}")
                meta = expected[name]
                if member.size != meta["bytes"]: raise SystemExit(f"Size mismatch: {name}")
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(member)
                h = hashlib.sha256(); size = 0
                with target.open("wb") as dst:
                    while True:
                        b = src.read(1024 * 1024)
                        if not b: break
                        dst.write(b); h.update(b); size += len(b)
                if size != meta["bytes"] or h.hexdigest() != meta["sha256"]:
                    target.unlink(missing_ok=True); raise SystemExit(f"Input hash mismatch: {name}")
                target.chmod(0o755 if name.endswith((".py", ".sh")) else 0o644)
                seen.add(name)
    if seen != set(expected):
        missing = sorted(set(expected) - seen)
        raise SystemExit(f"Archive missing {len(missing)} inputs: {missing[:5]}")
    print(f"Restored and SHA-256 verified {len(seen)} input files")

if __name__ == "__main__": main()
