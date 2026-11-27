#!/usr/bin/env python3
# Materializa os protótipos sem sobrescrever conteúdo existente.
import base64
import gzip
from pathlib import Path

root = Path(__file__).resolve().parent
source = root / 'arquivos-comprimidos'
target = root / 'prototipos'
files = sorted(source.rglob('*.gz.b64'))
if not files:
    raise SystemExit('Nenhum protótipo encontrado.')
for entry in files:
    if entry.is_symlink():
        raise SystemExit('Arquivo simbólico não permitido: ' + str(entry))
    name = str(entry.relative_to(source))[:-7]
    destination = target / name
    if destination.exists() or destination.is_symlink():
        raise SystemExit('Arquivo já existe; nada foi sobrescrito: ' + str(destination))
    if any(parent.is_symlink() for parent in destination.parents if parent != root):
        raise SystemExit('Diretório simbólico não permitido.')
    raw = base64.b64decode(entry.read_text(), validate=False)
    data = gzip.decompress(raw)
    if len(data) > 1024 * 1024:
        raise SystemExit('Arquivo grande demais.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open('xb') as out:
        out.write(data)
    print(destination.relative_to(root))
