import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
SCRIPT = HERE / 'apply_store.py'

ACTIVITY = '''.method private startTerminal(Lcom/ncrox/satanachia/LinuxRuntime$Launch;)V
    invoke-virtual {p1, v1}, Landroid/widget/LinearLayout;->addView(Landroid/view/View;)V

    .line 112
    new-instance v1, Lcom/termux/view/TerminalView;
.end method
'''
MANIFEST = '''<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="org.ncrox.parallel124"><application><activity android:name="com.ncrox.satanachia.PtyActivity" android:exported="true"/></application></manifest>'''
BUILDER = '''PYJAVA=[PY/'PythonBashBootstrap.java',PY/'overlay/PythonRuntimeAssets.java',PY/'overlay/PythonCliNativePlan.java']
files=[BASE/'AndroidManifest.xml',*PYJAVA]
prod=[GITJAVA,bootstrap,*PYJAVA[1:]]
'''


class StoreApplyTests(unittest.TestCase):
    def make_tree(self, root):
        (root / 'ncrox-store-live').mkdir(parents=True)
        shutil.copy2(SCRIPT, root / 'ncrox-store-live/apply_store.py')
        shutil.copy2(HERE / 'StoreActivity.java', root / 'ncrox-store-live/StoreActivity.java')
        shutil.copy2(HERE / 'StoreLaunchClick.smali', root / 'ncrox-store-live/StoreLaunchClick.smali')
        base = root / 'output/ncrox-original-analysis/apk-patch'
        (base / 'smali/com/ncrox/satanachia').mkdir(parents=True)
        (base / 'smali/com/ncrox/satanachia/PtyActivity.smali').write_text(ACTIVITY)
        (base / 'AndroidManifest.xml').write_text(MANIFEST)
        builder = root / 'output/ncrox-ci-work/build_combined.py'
        builder.parent.mkdir(parents=True)
        builder.write_text(BUILDER)
        return root, base, builder

    def test_routes_store_and_adds_compile_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, base, builder = self.make_tree(Path(tmp))
            r = subprocess.run(['python3', str(SCRIPT), '--root', str(root)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('StoreLaunchClick', (base / 'smali/com/ncrox/satanachia/PtyActivity.smali').read_text())
            self.assertIn('StoreActivity', (base / 'AndroidManifest.xml').read_text())
            self.assertIn('STOREJAVA', builder.read_text())
            self.assertTrue((base / 'smali/com/ncrox/satanachia/StoreLaunchClick.smali').is_file())

    def test_duplicate_apply_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, _, _ = self.make_tree(Path(tmp))
            self.assertEqual(subprocess.run(['python3', str(SCRIPT), '--root', str(root)], capture_output=True).returncode, 0)
            r = subprocess.run(['python3', str(SCRIPT), '--root', str(root)], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('already applied', r.stderr)

    def test_unexpected_builder_anchor_refused_without_activity_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, base, builder = self.make_tree(Path(tmp))
            builder.write_text('wrong source list')
            original = (base / 'smali/com/ncrox/satanachia/PtyActivity.smali').read_text()
            r = subprocess.run(['python3', str(SCRIPT), '--root', str(root)], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual((base / 'smali/com/ncrox/satanachia/PtyActivity.smali').read_text(), original)

    def test_unknown_package_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, base, _ = self.make_tree(Path(tmp))
            (base / 'AndroidManifest.xml').write_text(MANIFEST.replace('org.ncrox.parallel124', 'com.ncrox.satanachia'))
            r = subprocess.run(['python3', str(SCRIPT), '--root', str(root)], capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('unexpected app id', r.stderr)


if __name__ == '__main__':
    unittest.main()
