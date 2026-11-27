# Ncrox Android

Projeto Android privado em desenvolvimento. Este repositório **não contém o aplicativo completo nem um APK**.

`arquivos-comprimidos` guarda protótipos: backup/restauração, instalação de pacotes e clone do projeto oficial. `descompactar_prototipos.py` recupera os arquivos em `prototipos`, sem sobrescrever arquivos existentes. A rotina de clone está em um único arquivo Java depois de descompactada.

Os protótipos são para avaliação em computador, não integrados ao aplicativo nem testados em Android. Backup não é criptografado nem autenticado; o gerenciador não autentica manifestos nem resolve restrições de execução no Android. O clone não executa conteúdo e ainda precisa de integração, Git nativo e testes no Android.

O Bash e o teclado estão em desenvolvimento fora deste repositório. Git, Python, pip, GNU, migração e APK não estão prontos. As fontes e licenças correspondentes ainda requerem auditoria antes da distribuição. Nunca incluir chaves privadas.
