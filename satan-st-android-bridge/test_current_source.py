#!/usr/bin/env python3
"""Source-level contract checks for the current bridge (no Android runtime claim)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent


class CurrentBridgeSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "SatanStPermissionBridge.java").read_text(encoding="utf-8")

    def test_permission_is_queried_from_android_api_on_resume(self):
        self.assertIn("public static void onActivityResumed(Activity activity)", self.source)
        self.assertIn("Environment.isExternalStorageManager()", self.source)
        self.assertIn("writeState(activity, granted)", self.source)
        self.assertIn('Build.VERSION_CODES.R', self.source)

    def test_receipt_is_app_private_and_fail_closed(self):
        self.assertIn('STATE = "permission.state"', self.source)
        self.assertIn('"GRANTED\\n"', self.source)
        self.assertIn('"DENIED\\n"', self.source)
        self.assertIn('File.createTempFile("permission-state-", ".tmp", dir)', self.source)
        self.assertIn('temp.renameTo(destination)', self.source)

    def test_command_alias_does_not_replace_existing_entries(self):
        self.assertIn('new File(bin, "satan-st")', self.source)
        self.assertIn('Files.isSymbolicLink(command.toPath())', self.source)
        self.assertIn('Os.symlink(nativeCommand.getAbsolutePath(), command.getAbsolutePath())', self.source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
