#!/usr/bin/env python3
"""Apply the independent, fail-closed Store UI overlay to a reconstructed build tree."""
from __future__ import annotations
import argparse
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

MARKER = 'NCROX_STORE_LIVE_V1'
ANDROID = '{http://schemas.android.com/apk/res/android}'


def apply(root: Path) -> None:
    root = root.resolve()
    overlay = root / 'ncrox-store-live'
    base = root / 'output/ncrox-original-analysis/apk-patch'
    builder = root / 'output/ncrox-ci-work/build_combined.py'
    activity = base / 'smali/com/ncrox/satanachia/PtyActivity.smali'
    manifest = base / 'AndroidManifest.xml'
    src = overlay / 'StoreActivity.java'
    listener = overlay / 'StoreLaunchClick.smali'
    for p in (src, listener, builder, activity, manifest):
        if not p.is_file() or p.is_symlink():
            raise SystemExit(f'missing or unsafe input: {p.relative_to(root)}')

    btext = builder.read_text(encoding='utf-8')
    atext = activity.read_text(encoding='utf-8')
    mtext = manifest.read_text(encoding='utf-8')
    if MARKER in btext or MARKER in atext or MARKER in mtext:
        raise SystemExit('Store overlay already applied; refusing duplicate patch')
    if 'package="org.ncrox.parallel124"' not in mtext and 'package="org.ncrox.parallel121"' not in mtext:
        raise SystemExit('unexpected app id; refusing to touch the original or an unknown package')

    # Add the Store Java screen to the existing Java->D8 compilation set.
    pin = 'PYJAVA=[PY/\'PythonBashBootstrap.java\',PY/\'overlay/PythonRuntimeAssets.java\',PY/\'overlay/PythonCliNativePlan.java\']'
    if btext.count(pin) != 1:
        raise SystemExit('builder Java source anchor changed; no files modified')
    btext = btext.replace(pin, pin + "\nSTOREJAVA=ROOT/'ncrox-store-live/StoreActivity.java'  # " + MARKER)
    preflight = "*PYJAVA]"
    # Restrict replacement to the preflight's one source inventory.
    if btext.count(preflight) != 1:
        raise SystemExit('builder preflight anchor changed; no files modified')
    btext = btext.replace(preflight, '*PYJAVA,STOREJAVA]', 1)
    prod = 'prod=[GITJAVA,bootstrap,*PYJAVA[1:]]'
    if btext.count(prod) != 1:
        raise SystemExit('builder DEX source anchor changed; no files modified')
    btext = btext.replace(prod, 'prod=[GITJAVA,bootstrap,*PYJAVA[1:],STOREJAVA]  # ' + MARKER)

    # Add a button to the existing terminal header, keeping the app's black/green style.
    anchor = '''    invoke-virtual {p1, v1}, Landroid/widget/LinearLayout;->addView(Landroid/view/View;)V

    .line 112
    new-instance v1, Lcom/termux/view/TerminalView;'''
    button = '''    invoke-virtual {p1, v1}, Landroid/widget/LinearLayout;->addView(Landroid/view/View;)V

    # ''' + MARKER + '''
    new-instance v1, Landroid/widget/Button;
    invoke-direct {v1, p0}, Landroid/widget/Button;-><init>(Landroid/content/Context;)V
    const-string v2, "Satanachia Store"
    invoke-virtual {v1, v2}, Landroid/widget/Button;->setText(Ljava/lang/CharSequence;)V
    const/4 v2, 0x0
    invoke-virtual {v1, v2}, Landroid/widget/Button;->setAllCaps(Z)V
    new-instance v2, Lcom/ncrox/satanachia/StoreLaunchClick;
    invoke-direct {v2}, Lcom/ncrox/satanachia/StoreLaunchClick;-><init>()V
    invoke-virtual {v1, v2}, Landroid/widget/Button;->setOnClickListener(Landroid/view/View$OnClickListener;)V
    invoke-virtual {p1, v1}, Landroid/widget/LinearLayout;->addView(Landroid/view/View;)V

    .line 112
    new-instance v1, Lcom/termux/view/TerminalView;'''
    if atext.count(anchor) != 1:
        raise SystemExit('PtyActivity header anchor changed; no files modified')
    atext = atext.replace(anchor, button)

    # Register the screen as an internal-only Activity, preserving app identity and permissions.
    try:
        tree = ET.fromstring(mtext)
    except ET.ParseError as exc:
        raise SystemExit(f'invalid Android manifest: {exc}')
    app = tree.find('application')
    if app is None:
        raise SystemExit('manifest application element missing')
    if any(x.get(ANDROID+'name') == 'com.ncrox.satanachia.StoreActivity' for x in app.findall('activity')):
        raise SystemExit('StoreActivity already registered')
    node = ET.SubElement(app, 'activity')
    node.set(ANDROID+'name', 'com.ncrox.satanachia.StoreActivity')
    node.set(ANDROID+'exported', 'false')
    # ElementTree changes formatting; update only after all structural checks above.
    ET.register_namespace('android', 'http://schemas.android.com/apk/res/android')
    new_manifest = ET.tostring(tree, encoding='unicode', xml_declaration=True)
    if 'android:exported="false"' not in new_manifest:
        raise SystemExit('manifest serialization failed')

    # Copy the new click listener into the app's existing smali source set.
    dest_listener = base / 'smali/com/ncrox/satanachia/StoreLaunchClick.smali'
    if dest_listener.exists():
        raise SystemExit('Store listener destination already exists')
    # Commit the three builder inputs atomically enough for this clean ephemeral tree.
    activity.write_text(atext, encoding='utf-8')
    manifest.write_text(new_manifest, encoding='utf-8')
    dest_listener.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(listener, dest_listener)
    builder.write_text(btext, encoding='utf-8')
    print('Applied Store UI: terminal button -> internal StoreActivity; Android DEX source included.')
    print('The Store screen explicitly reports no trusted catalog and offers no download/install action.')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', type=Path, default=Path('.'))
    apply(ap.parse_args().root)
