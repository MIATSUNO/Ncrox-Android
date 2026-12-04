set -euo pipefail
python - <<'PY'
import base64, gzip, hashlib, json
from pathlib import Path
folder = Path('.ci-inputs/manifest-parts')
parts = sorted(folder.glob('part*.b64'))
expected = [f'part{i:03}.b64' for i in range(1, 27)]
if [p.name for p in parts] != expected:
    raise SystemExit('manifest fragment set incomplete or unexpected')
encoded = ''.join(p.read_text(encoding='ascii').strip() for p in parts)
raw = gzip.decompress(base64.b64decode(encoded, validate=True))
if hashlib.sha256(raw).hexdigest() != '5aec11dbff3cae94fadf2102f5d392ecfec765d7e1b71979f682e8793b24096e':
    raise SystemExit('reconstructed manifest SHA-256 mismatch')
manifest = json.loads(raw)
if manifest.get('schema') != 'ncrox-git-python-ci-inputs-v1':
    raise SystemExit('unsupported manifest schema')
destination = Path('.ci-inputs/required-inputs.json')
if destination.exists():
    raise SystemExit('refusing to overwrite an existing manifest')
destination.parent.mkdir(parents=True, exist_ok=True)
destination.write_bytes(raw)
runner_parts = sorted(Path('.ci-inputs/runner-parts').glob('part*.b64'))
if [p.name for p in runner_parts] != ['part001.b64', 'part002.b64']:
    raise SystemExit('runner fragment set incomplete or unexpected')
runner_raw = gzip.decompress(base64.b64decode(''.join(p.read_text(encoding='ascii').strip() for p in runner_parts), validate=True))
runner_spec = manifest['groups']['runner_script']['files']
if len(runner_spec) != 1 or len(runner_raw) != runner_spec[0]['bytes'] or hashlib.sha256(runner_raw).hexdigest() != runner_spec[0]['sha256']:
    raise SystemExit('reconstructed runner size/hash mismatch')
runner_path = Path(runner_spec[0]['path'])
if runner_path.exists():
    raise SystemExit('refusing to overwrite an existing runner')
runner_path.parent.mkdir(parents=True, exist_ok=True)
runner_path.write_bytes(runner_raw)
print('Reconstructed and SHA-256 verified manifest and build runner')
PY
