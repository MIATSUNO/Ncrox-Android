set -euo pipefail
expected_main='9ee4241395e22be29969473af824b1a08028b5fb'
checkout="$GITHUB_WORKSPACE/_main-checkout"
[[ -d "$checkout/.git" ]]
actual="$(git -C "$checkout" rev-parse HEAD)"
[[ "$actual" == "$expected_main" ]] || { echo "Unexpected main checkout: $actual" >&2; exit 1; }
temp_checkout="$RUNNER_TEMP/ncrox-main-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT"
[[ ! -e "$temp_checkout" ]] || { echo 'Refusing to overwrite runner-temp checkout' >&2; exit 1; }
mv -- "$checkout" "$temp_checkout"
[[ "$(git -C "$temp_checkout" rev-parse HEAD)" == "$expected_main" ]]
export NCROX_MAIN_TEMP="$temp_checkout"
python3 - <<'PY'
import hashlib
import os
import shutil
from pathlib import Path

root = Path(os.environ['GITHUB_WORKSPACE'])
main = Path(os.environ['NCROX_MAIN_TEMP'])
expected_blob_sha = {
    'apktool_source_project.tar.gz.part001': '6c81e3e1487d95c51ce7ff183cc4a9f115109b7d',
    'apktool_source_project.tar.gz.part002': '9f75e2d073ade18eb8c0a0b8b6b0886336f387e8',
    'apktool_source_project.tar.gz.part003': '7e0bc6afb4952f4e54101d801622901e27ed25dc',
    'build_tool_inputs.tar.gz.part001': '6d2155a8b59502ae307f7197992b5c755f44b4ee',
    'build_tool_inputs.tar.gz.part002': '89ae708e3dc1a667319c4f3c3c41c4cfeb965479',
    'git_sources.tar.gz.part001': '7a569b47fb320b6da0192aa05095378e375ad718',
    'python_sources.tar.gz.part001': '45e4b243d9dc7efcdea0c8f12f48d022eade189c',
}
expected_main = 'apktool_source_project.tar.gz.part002'
expected_branch = set(expected_blob_sha) - {expected_main}
expected_all = set(expected_blob_sha)
found_branch = {p.name for p in root.glob('*.tar.gz.part*')}
if found_branch != expected_branch:
    raise SystemExit(f'branch shard set mismatch: expected {sorted(expected_branch)}, found {sorted(found_branch)}')
main_file = main / expected_main
if not main_file.is_file() or main_file.is_symlink() or main_file.stat().st_size == 0:
    raise SystemExit('pinned main shard is missing, unsafe, or empty')
sources = {name: root / name for name in expected_branch}
sources[expected_main] = main_file
for name, source in sources.items():
    if not source.is_file() or source.is_symlink() or source.stat().st_size == 0:
        raise SystemExit(f'shard is missing, unsafe, or empty: {name}')
bundle = root / '.ci-inputs' / 'bundles'
if not bundle.is_dir():
    raise SystemExit('bundle directory missing')
if any(bundle.glob('*.tar.gz.part*')):
    raise SystemExit('refusing to overwrite pre-existing bundle shards')
def git_blob_sha(path):
    data = path.read_bytes()
    return hashlib.sha1(b'blob ' + str(len(data)).encode() + bytes([0]) + data).hexdigest()
for name, source in sources.items():
    if git_blob_sha(source) != expected_blob_sha[name]:
        raise SystemExit(f'shard source SHA-1 mismatch: {name}')
    destination = bundle / name
    shutil.copyfile(source, destination)
    source_sha256 = hashlib.sha256(source.read_bytes()).digest()
    destination_sha256 = hashlib.sha256(destination.read_bytes()).digest()
    if source.stat().st_size != destination.stat().st_size or source_sha256 != destination_sha256:
        raise SystemExit(f'shard copy verification failed: {name}')
found_all = {p.name for p in bundle.glob('*.tar.gz.part*')}
if found_all != expected_all:
    raise SystemExit(f'staged shard set mismatch: expected {sorted(expected_all)}, found {sorted(found_all)}')
print(f'Staged and SHA-256 verified {len(found_all)} expected shards from branch and pinned main')
PY
