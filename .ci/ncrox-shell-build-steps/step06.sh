set -euo pipefail
apk=output/ncrox-ci-work/out/Satanachia-Ncrox.apk
"$ANDROID_HOME/build-tools/35.0.0/zipalign" -c 4 "$apk"
python3 - <<'PY'
import zipfile, hashlib
p='output/ncrox-ci-work/out/Satanachia-Ncrox.apk'
with zipfile.ZipFile(p) as z:
    names=set(z.namelist())
    if 'lib/arm64-v8a/libncroxclone.so' not in names: raise SystemExit('clone helper absent')
    if b'InitialCloneRuntime' not in z.read('classes3.dex'): raise SystemExit('clone runtime absent')
    if 'lib/arm64-v8a/libsatan-st.so' not in names: raise SystemExit('satan-st helper absent')
    dex=z.read('classes3.dex')
    if b'SatanStPermissionBridge' not in dex: raise SystemExit('satan-st bridge absent')
    if 'lib/arm64-v8a/libbash.so' not in names: raise SystemExit('native Bash payload absent')
    # The packaged Git/runtime must retain Git's environment-variable parser.
    # Search only runtime payload entries, not Java DEX/source metadata.
    git_env_markers=[]
    for name in names:
        if name.startswith('lib/') or name.startswith('assets/'):
            if b'GIT_TEMPLATE_DIR' in z.read(name): git_env_markers.append(name)
    if not git_env_markers: raise SystemExit('packaged Git/runtime has no GIT_TEMPLATE_DIR support marker')
print('APK SHA-256:', hashlib.sha256(open(p,'rb').read()).hexdigest())
PY
