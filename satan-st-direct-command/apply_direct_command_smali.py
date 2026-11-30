#!/usr/bin/env python3
"""Fail-closed direct-command lifecycle/launch patch; edits caller staging tree only."""
from __future__ import annotations
import argparse
import re
from pathlib import Path

ACTIVITY = Path('smali/com/ncrox/satanachia/PtyActivity.smali')
BRIDGE = 'Lcom/ncrox/satanachia/SatanStPermissionBridge;'
ON_RESUME_CALL = f'invoke-static {{p0}}, {BRIDGE}->onActivityResumed(Landroid/app/Activity;)V'
ON_PAUSE_CALL = f'invoke-static {{p0}}, {BRIDGE}->onActivityPaused(Landroid/app/Activity;)V'
CONFIGURE_CALL = f'invoke-static {{p0, p1}}, {BRIDGE}->configureLaunch(Landroid/app/Activity;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;'
SUPER_RESUME = 'invoke-super {p0}, Landroid/app/Activity;->onResume()V'
SUPER_PAUSE = 'invoke-super {p0}, Landroid/app/Activity;->onPause()V'
NATIVE_LAUNCHES = (
    'invoke-static {p0, p1}, Lcom/ncrox/satanachia/NativeBashRuntime;->launch(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;',
    'invoke-static {p0, p1}, Lorg/ncrox/python/PythonBashBootstrap;->launch(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;',
)

class PatchError(RuntimeError): pass

def require(condition: bool, message: str) -> None:
    if not condition: raise PatchError(message)

def patch_lifecycle(text: str, name: str, super_call: str, bridge_call: str) -> str:
    methods = list(re.finditer(r'(?m)^\.method\s+([^\n]*\b' + re.escape(name) + r'\(\)V)\s*$', text))
    require(len(methods) <= 1, f'duplicate PtyActivity.{name} methods')
    if methods:
        start = methods[0].start()
        end = text.find('\n.end method', methods[0].end())
        require(end >= 0, f'unterminated {name} method')
        body = text[start:end]
        if bridge_call not in body:
            require(body.count(super_call) == 1, f'{name} must call Activity superclass exactly once')
            body = body.replace(super_call, super_call + '\n    ' + bridge_call, 1)
            text = text[:start] + body + text[end:]
    else:
        method = (f'\n.method protected {name}()V\n    .locals 0\n\n'
                  f'    {super_call}\n    {bridge_call}\n    return-void\n.end method\n')
        insert = text.find('\n.method ')
        require(insert >= 0, 'PtyActivity has no methods')
        text = text[:insert] + method + text[insert:]
    return text

def patch_activity(text: str) -> str:
    text = patch_lifecycle(text, 'onResume', SUPER_RESUME, ON_RESUME_CALL)
    text = patch_lifecycle(text, 'onPause', SUPER_PAUSE, ON_PAUSE_CALL)
    launches = [(text.find(call), call) for call in NATIVE_LAUNCHES if text.count(call) == 1]
    launches = [(at, call) for at, call in launches if at >= 0]
    require(len(launches) == 1, 'expected one unique native/Python Bash launch hook')
    launch_at, launch_call = launches[0]
    marker = 'move-result-object p1'
    result_at = text.find(marker, launch_at + len(launch_call))
    require(result_at >= 0, 'Bash launch result missing')
    after_result = result_at + len(marker)
    if CONFIGURE_CALL not in text:
        text = text[:after_result] + '\n\n    ' + CONFIGURE_CALL + '\n\n    move-result-object p1' + text[after_result:]
    require(text.count(ON_RESUME_CALL) == 1 and text.count(ON_PAUSE_CALL) == 1
            and text.count(CONFIGURE_CALL) == 1, 'direct-command integration calls are not unique')
    require('addPermissionButton' not in text,
            'direct-command patch must not add a permission UI control')
    return text

def patch_project(project: Path) -> None:
    path = project / ACTIVITY
    require(path.is_file(), f'missing Activity smali: {path}')
    before = path.read_text(encoding='utf-8')
    after = patch_activity(before)
    if after != before: path.write_text(after, encoding='utf-8')

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--project', required=True, type=Path)
    args = parser.parse_args()
    patch_project(args.project)

if __name__ == '__main__': main()
