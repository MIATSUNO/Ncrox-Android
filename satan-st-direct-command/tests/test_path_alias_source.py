#!/usr/bin/env python3
"""Regression checks for the exact PythonBootstrap PATH alias and canonical-path policy."""
from pathlib import Path
import os
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
JAVA = (ROOT / "android" / "SatanStPermissionBridge.java").read_text(encoding="utf-8")
PACKAGE = "org.ncrox.parallel125"


def java_path_model(path_value, canonical_home, package, data_root):
    """Filesystem behavior model for Java File's canonical-vs-absolute equality."""
    if not path_value:
        return False

    def java_absolute(value):
        # Java File.getAbsolutePath preserves an already-absolute spelling, including dot segments.
        return value if os.path.isabs(value) else os.path.abspath(value)

    root = Path(data_root)
    home = java_absolute(str(canonical_home))
    local_bin = java_absolute(os.path.join(home, ".local/bin"))
    expected_user_zero = java_absolute(str(root / "data/user/0" / package / "files/home"))
    home_is_user_zero = home == expected_user_zero
    legacy_local_bin = java_absolute(str(root / "data/data" / package / "files/home/.local/bin"))
    canonical_local_bin = os.path.realpath(local_bin)
    exact_legacy = (home_is_user_zero and canonical_local_bin == local_bin
                    and os.path.realpath(legacy_local_bin) == local_bin)
    try:
        for part in path_value.split(":"):
            if not part or "\0" in part or not os.path.isabs(part):
                return False
            if part == legacy_local_bin:
                if not exact_legacy:
                    return False
            elif os.path.realpath(part) != java_absolute(part):
                return False
    except (OSError, ValueError):
        return False
    return True


def append_runtime_bin(path_value, canonical_home, data_root):
    if not java_path_model(path_value, canonical_home, PACKAGE, data_root):
        return None
    files_dir = Path(canonical_home).parent
    runtime_bin = str(files_dir / "satan-st-runtime" / "bin")
    if runtime_bin in path_value.split(":"):
        return path_value
    return path_value + ":" + runtime_bin


class PathAliasRegression(unittest.TestCase):
    def test_java_source_keeps_canonical_rule_and_narrow_exception(self):
        start = JAVA.index("    private static boolean isSafePath")
        end = JAVA.index("    private static boolean isArm64Pie", start)
        helper = JAVA[start:end]
        self.assertIn("entry.getCanonicalFile().equals(entry.getAbsoluteFile())", helper)
        self.assertIn("part.equals(legacyLocalBinPath)", helper)
        self.assertIn("part.equals(userZeroLocalBinPath)", helper)
        self.assertIn("!canonicalLocalBin || !entry.getCanonicalFile().equals(localBin)", helper)
        self.assertIn("part.length() == 0 || part.indexOf('\\0') >= 0", helper)
        self.assertNotIn("Validate PATH syntax only", helper)

        start = JAVA.index("public static LinuxRuntime.Launch configureLaunch")
        end = JAVA.index("    private static boolean isSafeDirectory", start)
        configure = JAVA[start:end]
        self.assertIn("canonicalAppFilesDir(activity.getFilesDir(), packageName)", configure)
        self.assertIn("!knownHomeSpelling", configure)
        self.assertIn("!isSafePath(pathValue, home, packageName)", configure)
        self.assertLess(configure.index("suppliedHome.getCanonicalFile().equals(home)"),
                        configure.index("!isSafePath(pathValue, home, packageName)"))
        self.assertIn('new File(filesDir, "satan-st-runtime")', configure)
        self.assertNotIn('new File(home, "bin")', configure)
        self.assertIn('env.put("PATH", pathValue.length() == 0', configure)
        self.assertIn("installCommand(runtimeHome, nativeDir)", configure)
        self.assertIn("installShellCommands(runtimeHome, nativeDir)", configure)

    def test_exact_user_zero_pythonbootstrap_alias_is_accepted_in_place(self):
        with tempfile.TemporaryDirectory(prefix="satan-st-path-alias-") as td:
            root = Path(td)
            canonical = root / "data/user/0" / PACKAGE / "files/home"
            local_bin = canonical / ".local/bin"
            local_bin.mkdir(parents=True)
            home_bin = canonical / "bin"
            home_bin.mkdir()
            existing_dotfile = home_bin / "keep-me"
            existing_dotfile.write_text("user data")
            alias_root = root / "data/data"
            alias_root.parent.mkdir(parents=True, exist_ok=True)
            alias_root.symlink_to(root / "data/user/0", target_is_directory=True)
            alias = alias_root / PACKAGE / "files/home/.local/bin"
            original = ":".join([str(root / "system/bin"), str(alias), str(root / "system/xbin")])

            self.assertTrue(java_path_model(original, canonical, PACKAGE, root))
            result = append_runtime_bin(original, canonical, root)
            self.assertEqual(result.split(":" )[:3], original.split(":"))
            self.assertEqual(result.split(":" )[-1], str(canonical.parent / "satan-st-runtime" / "bin"))
            self.assertEqual(existing_dotfile.read_text(), "user data")
            self.assertEqual(list(home_bin.iterdir()), [existing_dotfile])

            # Only this exact alias spelling receives the exception.
            for altered in (str(alias) + "/", str(alias) + "/.",
                            str(alias.parent / "../.local/bin"),
                            str(alias_root / PACKAGE / "files/home/bin")):
                self.assertFalse(java_path_model(str(root / "system/bin") + ":" + altered,
                                                 canonical, PACKAGE, root), altered)

    def test_dotdot_symlink_and_arbitrary_alias_remain_rejected(self):
        with tempfile.TemporaryDirectory(prefix="satan-st-path-reject-") as td:
            root = Path(td)
            home = root / "data/user/0" / PACKAGE / "files/home"
            home.mkdir(parents=True)
            normal = root / "system/bin"
            normal.mkdir(parents=True)
            outside = root / "outside"
            outside.mkdir()
            alias_root = root / "data/data"
            alias_root.parent.mkdir(parents=True, exist_ok=True)
            alias_root.symlink_to(root / "data/user/0", target_is_directory=True)
            symlink = root / "attacker/bin"
            symlink.parent.mkdir()
            symlink.symlink_to(normal, target_is_directory=True)
            self.assertFalse(java_path_model(str(normal / ".." / "system/bin"), home, PACKAGE, root))
            self.assertFalse(java_path_model(str(symlink), home, PACKAGE, root))
            self.assertFalse(java_path_model(str(root / "data/data" / PACKAGE / "files/home/bin"),
                                             home, PACKAGE, root))

    def test_data_data_alias_is_not_accepted_for_secondary_android_user(self):
        with tempfile.TemporaryDirectory(prefix="satan-st-secondary-") as td:
            root = Path(td)
            secondary_home = root / "data/user/10" / PACKAGE / "files/home"
            (secondary_home / ".local/bin").mkdir(parents=True)
            (root / "data/user/0" / PACKAGE / "files/home/.local/bin").mkdir(parents=True)
            alias_root = root / "data/data"
            alias_root.parent.mkdir(parents=True, exist_ok=True)
            alias_root.symlink_to(root / "data/user/0", target_is_directory=True)
            alias = alias_root / PACKAGE / "files/home/.local/bin"
            self.assertFalse(java_path_model(str(alias), secondary_home, PACKAGE, root))

    def test_symlinked_local_bin_does_not_qualify_for_exception(self):
        with tempfile.TemporaryDirectory(prefix="satan-st-local-bin-link-") as td:
            root = Path(td)
            home = root / "data/user/0" / PACKAGE / "files/home"
            home.mkdir(parents=True)
            outside = root / "outside"
            outside.mkdir()
            (home / ".local").mkdir()
            (home / ".local/bin").symlink_to(outside, target_is_directory=True)
            alias_root = root / "data/data"
            alias_root.parent.mkdir(parents=True, exist_ok=True)
            alias_root.symlink_to(root / "data/user/0", target_is_directory=True)
            alias = alias_root / PACKAGE / "files/home/.local/bin"
            self.assertFalse(java_path_model(str(alias), home, PACKAGE, root))


if __name__ == "__main__":
    unittest.main(verbosity=2)
