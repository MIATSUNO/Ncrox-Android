# Ncrox — protótipo isolado de backup

**Prova de conceito host em Python, não integrada ao app nem testada no Android. Não usar como única cópia de dados.** Não altera ou substitui o HOME. O uso real exige implementação e revisão específicas para Android, incluindo Storage Access Framework, espaço, compatibilidade do sistema de arquivos e testes no aparelho.

## Implementado
- `create_backup(home, destino, limits)`: copia apenas diretórios e arquivos regulares em ZIP privado (0600), fora do HOME; recusa links simbólicos e arquivos especiais; faz hash SHA-256 e confere conteúdo e manifesto antes de publicar atomicamente por hard link, sem substituir nome existente.
- `verify_backup(arquivo, limits)`: confere manifesto, tipos, caminhos, limites, CRC ZIP e SHA-256 dos arquivos.
- `restore_backup(arquivo, destino_novo, limits)`: confere estrutura e extrai num diretório privado temporário irmão; verifica bytes e hash ao escrever; sincroniza arquivos/diretórios e só publica por `renameat2(RENAME_NOREPLACE)`, que falha fechado se não estiver disponível ou se o destino existir. Não faz merge nem sobrescreve.
- Limites configuráveis de contagem, profundidade, tamanho, manifesto, arquivo ZIP e reserva de espaço. Espaço consultado antes de escrever, mas concorrência pode esgotá-lo depois. Nos testes, `ENOSPC` é simulado; as escritas também podem falhar normalmente.
- Após interrupção abrupta, `.ncrox-backup-*` ou `.ncrox-restore-*` podem permanecer; a nova tentativa não os reutiliza. Este protótipo não remove automaticamente restos, pois podem conter dados privados. Uma recuperação real precisa identificar com segurança trabalhos abandonados e oferecer limpeza somente após confirmação.

## Limitações relevantes
- Não é snapshot atômico: detectar alterações durante a leitura não garante visão consistente se os dados mudarem durante ou após a varredura. Parar escritas no HOME antes de iniciar; idealmente implementar snapshots ou coordenação real. Não verifica alterações posteriores ao backup.
- Diretórios de origem e pais dos destinos devem ser confiáveis, sem alterações concorrentes maliciosas. Não foi auditado contra todo cenário de corrida. `O_NOFOLLOW` protege componentes abertos, mas isto não é uma sandbox contra usuários locais maliciosos.
- SHA-256/CRC são para integridade, não autenticidade: alguém que modifique também o manifesto pode forjar um backup. ZIP não é criptografado e contém nomes e conteúdo. Proteger o arquivo e sua localização; não expor ao público.
- Não preserva dono, permissões originais, timestamps, atributos estendidos, ACLs, links simbólicos ou identidade de hard links. Com links ou arquivos especiais, a criação falha; hard links regulares tornam-se cópias separadas.
- Crash antes da publicação não cria destino final; após publicação, erro ao sincronizar pode significar que o destino existe apesar do erro. Confirme estado e integridade antes de nova tentativa. Durabilidade em queda de energia depende do sistema de arquivos.
- Python, POSIX, hard links e `renameat2` são requisitos desta prova host; não pressupor suporte Android/SAF nem incorporar sem adaptação e auditoria. Não é um APK e não muda a migração atual do Ncrox.

## Testes
Na pasta deste protótipo: `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v test_backup`. Testes usam somente dados sintéticos e um diretório temporário próprio. Incluem round-trip, diretório vazio, conflito e links no destino, travessia, links na origem e no ZIP, nomes duplicados, integridade, limites, falta de espaço simulada, indisponibilidade de rename seguro e interrupções antes e durante a restauração/backup com nova tentativa.
