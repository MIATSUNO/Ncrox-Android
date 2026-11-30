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
# Setup produces the final Bash -> Python -> Git -> pkg Launch. The Activity
# receives it as p1 and must configure it immediately before TerminalSession.
START_TERMINAL = '.method private startTerminal(Lcom/ncrox/satanachia/LinuxRuntime$Launch;)V'
ON_DESTROY_CALL = f'invoke-static {{p0}}, {BRIDGE}->onActivityDestroyed(Landroid/app/Activity;)V'
SUPER_DESTROY = 'invoke-super {p0}, Landroid/app/Activity;->onDestroy()V'
SESSION_ANCHOR = 'new-instance v8, Lcom/termux/terminal/TerminalSession;'
SETUP = Path('smali/com/ncrox/satanachia/PtyActivity$Setup.smali')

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

def _instruction_after(lines: list[str], index: int) -> tuple[int, str] | None:
    for pos in range(index + 1, len(lines)):
        stripped = lines[pos].strip()
        if not stripped or stripped.startswith('#') or stripped.startswith('.line '):
            continue
        return pos, stripped
    return None

def patch_activity(text: str) -> str:
    text = patch_lifecycle(text, 'onResume', SUPER_RESUME, ON_RESUME_CALL)
    text = patch_lifecycle(text, 'onPause', SUPER_PAUSE, ON_PAUSE_CALL)
    text = patch_lifecycle(text, 'onDestroy', SUPER_DESTROY, ON_DESTROY_CALL)

    require(text.count(START_TERMINAL) == 1, 'expected one exact PtyActivity.startTerminal method')
    start = text.index(START_TERMINAL)
    end = text.find('\n.end method', start)
    require(end >= 0, 'unterminated PtyActivity.startTerminal method')
    method_end = end + len('\n.end method')
    method = text[start:method_end]
    require(method.count(SESSION_ANCHOR) == 1, 'expected one exact TerminalSession anchor')
    # Demand the real Launch fields in order, so this cannot patch a different code shape.
    fields = [f'iget-object v{n}, p1, Lcom/ncrox/satanachia/LinuxRuntime$Launch;->{name}:{typ}'
              for n, name, typ in ((2,'exe','Ljava/lang/String;'), (3,'cwd','Ljava/lang/String;'),
                                    (4,'args','[Ljava/lang/String;'), (5,'env','[Ljava/lang/String;'))]
    positions = [method.find(SESSION_ANCHOR)] + [method.find(field) for field in fields]
    require(all(p >= 0 for p in positions) and positions == sorted(positions)
            and all(method.count(field) == 1 for field in fields), 'unexpected TerminalSession Launch fields')
    require(method.count('NativeGitRuntime;->configure(') == 0, 'unexpected Activity Git hook')
    require(text.count(CONFIGURE_CALL) == method.count(CONFIGURE_CALL) and method.count(CONFIGURE_CALL) <= 1,
            'direct-command configure call duplicated or outside startTerminal')
    injected = CONFIGURE_CALL + '\n\n    move-result-object p1\n\n    ' + SESSION_ANCHOR
    if CONFIGURE_CALL in method:
        require(method.count(injected) == 1, 'direct-command configure must directly precede session creation')
    else:
        method = method.replace(SESSION_ANCHOR, injected, 1)
        text = text[:start] + method + text[method_end:]

    require(text.count(ON_RESUME_CALL) == 1 and text.count(ON_PAUSE_CALL) == 1
            and text.count(ON_DESTROY_CALL) == 1 and text.count(CONFIGURE_CALL) == 1,
            'direct-command integration calls are not unique')
    require('addPermissionButton' not in text,
            'direct-command patch must not add a permission UI control')
    return text

def patch_project(project: Path) -> None:
    path = project / ACTIVITY
    setup_path = project / SETUP
    require(path.is_file() and setup_path.is_file(), 'missing Activity or setup smali')
    setup = setup_path.read_text(encoding='utf-8')
    name = '.method synthetic lambda$0$com-ncrox-satanachia-PtyActivity$Setup(Landroid/content/Context;)V'
    require(setup.count(name) == 1, 'unexpected setup method')
    start = setup.index(name)
    end = setup.find('\n.end method', start)
    require(end >= 0, 'unterminated setup method')
    block = setup[start:end]
    calls = (
        'invoke-static {v0}, Lcom/ncrox/satanachia/NativeBashRuntime;->launch(Landroid/content/Context;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;',
        'invoke-static {v0, p1}, Lorg/ncrox/python/PythonBashBootstrap;->launch(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;',
        'invoke-static {v0, p1}, Lcom/ncrox/satanachia/NativeGitRuntime;->configure(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;',
        'invoke-static {v0, p1}, Lorg/ncrox/pkg/PkgRuntime;->configure(Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)Lcom/ncrox/satanachia/LinuxRuntime$Launch;',
    )
    positions = [block.find(call) for call in calls]
    require(all(p >= 0 for p in positions) and positions == sorted(positions)
            and all(block.count(call) == 1 for call in calls), 'unexpected native setup chain')
    for call in calls:
        require(re.match(r'\s*\n\s*move-result-object p1\b', block[block.index(call)+len(call):]) is not None,
                'setup Launch result does not feed p1')
    handoff = 'invoke-direct {v1, p0, p1}, Lcom/ncrox/satanachia/PtyActivity$Setup$$ExternalSyntheticLambda1;-><init>(Lcom/ncrox/satanachia/PtyActivity$Setup;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)V'
    require(block.count(handoff) == 1 and block.index(handoff) > positions[-1], 'setup Launch handoff differs')
    before = path.read_text(encoding='utf-8')
    after = patch_activity(before)
    if after != before: path.write_text(after, encoding='utf-8')

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--project', required=True, type=Path)
    args = parser.parse_args()
    patch_project(args.project)

if __name__ == '__main__': main()
