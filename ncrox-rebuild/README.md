# Ncrox Android — rebuild base (experimental)

Minimal isolated Android/Java Gradle project for Android 11+ (minSdk 30), ARM64 only. It embeds the Apache-2.0 Termux `terminal-view` and `terminal-emulator` modules, including their native PTY JNI implementation. The app starts only GNU Bash for Android/Bionic from its app-private integration path; without that binary it fails closed and shows an explanation. No Termux installation is required.

This is a source-level rebuild base, **not a ready or tested Android app**. It does not include Bash/Git/Python/pip, backups, cloning, remote-code execution or N3CR0-X source. It requests no network or storage permissions. See `LICENSES.md` and `BASH-INTEGRATION.md`.

Build requirements: JDK 17, Gradle 8.9+, Android SDK platform 35, Android NDK 27.2.12479018; run `gradle :app:assembleDebug` from this directory. Dependencies/plugins resolve from Google Maven/Maven Central. The project has not been built in this environment because Java/Gradle/Android SDK/NDK are absent.
