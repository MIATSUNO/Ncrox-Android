# Satanachia Store — overlay independente para Ncrox

Este patch adiciona uma entrada real **Satanachia Store** no cabeçalho da tela do terminal e uma Activity interna em Android. O visual segue o tema existente (fundo preto, verde, fonte monoespaçada) e não muda ícone, nome público, package id ou a Activity inicial.

## Estado seguro do recurso

A tela comunica explicitamente que **não existe catálogo confiável configurado**. Não há botão de download, importação ou instalação. Nenhum catálogo/pin é inventado e não se afirma que downloads funcionem. A Activity não é exportada. O overlay do núcleo Store/pkg permanece separado: este patch não adiciona comandos executáveis, não instala/roda binários e não afirma que Satanachia Store esteja pronta para distribuição.

## Aplicação exata

Na árvore temporária usada pelo workflow `ncrox-android.yml`, após restauração do projeto e depois que `output/ncrox-ci-work/build_combined.py` já tiver sido restaurado, execute na raiz do checkout:

```sh
python3 ncrox-store-live/apply_store.py --root "$GITHUB_WORKSPACE"
```

Execute **antes** de `python output/ncrox-ci-work/build_combined.py --output ...`. O script falha se faltar arquivo, o package id não for o da variante paralela `org.ncrox.parallel121`/`org.ncrox.parallel124`, âncoras mudaram, ou o patch já foi aplicado. Ele nunca abre/edita `.github/workflows/*`, `main`, chave de assinatura ou fontes do outro agente. Aplique somente à cópia efêmera reconstruída: ele edita nela `AndroidManifest.xml`, `PtyActivity.smali`, adiciona `StoreLaunchClick.smali` e ajusta em memória/na árvore temporária o runner restaurado para incluir `StoreActivity.java` no `javac`/D8 já existente (`classes3.dex`).

No GitHub Actions, para obter um APK com a tela, o comando acima precisa ser chamado por um passo de build entre restauração e execução do builder. Este commit deliberadamente não altera o workflow ativo; sem essa chamada, o workflow existente continua gerando seu APK sem Store.

## Arquivos

- `StoreActivity.java` — tela Android fail-closed de catálogo ausente.
- `StoreLaunchClick.smali` — abre a tela por Intent explícito.
- `apply_store.py` — aplicação validada à árvore efêmera já reconstruída.
- `tests/test_apply_store.py` — testes host de aplicação, idempotência e falha segura.

## Verificação

```sh
python3 -m unittest discover -s ncrox-store-live/tests -v
```

Após aplicar, o builder já compila Java API 35 para DEX; o apktool compila o novo smali e incorpora Activity/manifesto. O workflow existente pode verificar instalação/ZIP, mas só um teste em Android valida o toque e a abertura visual. Este patch não foi integrado ao workflow nem a um APK, e não foi testado em dispositivo. Não distribuir como Store operacional: catálogo, assinatura/raiz de confiança, downloads, instalação transacional, runtime de pacotes e testes Android ainda estão ausentes.
