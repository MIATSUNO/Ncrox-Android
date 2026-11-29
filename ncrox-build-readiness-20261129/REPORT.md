# Satanachia Ncrox build readiness review

Review: 2026-11-29. Scope: feature branch ncrox-git-python-ci-20261128. Main and existing workflow were not edited. No workflow was dispatched and no APK was built in this review.

## Current verified state

- Feature branch was at 21b3cb0b75c41c476415d6004f17a6b00c9b909f during inspection.
- Existing .github/workflows/ncrox-android.yml is separate from main and is manually dispatchable on the feature branch. It restores the Bash/Git/Python input bundle and ncrox-integration-review-20261128 runner composition, performs host preflight/regression checks, builds and checks APK metadata, and uploads Satanachia-Ncrox for seven days. The workflow does not integrate Clone or Store into the app. Its pins are package org.ncrox.parallel123 and versionName 1.2.2; it creates and deletes an ephemeral CI signing key.
- ncrox-integration-review-20261128 is a 10-part archive with expected SHA-256 fd736a6db3c1ad7ec453a4a4b38695ff29317c3e215a92f613e5e6a760ab931a. Its status says Bash/Git/Python and a local package-installer prototype are isolated; Store is not integrated; there is no authenticated repository; workflow/restorer need review and test.
- ncrox-native-composition-20261128 is a 6-part archive with SHA-256 6fcfffd7de4dc5314505672aa841407fba2f675a07ef4e4b88bca5ade6de1099. It reports host-only static checks, no APK, and Store/pkg not integrated.
- ncrox-store-runtime-work-20261128 is a separate 7-part archive with SHA-256 b11964971639f524d77f811f6d39a2988493a4c7dd04d5010b087e2f6393e2d7. Its status says it is not in the active workflow and not Android-tested; Store lacks an authenticated repository and pkg was not demonstrated on Android. The active app workflow explicitly excludes Store.
- No Clone source bundle or verified integration adapter was present in the inspected branch paths.

## Blockers

1. Clone code and an audited, pinned source revision are absent from build inputs; first-run clone is not wired into the app.
2. Store/pkg remains a separate unverified attempt/prototype: no tested app integration, authenticated catalog/index, Android package install/remove, or runtime proof.
3. There is no agreed manifest/hash or integration contract for either overlay. Combining the archives now would risk clobbering files and falsely claiming inclusion.
4. Existing CI checks host behavior and APK metadata, not Android execution, HTTPS clone, TLS, package installation, or data-preserving upgrades.

## Package, signing and data safety

Run #20 is confirmed working as org.ncrox.parallel123 and used an ephemeral signature. A new APK signed with a fresh ephemeral key cannot update an installation of that same package ID. Do not uninstall run #20 or the original app. If a new build uses another ephemeral key, use org.ncrox.parallel124: it installs side-by-side and leaves old app data untouched, but is a separate app/data directory, not an in-place migration. Updating .parallel123 in place requires the exact authorized keystore from run #20, which is not available and must never be committed or printed. No durable signing secret was confirmed. Keep original package com.ncrox.satanachia and main untouched.

## Safe isolated-build improvements

Do not change the existing workflow. After both owning agents hand over code, add a new manual candidate workflow that fails closed until distinct Clone and Store/pkg archives plus an integration manifest are present. Pin source commits, fragment set, archive SHA-256 and per-file hashes. Reject unsafe paths and symlinks; restore into clean staging, apply allowlisted overlays exactly once, and assert expected Clone and Store code/resources exist in the built APK. Run component host tests, compile genuine Java/native sources, then verify app label, package, version, signature fingerprint and final APK SHA-256 before upload. Use .parallel124 for fresh ephemeral signing. Clearly label CI tests as host-only until Galaxy A07 device smoke tests cover first-run clone, TLS, Store list/install/remove, and preservation of prior installs. Never claim a complete APK before the code is integrated and device-tested.

## Actions checks after handoff

First verify both agent source commits, manifests and integration adapters. In Actions, select the new isolated candidate workflow and feature branch only after all pinned inputs exist. Verify source SHA, bundle hashes, host test results, APK package/label/version, signing certificate fingerprint and artifact SHA-256. Preserve the run ID and artifact URL. If using GitHub CLI after that workflow exists: gh workflow run <candidate-workflow.yml> --ref ncrox-git-python-ci-20261128; gh run list --workflow <candidate-workflow.yml> --branch ncrox-git-python-ci-20261128; gh run view <run-id> --log-failed; gh run download <run-id> -n <artifact-name>.

No APK is complete until Clone and Store/pkg are incorporated, audited, and device-tested.