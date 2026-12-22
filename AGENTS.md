# AGENTS.md

Recalcula o banco de horas de estagiários do TJ-PI sem o limite de 5h por dia que a intranet aplica. Há dois modos com o mesmo parser e o mesmo cálculo: local (`python -m banco`) e SaaS na Vercel (`app.py`).

Código, identificadores e textos ficam em português. A interface fala direto com o estagiário ("seu saldo", "você").

## Comandos

No Linux e no macOS, troque `.venv/Scripts/python` por `.venv/bin/python`. Não há linter configurado.

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m pytest tests/test_calculo.py::test_dias_formato_real -q
.venv/Scripts/python scripts/dev_web.py         SaaS com banco em memória e intranet simulada (fulano/segredo; /admin: admin)
.venv/Scripts/python scripts/gerar_exemplo.py   regrava dashboard/exemplo.json
```

- No Windows, use `PYTHONIOENCODING=utf-8` em scripts que imprimem acentos ou o sinal de menos.
- `python -m banco configurar` e `python -m banco.admin gerar-hash` pedem senha e precisam de um terminal interativo.

## Regras de cálculo

- `excedente do dia = max(0, bruto das batidas - trabalhado do sistema)`, zero se o dia está em aberto. Batida sem par não entra no bruto.
- `saldo real do mês = saldo do mês (sistema) + excedentes do mês`.
- Os acumulados são a soma corrida dos saldos mensais. O "Saldo Acumulado" da página não serve: a intranet zera o saldo todo mês.
- `dias_sem_saida` ignora o dia de hoje, que ainda pode ser fechado.

## HTML da intranet

- A célula do dia traz um balão oculto (`display: none`) com o horário do regime antes do número; por isso Dia, Trabalhado e Informações usam só texto visível.
- Cada batida aparece como `HH:MM` visível e `HH:MM:SS` oculto. Use a versão com segundos: só com ela o bruto bate com o "Trabalhado".
- "Em Aberto" significa que faltou a batida de saída, e a intranet conta zero horas no dia.

## Armadilhas

- Push na `main` publica em produção na Vercel; as outras branches não geram deploy. Trabalhe numa branch.
- O cron está desligado e o cadastro, fechado, de propósito, desde 2026-12-08. Não religue sem pedido do dono.
- Recupere a `CHAVE_CIFRA` de `.env.vercel` ou do gerenciador de senhas antes de gerar outra: uma chave nova invalida as senhas guardadas.
- Mudou a saída do parser ou de `calculo.consolidar`? Rode `scripts/gerar_exemplo.py`, senão `tests/test_exemplo.py` falha.
- Os meses salvos já estão parseados. Mudança no parser só os alcança com `python -m banco coletar --tudo` ou reprocessando `dados/html/`.
- Reinicie o `painel` depois de editar Python: o processo não recarrega os módulos.
- A Vercel instala só `requirements.txt`; Playwright e keyring ficam em `requirements-worker.txt`. Mudou um dos dois, o snapshot da coleta precisa ser recriado.
- As tags `og:` de `dashboard/index.html` têm o domínio fixo; atualize-as se ele mudar.
- Mudanças de interface mantêm o tema de folha técnica: hachura para valores da intranet, mostarda para valores reais, tijolo só para negativos, tudo em JetBrains Mono.

O repositório é público: não grave IDs de infraestrutura, dados de usuários nem detalhes da rede do Tribunal. Essas notas e as de operação ficam em `docs/privado/intranet-e-operacao.md`, fora do git (pode não existir no seu clone).
