#!/usr/bin/env python3
"""Host-only regression tests for the current permission-gated helper."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "satan_st_safe.c"
TARGET = "/storage/emulated/0"


class CurrentHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory(prefix="satan-st-current-build-")
        cls.binary = Path(cls.build.name) / "satan-st-safe-helper"
        cc = shutil.which("clang") or shutil.which("cc")
        if not cc:
            raise RuntimeError("host C compiler unavailable")
        subprocess.run(
            [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
             "-DSATAN_ST_TESTING", str(SOURCE), "-o", str(cls.binary)],
            check=True, capture_output=True, text=True,
        )

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="satan-st-current-")
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.state_dir = self.home / ".satan-st-bridge"
        self.state_dir.mkdir()
        self.state_file = self.state_dir / "permission.state"
        self.state_file.write_bytes(b"GRANTED\n")

    def tearDown(self):
        self.tmp.cleanup()

    def env(self, **extra):
        return {
            **os.environ,
            "HOME": str(self.home),
            "SATAN_ST_PERMISSION_FILE": str(self.state_file),
            **extra,
        }

    def run_helper(self, **extra):
        return subprocess.run(
            [str(self.binary)], env=self.env(**extra), text=True,
            capture_output=True, check=False,
        )

    def test_creates_and_idempotently_keeps_expected_link(self):
        first = self.run_helper()
        self.assertEqual(first.returncode, 0, first.stderr)
        link = self.home / "storage" / "shared"
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), TARGET)
        second = self.run_helper()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("já existe", second.stdout)
        self.assertEqual(sorted(p.name for p in link.parent.iterdir()), ["shared"])

    def test_missing_or_denied_permission_receipt_fails_closed(self):
        self.state_file.write_bytes(b"DENIED\n")
        denied = self.run_helper()
        self.assertEqual(denied.returncode, 9)
        self.assertFalse((self.home / "storage").exists())
        missing = subprocess.run(
            [str(self.binary)], env={**os.environ, "HOME": str(self.home)},
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(missing.returncode, 9)
        self.assertFalse((self.home / "storage").exists())

    def test_symlink_storage_and_malicious_destination_are_not_followed(self):
        outside = self.root / "outside"
        outside.mkdir()
        sentinel = outside / "preserve"
        sentinel.write_text("unchanged")
        (self.home / "storage").symlink_to(outside, target_is_directory=True)
        result = self.run_helper()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(sentinel.read_text(), "unchanged")
        self.assertEqual(sorted(p.name for p in outside.iterdir()), ["preserve"])

        (self.home / "storage").unlink()
        storage = self.home / "storage"
        storage.mkdir()
        link = storage / "shared"
        link.symlink_to(outside, target_is_directory=True)
        result = self.run_helper()
        self.assertEqual(result.returncode, 8, result.stderr)
        self.assertEqual(os.readlink(link), str(outside))
        self.assertEqual(sentinel.read_text(), "unchanged")

    def test_home_symlink_component_is_rejected(self):
        real = self.root / "real-home"
        real.mkdir()
        alias = self.root / "home-alias"
        alias.symlink_to(real, target_is_directory=True)
        result = subprocess.run(
            [str(self.binary)], env=self.env(HOME=str(alias)),
            text=True, capture_output=True, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((real / "storage").exists())

    def test_pinned_storage_fd_survives_name_swap(self):
        storage = self.home / "storage"
        storage.mkdir()
        outside = self.root / "outside-race"
        outside.mkdir()
        sentinel = outside / "preserve"
        sentinel.write_text("unchanged")
        marker = self.root / "opened-storage-fd"
        child = subprocess.Popen(
            [str(self.binary)],
            env=self.env(SATAN_ST_TEST_MARKER=str(marker)),
            text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        deadline = time.monotonic() + 5
        while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(0.005)
        self.assertTrue(marker.exists(), "helper did not reach pinned-fd test point")
        held = self.home / "storage-held"
        storage.rename(held)
        storage.symlink_to(outside, target_is_directory=True)
        stdout, stderr = child.communicate(timeout=5)
        self.assertEqual(child.returncode, 0, stderr)
        self.assertIn("criado", stdout)
        self.assertTrue((held / "shared").is_symlink())
        self.assertEqual(os.readlink(held / "shared"), TARGET)
        self.assertTrue(storage.is_symlink())
        self.assertEqual(os.readlink(storage), str(outside))
        self.assertEqual(sentinel.read_text(), "unchanged")


if __name__ == "__main__":
    unittest.main(verbosity=2)
