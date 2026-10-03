# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## O que é

Ferramenta local que entra na intranet do TJ-PI com Playwright, lê a tela "Registro Frequência" de cada mês e recalcula o banco de horas de estagiário sem o limite diário de 5h que a intranet aplica. O resultado aparece num dashboard servido em 127.0.0.1. O plano é transformar isso num SaaS para os estagiários do Tribunal, então os textos do dashboard falam direto com o estagiário ("seu saldo", "você").

Todo o código, identificadores e textos estão em português. Manter assim.

## Comandos

Ambiente (Windows; no Linux/macOS troque `.venv/Scripts/python` por `.venv/bin/python`):

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt pytest
.venv/Scripts/python -m playwright install chromium
```

`iniciar.bat` / `iniciar.sh` fazem esse preparo na primeira vez, criam `.env` a partir de `.env.example` e depois rodam `python -m banco`.

```
.venv/Scripts/python -m banco                 coleta pendentes e abre o dashboard (porta PORTA, padrão 8765)
.venv/Scripts/python -m banco coletar [--tudo]
.venv/Scripts/python -m banco painel          só o dashboard, com os dados salvos
.venv/Scripts/python -m banco resumo          tabela de saldos no terminal
.venv/Scripts/python -m banco importar X.html relê páginas salvas
.venv/Scripts/python -m banco configurar      grava usuário/senha no cofre do SO (interativo: precisa de terminal real, não funciona via "!")
```

Testes:

```
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m pytest tests/test_calculo.py::test_dias_formato_real -q
```

`tests/test_coleta.py` sobe `tests/intranet_simulada.py` (login `fulano`/`segredo`) e roda a coleta ponta a ponta com Playwright; serve também para testar o app sem acesso à intranet real. No Windows, prefixe `PYTHONIOENCODING=utf-8` ao rodar scripts que imprimem acentos ou o sinal de menos.

## Arquitetura

Fluxo: `coleta.py` (Playwright) -> `parser.py` (HTML -> dict) -> `dados/meses/AAAA-MM.json` + `dados/html/AAAA-MM.html` -> `calculo.py` (consolidação) -> `servidor.py` (`/api/dados`) -> `dashboard/index.html`.

- `config.py` carrega `.env` da raiz e define `DADOS`/`DEBUG`; credenciais vêm de `INTRANET_USUARIO`/`INTRANET_SENHA` ou do keyring (serviço `banco-de-horas-intranet`).
- `coleta.py`: login genérico (primeiro campo de texto visível + campo de senha), abre `INTRANET_FREQUENCIA_URL`, escolhe ano/mês nos `<select>` e clica "Buscar". Sempre recoleta o mês atual e o anterior. Em falha, salva `debug/<etapa>.png/.html` e encerra com `SystemExit` (o servidor converte em erro JSON).
- O JSON salvo já é a página parseada. Mudou o parser? Os meses salvos só refletem a mudança depois de `coletar --tudo` ou de reprocessar `dados/html/*.html`.
- `calculo.py` é a regra de negócio; `servidor.py` recalcula a cada requisição, mas carrega o módulo uma vez, então reinicie o `painel` depois de editar Python.
- `dashboard/index.html` é um arquivo único (HTML+CSS+JS) com Chart.js e a fonte JetBrains Mono vendorizados em `dashboard/vendor/`; não depende de CDN. O botão "Atualizar da intranet" faz `POST /api/atualizar`.

## Particularidades da intranet real (descobertas na prática)

- Login fica em `https://www.tjpi.jus.br/intranet/sistema/Login`; a tela de frequência é `.../intranet/presenca/DynMostraRegistroFrequencia-expandir?id=<id>`.
- Ao trocar o ano, a lista de meses é recarregada por AJAX (`CarregaMesesRegistroFrequencia`); a coleta espera o mês aparecer antes de selecionar.
- A célula do dia contém um balão oculto (`display: none`) com o horário do regime antes do número do dia; o parser usa só texto visível nas colunas Dia/Trabalhado/Informações.
- Cada batida aparece como `HH:MM` visível e `HH:MM:SS` num balão oculto; o parser prefere a versão com segundos e descarta a duplicata. Com segundos, o bruto bate exatamente com o "Trabalhado" do sistema.
- "Em Aberto" = faltou a batida de saída; a intranet conta zero horas no dia.
- O saldo do sistema zera todo mês ("Saldo Inicial 00:00:00"); o "Saldo Acumulado" exibido é igual ao do mês.

## Regras de cálculo

- `excedente do dia = max(0, bruto das batidas - trabalhado do sistema)`, zero se o dia está em aberto. Batida sem par é ignorada no bruto.
- `saldo real do mês = saldo do mês (sistema) + excedentes do mês`.
- Acumulados (sistema e real) são a soma corrida dos saldos mensais, não o "Saldo Acumulado" da página.
- `dias_sem_saida` = dias em aberto, exceto o dia de hoje.

## Dashboard

Tema "Tech Neobrutalism": folha técnica creme quadriculada com moldura e carimbos, selos numerados mostarda (#f2c230), painéis com borda de 2px e sombra dura, títulos de painel em aba, barras em texto `[|||---]`, hachura para valores da intranet e mostarda para valores reais, tijolo (#b23a2a) só para negativos. Uma única família tipográfica (JetBrains Mono). Mudanças de UI devem manter esse tema.
