import hashlib
import os
import pathlib
import shutil
import struct
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SOURCE = HERE / "pkg_core.c"


def run(binary, *args, prefix=None):
    env = os.environ.copy()
    if prefix is None:
        env.pop("PREFIX", None)
    else:
        env["PREFIX"] = str(prefix)
    return subprocess.run([str(binary), *args], env=env, text=True, capture_output=True)


def catalog_bytes(abi, payload):
    size = payload.stat().st_size
    digest = hashlib.sha256(payload.read_bytes()).hexdigest()
    rows = [
        f"demo.tool\t1.0.0\t{abi}\t{size}\t{digest}\n",
        f"demo.tool\t1.1.0\t{abi}\t{size}\t{digest}\n",
    ]
    return ("SATANACHIA-PKG-CATALOG-V1\n" + "".join(rows)).encode()


def synthetic_elf(machine, program_headers, entry=0x10000, phoff=64, phentsize=56):
    data = bytearray(0x1001)
    ident = bytearray(16)
    ident[:4] = bytes((0x7f,)) + b"ELF"
    ident[4:7] = bytes((2, 1, 1))
    struct.pack_into("<16sHHIQQQIHHHHHH", data, 0, bytes(ident), 3, machine, 1,
                     entry, phoff, 0, 0, 64, phentsize, len(program_headers), 0, 0, 0)
    for index, ph in enumerate(program_headers):
        struct.pack_into("<IIQQQQQQ", data, phoff + index * 56, *ph)
    data[0x1000] = 0xC3
    return bytes(data)


def valid_load(machine):
    return synthetic_elf(machine, [(1, 5, 0x1000, 0x10000, 0, 1, 1, 0x1000)])


class PkgCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="ncrox-pkg-core-")
        cls.work = pathlib.Path(cls.tmp.name)
        # Build a PIE fixture: runner Python can be ET_EXEC, not ET_DYN.
        fixture_source = cls.work / "fixture.c"
        fixture_source.write_text("int main(void){return 0;}\n")
        cls.payload = cls.work / "fixture"
        subprocess.run(["cc", "-fPIE", "-pie", str(fixture_source), "-o", str(cls.payload)], check=True)
        cls.probe = cls.work / "probe"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        str(SOURCE), "-o", str(cls.probe)], check=True)
        abi = run(cls.probe, "abi").stdout.strip()
        cls.catalog = catalog_bytes(abi, cls.payload)
        cls.pin = hashlib.sha256(cls.catalog).hexdigest()
        cls.binary = cls.work / "pkg-core"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        f'-DPKG_CATALOG_SHA256="{cls.pin}"', str(SOURCE), "-o", str(cls.binary)], check=True)
        cls.prefix = cls.work / "prefix"
        cls.prefix.mkdir()
        cls.catalog_path = cls.prefix / "etc/satanachia/packages.catalog"
        cls.catalog_path.parent.mkdir(parents=True)
        cls.catalog_path.write_bytes(cls.catalog)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def install_custom_payload(self, label, data):
        payload = self.work / f"{label}.elf"
        payload.write_bytes(data)
        abi = run(self.probe, "abi").stdout.strip()
        catalog = catalog_bytes(abi, payload)
        pin = hashlib.sha256(catalog).hexdigest()
        binary = self.work / f"{label}-pkg-core"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        f'-DPKG_CATALOG_SHA256="{pin}"', str(SOURCE), "-o", str(binary)], check=True)
        prefix = self.work / f"{label}-prefix"
        prefix.mkdir()
        catalog_path = prefix / "etc/satanachia/packages.catalog"
        catalog_path.parent.mkdir(parents=True)
        catalog_path.write_bytes(catalog)
        result = run(binary, "install", "demo.tool", "1.0.0", str(payload), prefix=prefix)
        return result, prefix

    def test_elf_with_valid_executable_load_and_entry_is_accepted(self):
        machine = struct.unpack_from("<H", self.payload.read_bytes(), 18)[0]
        data = valid_load(machine)
        result, prefix = self.install_custom_payload("valid-elf", data)
        self.assertEqual(result.returncode, 0, result.stderr)
        installed = prefix / "libexec/satanachia/packages/demo.tool/1.0.0/demo.tool"
        self.assertEqual(installed.read_bytes(), data)

    def test_elf_without_pt_load_is_rejected(self):
        machine = struct.unpack_from("<H", self.payload.read_bytes(), 18)[0]
        data = synthetic_elf(machine, [(4, 0, 120, 0, 0, 4, 4, 4)])
        result, _ = self.install_custom_payload("no-load-elf", data)
        self.assertNotEqual(result.returncode, 0)

    def test_elf_entry_must_be_inside_executable_load_file_bytes(self):
        machine = struct.unpack_from("<H", self.payload.read_bytes(), 18)[0]
        data = synthetic_elf(machine, [(1, 5, 0x1000, 0x10000, 0, 1, 1, 0x1000)], entry=0x20000)
        result, _ = self.install_custom_payload("entry-outside-elf", data)
        self.assertNotEqual(result.returncode, 0)

    def test_malformed_elf_program_headers_are_rejected(self):
        machine = struct.unpack_from("<H", self.payload.read_bytes(), 18)[0]
        malformed = []
        bad_size = bytearray(valid_load(machine))
        struct.pack_into("<H", bad_size, 54, 55)
        malformed.append(bytes(bad_size))
        bad_offset = bytearray(valid_load(machine))
        struct.pack_into("<Q", bad_offset, 32, 0xFFFFFFFFFFFFFFFF)
        malformed.append(bytes(bad_offset))
        bad_segment_range = bytearray(valid_load(machine))
        struct.pack_into("<Q", bad_segment_range, 72, 0xFFFFFFFFFFFFFFFF)
        malformed.append(bytes(bad_segment_range))
        bad_segment_sizes = bytearray(valid_load(machine))
        struct.pack_into("<Q", bad_segment_sizes, 96, 2)
        malformed.append(bytes(bad_segment_sizes))
        for index, data in enumerate(malformed):
            with self.subTest(case=index):
                result, _ = self.install_custom_payload(f"bad-phdr-{index}", data)
                self.assertNotEqual(result.returncode, 0)

    def test_hash_pinned_catalog_install_list_immutable_update_and_remove(self):
        status = run(self.binary, "status", prefix=self.prefix)
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("authenticated=yes", status.stdout)
        self.assertIn("repositories=none", status.stdout)
        install = run(self.binary, "install", "demo.tool", "1.0.0", str(self.payload), prefix=self.prefix)
        self.assertEqual(install.returncode, 0, install.stderr)
        installed = self.prefix / "libexec/satanachia/packages/demo.tool/1.0.0/demo.tool"
        receipt = installed.parent / "receipt.v1"
        self.assertEqual(installed.read_bytes(), self.payload.read_bytes())
        self.assertEqual(installed.stat().st_mode & 0o777, 0o700)
        self.assertTrue(receipt.is_file())
        second = run(self.binary, "install", "demo.tool", "1.0.0", str(self.payload), prefix=self.prefix)
        self.assertNotEqual(second.returncode, 0)
        self.assertEqual(installed.read_bytes(), self.payload.read_bytes())
        version_root = installed.parent.parent
        self.assertFalse(any(p.name.startswith(".stage.") for p in version_root.iterdir()))
        upgrade = run(self.binary, "install", "demo.tool", "1.1.0", str(self.payload), prefix=self.prefix)
        self.assertEqual(upgrade.returncode, 0, upgrade.stderr)
        listing = run(self.binary, "list", prefix=self.prefix)
        self.assertIn("demo.tool 1.0.0 verified-native", listing.stdout)
        self.assertIn("demo.tool 1.1.0 verified-native", listing.stdout)
        removed = run(self.binary, "remove", "demo.tool", "1.0.0", prefix=self.prefix)
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse(installed.parent.exists())
        self.assertTrue((self.prefix / "libexec/satanachia/packages/demo.tool/1.1.0/demo.tool").is_file())

    def test_missing_pin_and_tampered_catalog_fail_closed(self):
        disabled = self.prefix / "disabled"
        disabled.mkdir()
        shutil.copytree(self.catalog_path.parent, disabled / "etc", dirs_exist_ok=True)
        result = run(self.probe, "status", prefix=disabled)
        self.assertIn("authenticated=no", result.stdout)
        self.assertIn("executable_install=disabled", result.stdout)
        blocked = run(self.probe, "install", "demo.tool", "1.0.0", str(self.payload), prefix=disabled)
        self.assertEqual(blocked.returncode, 3)
        original = self.catalog_path.read_bytes()
        self.catalog_path.write_bytes(original + b"\n")
        result = run(self.binary, "status", prefix=self.prefix)
        self.assertIn("authenticated=no", result.stdout)
        blocked = run(self.binary, "install", "demo.tool", "1.0.0", str(self.payload), prefix=self.prefix)
        self.assertEqual(blocked.returncode, 3)
        self.catalog_path.write_bytes(original)

    def test_wrong_file_symlink_and_symlinked_install_parent_rejected(self):
        wrong = self.work / "wrong.elf"
        wrong.write_bytes(b"not an ELF executable")
        result = run(self.binary, "install", "demo.tool", "1.0.0", str(wrong), prefix=self.prefix)
        self.assertNotEqual(result.returncode, 0)
        link = self.work / "payload-link"
        if link.exists() or link.is_symlink():
            link.unlink()
        link.symlink_to(self.payload)
        result = run(self.binary, "install", "demo.tool", "1.0.0", str(link), prefix=self.prefix)
        self.assertNotEqual(result.returncode, 0)
        hostile = self.work / "hostile-prefix"
        hostile.mkdir()
        outside = self.work / "outside"
        outside.mkdir()
        (hostile / "libexec").symlink_to(outside, target_is_directory=True)
        result = run(self.binary, "install", "demo.tool", "1.0.0", str(self.payload), prefix=hostile)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(outside.iterdir()), [])

    def test_tampered_installed_file_is_not_removed(self):
        prefix = self.work / "tamper-prefix"
        prefix.mkdir()
        cpath = prefix / "etc/satanachia/packages.catalog"
        cpath.parent.mkdir(parents=True)
        cpath.write_bytes(self.catalog)
        result = run(self.binary, "install", "demo.tool", "1.0.0", str(self.payload), prefix=prefix)
        self.assertEqual(result.returncode, 0, result.stderr)
        installed = prefix / "libexec/satanachia/packages/demo.tool/1.0.0/demo.tool"
        installed.write_bytes(b"modified")
        result = run(self.binary, "remove", "demo.tool", "1.0.0", prefix=prefix)
        self.assertEqual(result.returncode, 3)
        self.assertTrue(installed.exists())

    def test_malformed_but_correctly_pinned_catalog_is_rejected(self):
        abi = run(self.probe, "abi").stdout.strip()
        size = self.payload.stat().st_size
        digest = hashlib.sha256(self.payload.read_bytes()).hexdigest()
        malformed = (f"SATANACHIA-PKG-CATALOG-V1\n"
                     f"demo.tool\t1.0.0\t{abi}\t+{size}\t{digest}\n").encode()
        pin = hashlib.sha256(malformed).hexdigest()
        binary = self.work / "malformed-pkg-core"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        f'-DPKG_CATALOG_SHA256="{pin}"', str(SOURCE), "-o", str(binary)], check=True)
        prefix = self.work / "malformed-prefix"
        prefix.mkdir()
        path = prefix / "etc/satanachia/packages.catalog"
        path.parent.mkdir(parents=True)
        path.write_bytes(malformed)
        result = run(binary, "status", prefix=prefix)
        self.assertIn("authenticated=no", result.stdout)
        install = run(binary, "install", "demo.tool", "1.0.0", str(self.payload), prefix=prefix)
        self.assertEqual(install.returncode, 3)

    def test_world_writable_install_parent_is_rejected(self):
        prefix = self.work / "writable-prefix"
        prefix.mkdir()
        path = prefix / "etc/satanachia/packages.catalog"
        path.parent.mkdir(parents=True)
        path.write_bytes(self.catalog)
        libexec = prefix / "libexec"
        libexec.mkdir(mode=0o777)
        libexec.chmod(0o777)
        result = run(self.binary, "install", "demo.tool", "1.0.0", str(self.payload), prefix=prefix)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((libexec / "satanachia").exists())

    def test_bad_catalog_symlink_is_not_followed(self):
        prefix = self.work / "symlink-catalog-prefix"
        prefix.mkdir()
        d = prefix / "etc/satanachia"
        d.mkdir(parents=True)
        (d / "packages.catalog").symlink_to(self.catalog_path)
        result = run(self.binary, "status", prefix=prefix)
        self.assertIn("authenticated=no", result.stdout)

    def test_concurrent_install_has_single_winner(self):
        prefix = self.work / "race-prefix"
        prefix.mkdir()
        d = prefix / "etc/satanachia"
        d.mkdir(parents=True)
        (d / "packages.catalog").write_bytes(self.catalog)
        env = os.environ.copy()
        env["PREFIX"] = str(prefix)
        args = [str(self.binary), "install", "demo.tool", "1.0.0", str(self.payload)]
        a = subprocess.Popen(args, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        b = subprocess.Popen(args, env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        ra, rb = a.communicate(), b.communicate()
        codes = [a.returncode, b.returncode]
        self.assertEqual(codes.count(0), 1, (codes, ra, rb))
        self.assertEqual(codes.count(1), 1, (codes, ra, rb))
        installed = prefix / "libexec/satanachia/packages/demo.tool/1.0.0/demo.tool"
        self.assertEqual(hashlib.sha256(installed.read_bytes()).hexdigest(), hashlib.sha256(self.payload.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main(verbosity=2)
