import hashlib
import os
import pathlib
import struct
import subprocess
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
SOURCE = HERE / "pkg_core.c"


def elf(machine, phdrs, entry=0x10000, phentsize=56):
    data = bytearray(0x1001)
    ident = bytes((0x7f,)) + b"ELF" + bytes((2, 1, 1)) + bytes(9)
    struct.pack_into("<16sHHIQQQIHHHHHH", data, 0, ident, 3, machine, 1,
                     entry, 64, 0, 0, 64, phentsize, len(phdrs), 0, 0, 0)
    for i, ph in enumerate(phdrs):
        struct.pack_into("<IIQQQQQQ", data, 64 + i * 56, *ph)
    data[0x1000] = 0xC3
    return bytes(data)


def load_elf(machine, entry=0x10000):
    return elf(machine, [(1, 5, 0x1000, 0x10000, 0, 1, 1, 0x1000)], entry)


class ElfValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="ncrox-elf-regressions-")
        cls.work = pathlib.Path(cls.tmp.name)
        cls.source = cls.work / "machine-probe"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        str(SOURCE), "-o", str(cls.source)], check=True)
        cls.abi = subprocess.run([str(cls.source), "abi"], check=True, text=True,
                                 capture_output=True).stdout.strip()
        if cls.abi.startswith("aarch64-"):
            cls.machine = 183
        elif cls.abi.startswith("x86_64-"):
            cls.machine = 62
        elif cls.abi.startswith("armv7-"):
            cls.machine = 40
        else:
            cls.machine = 0
        if not cls.machine:
            raise unittest.SkipTest(f"unsupported host ABI fixture: {cls.abi}")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def install(self, label, payload):
        path = self.work / f"{label}.elf"
        path.write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        catalog = ("SATANACHIA-PKG-CATALOG-V1\n"
                   f"demo.tool\t1.0.0\t{self.abi}\t{len(payload)}\t{digest}\n").encode()
        pin = hashlib.sha256(catalog).hexdigest()
        binary = self.work / f"{label}-pkg"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        f'-DPKG_CATALOG_SHA256="{pin}"', str(SOURCE), "-o", str(binary)], check=True)
        prefix = self.work / f"{label}-prefix"
        prefix.mkdir()
        catalog_path = prefix / "etc/satanachia/packages.catalog"
        catalog_path.parent.mkdir(parents=True)
        catalog_path.write_bytes(catalog)
        env = os.environ.copy()
        env["PREFIX"] = str(prefix)
        result = subprocess.run([str(binary), "install", "demo.tool", "1.0.0", str(path)],
                                env=env, text=True, capture_output=True)
        return result, prefix

    def test_valid_et_dyn_with_executable_load_and_entry_is_accepted(self):
        payload = load_elf(self.machine)
        result, prefix = self.install("valid", payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        installed = prefix / "libexec/satanachia/packages/demo.tool/1.0.0/demo.tool"
        self.assertEqual(installed.read_bytes(), payload)

    def test_missing_load_or_entry_in_load_is_rejected(self):
        note_only = elf(self.machine, [(4, 0, 120, 0, 0, 4, 4, 4)])
        outside_entry = load_elf(self.machine, entry=0x20000)
        for name, payload in (("no-load", note_only), ("entry-outside", outside_entry)):
            with self.subTest(name=name):
                result, _ = self.install(name, payload)
                self.assertNotEqual(result.returncode, 0)

    def test_malformed_program_header_tables_and_load_ranges_are_rejected(self):
        cases = []
        bad_entry_size = bytearray(load_elf(self.machine))
        struct.pack_into("<H", bad_entry_size, 54, 55)
        cases.append(bytes(bad_entry_size))
        bad_table_offset = bytearray(load_elf(self.machine))
        struct.pack_into("<Q", bad_table_offset, 32, 0xFFFFFFFFFFFFFFFF)
        cases.append(bytes(bad_table_offset))
        bad_segment_offset = bytearray(load_elf(self.machine))
        struct.pack_into("<Q", bad_segment_offset, 72, 0xFFFFFFFFFFFFFFFF)
        cases.append(bytes(bad_segment_offset))
        bad_segment_size = bytearray(load_elf(self.machine))
        struct.pack_into("<Q", bad_segment_size, 96, 2)
        cases.append(bytes(bad_segment_size))
        for i, payload in enumerate(cases):
            with self.subTest(case=i):
                result, _ = self.install(f"bad-phdr-{i}", payload)
                self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
