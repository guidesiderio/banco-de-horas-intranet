# Modo local, para um usuário só

O projeto começou como uma ferramenta de linha de comando, que continua funcionando sem o site.

1. Rode `iniciar.bat` (Windows) ou `./iniciar.sh`. Na primeira vez, ele prepara o ambiente e cria o `.env`.
2. Preencha no `.env` o `INTRANET_LOGIN_URL` e o `INICIO_ESTAGIO` (`AAAA-MM`). `INTRANET_FREQUENCIA_URL` é opcional: vazio, a coleta procura o link de Frequência no menu.
3. Grave a senha no cofre do sistema operacional com `configurar` e rode de novo.

Os comandos abaixo usam o Python do ambiente (`.venv/Scripts/python`; no Linux e no macOS, `.venv/bin/python`):

```
.venv/Scripts/python -m banco configurar       grava usuário e senha no cofre do sistema
.venv/Scripts/python -m banco                  coleta os meses pendentes e abre o painel em http://127.0.0.1:8765
.venv/Scripts/python -m banco painel           abre o painel com os dados salvos, sem coletar
.venv/Scripts/python -m banco coletar --tudo   recoleta todos os meses desde INICIO_ESTAGIO
.venv/Scripts/python -m banco resumo           tabela de saldos no terminal
.venv/Scripts/python -m banco importar X.html  lê páginas salvas com Ctrl+S, se o login automático falhar
```

Os meses ficam em `dados/meses/AAAA-MM.json`, com o HTML original em `dados/html/`. Com `DEBUG=1` no `.env`, uma coleta que falha salva a tela da etapa em `debug/`.
