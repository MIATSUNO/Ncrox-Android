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
# In the composed Git+Python app, this is the final Launch transformer in
# PtyActivity.startTerminal(). Configure satan-st only after it, not after the
# earlier Bash/Python wrapper, so the helper sees the effective launch object.
GIT_CONFIGURE_CALL = ('invoke-static {p0, p1}, Lcom/ncrox/satanachia/NativeGitRuntime;->configure('
                      'Landroid/content/Context;Lcom/ncrox/satanachia/LinuxRuntime$Launch;)'
                      'Lcom/ncrox/satanachia/LinuxRuntime$Launch;')
START_TERMINAL = '.method private startTerminal(Lcom/ncrox/satanachia/LinuxRuntime$Launch;)V'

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

    # Resolve only the actual terminal-start method and final Launch transform.
    # Refuse to guess from the earlier Bash/Python launch wrappers.
    method_headers = [line for line in text.splitlines() if line.strip() == START_TERMINAL]
    require(len(method_headers) == 1, 'expected one exact PtyActivity.startTerminal method')
    start = text.index(method_headers[0])
    end = text.find('\n.end method', start)
    require(end >= 0, 'unterminated PtyActivity.startTerminal method')
    method_end = end + len('\n.end method')
    method = text[start:method_end]
    lines = method.splitlines(keepends=True)
    git_calls = [i for i, line in enumerate(lines) if line.strip() == GIT_CONFIGURE_CALL]
    require(len(git_calls) == 1, 'expected one final NativeGitRuntime.configure hook in startTerminal')
    git_result = _instruction_after(lines, git_calls[0])
    require(git_result is not None and git_result[1] == 'move-result-object p1',
            'NativeGitRuntime.configure result must immediately feed p1')

    config_calls = [i for i, line in enumerate(lines) if line.strip() == CONFIGURE_CALL]
    require(text.count(CONFIGURE_CALL) == len(config_calls) and len(config_calls) <= 1,
            'direct-command configure call is duplicated or outside startTerminal')
    insert_after = git_result[0]
    if config_calls:
        require(config_calls[0] > insert_after, 'direct-command configure precedes final Launch transform')
        config_result = _instruction_after(lines, config_calls[0])
        require(config_result is not None and config_result[1] == 'move-result-object p1',
                'direct-command configure result must be captured in p1')
    else:
        offset = sum(len(line) for line in lines[:insert_after + 1])
        method = method[:offset] + '\n    ' + CONFIGURE_CALL + '\n\n    move-result-object p1\n' + method[offset:]
        text = text[:start] + method + text[method_end:]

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
