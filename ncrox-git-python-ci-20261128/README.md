# Ncrox Git/Python CI bundle

This branch contains a test-build input bundle. Source payload parts are base64-encoded gzip tar stream chunks under `ncrox-git-python-ci-20261128/parts/`; concatenate in numeric order, base64-decode, then extract into the repository root. Verify each extracted file against `required-inputs.json` before running the build. Do not use this build to update the original app: it uses a separate test package ID and ephemeral signing.
