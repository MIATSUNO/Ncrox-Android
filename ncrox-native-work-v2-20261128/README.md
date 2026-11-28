# Satanachia Ncrox: trabalho nativo em andamento

Oito partes Base64 formam TAR.GZ com fontes da Store, runner revisado e testes. SHA-256: 95a4b73b051451a539f130da2b24184aea824e7daebebf331a2f9fee60ef63f4.

Não integrado ao workflow nem ao aplicativo. O runner exige atualizar os pins do manifesto e fragmentos antes de executar. Os testes ELF e do runner passaram no host, bem como contratos estáticos da Store. A Store não foi compilada ou executada em Java nem no Android; é somente um núcleo local de dados. Sem build, APK ou teste Android nesta alteração. A checagem de permissão executável no ZIP também precisa ser validada contra o empacotador real. Bash real presente nos insumos locais, não há comprovação de execução no Android.
