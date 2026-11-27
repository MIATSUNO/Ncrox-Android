# Trabalho experimental incompleto

O workflow atual NAO usa estes arquivos. Nenhum APK novo foi compilado ou testado.

Arquivo-fonte em archive/part-01.b64 ate part-08.b64: concatenar sem quebras, decodificar Base64 e verificar SHA-256 db470617aaf1419a731a2e0bc79349b562630e4a1f4bf12e39fa6ee956561c72 antes de extrair tar.gz.

A interface inclui codigo de teclado configuravel; backup e clone sao prototipos nao integrados. Pacotes nao fornecem Git, Python, pip nem GNU. O clone permanece desativado. Backup foi testado no host com 12 assercoes, mas sem testes Android. O teste do clone foi bloqueado por erro no compilador C do ambiente. Codigo nao foi compilado como app Android. Verificacoes estaticas nao comprovam funcionamento.