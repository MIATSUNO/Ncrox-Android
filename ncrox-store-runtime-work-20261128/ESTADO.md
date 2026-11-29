# Estado verificado — Satanachia Store/pkg

## CI comprovado

O overlay Store/pkg continua isolado, não integrado ao APK. GitHub Actions #46285416927, commit `6d9785716ba617a92ada711df33f2ac2eeacded2`, terminou com sucesso em 27 s. O workflow `ncrox-store-java.yml` reconstruiu e validou o ZIP do overlay (SHA-256 `b11964971639f524d77f811f6d39a2988493a4c7dd04d5010b087e2f6393e2d7`), compilou as fontes Java Store/pkg/UI contra Android API 35 e executou os testes Python preservados. Isso é validação isolada de fonte/contratos, não build de APK.

## Bloqueios para integração segura

- `apply_to_builder.py` apenas copia quatro fontes Java sem sobrescrever colisões; não liga a tela ao Activity existente, não altera o dispatcher do terminal, não compila DEX nem constrói APK.
- A tela exige índice e SHA-256 confiável provisionados fora do índice. O template continua `UNCONFIGURED`; não há catálogo autenticado nem pin de produção revisado. Não inventar ou embutir pin.
- O código permite importação/instalação de dados validados, lista e remoção/quarentena; instalação executável é deliberadamente recusada. Não fornece comandos executáveis no Bash/Bionic.
- Rollback transacional, dependências transitivas, execução Android/SELinux e testes em dispositivo não foram demonstrados. O próprio relatório do overlay alerta que a correção separada do runtime pode reutilizar inicialização obsoleta.

Por isso não anexei a Store ao builder nem gerei APK: sem cadeia de confiança e integração testável, um APK poderia induzir confiança indevida em pacotes. A composição e o script permanecem preservados para revisão.

## Critérios antes de integrar

1. Revisar o builder e ligar a tela ao Activity existente sem mudar identidade visual; compilar DEX/APK numa workflow separada da principal.
2. Provisionar uma raiz de confiança independente, autenticar índice/manifestos e catálogo, fixar dependências transitivas e política de downgrade.
3. Implementar instalação/atualização transacional com rollback; manter execução desativada até solução e testes Android/Bionic/SELinux.
4. Testar adulteração, rollback, caminhos/symlinks, colisões e remoção; validar instalação e recuperação num dispositivo sem apagar dados existentes.

Este registro explica limites; não declara Store/pkg pronta para distribuição.