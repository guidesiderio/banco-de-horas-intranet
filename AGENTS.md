# AGENTS.md

This file provides guidance to coding agents (Claude Code, Antigravity) when working with code in this repository.

## O que é

Ferramenta local que entra na intranet do TJ-PI com Playwright, lê a tela "Registro Frequência" de cada mês e recalcula o banco de horas de estagiário sem o limite diário de 5h que a intranet aplica. O resultado aparece num dashboard servido em 127.0.0.1. O plano é transformar isso num SaaS para os estagiários do Tribunal, então os textos do dashboard falam direto com o estagiário ("seu saldo", "você").

Todo o código, identificadores e textos estão em português. Manter assim.

## Comandos

Ambiente (Windows; no Linux/macOS troque `.venv/Scripts/python` por `.venv/bin/python`):

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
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
.venv/Scripts/python scripts/dev_web.py                SaaS local com banco em memória e intranet simulada (http://localhost:8000; painel de controle em /admin, senha admin)
.venv/Scripts/python -m banco.admin gerar-hash        gera o ADMIN_SENHA_HASH (pede a senha; interativo)
.venv/Scripts/python scripts/gerar_exemplo.py          regrava dashboard/exemplo.json (painel de exemplo da página inicial)
.venv/Scripts/python scripts/gerar_cartao.py           regrava dashboard/cartao.png e icone-180.png com Playwright
.venv/Scripts/python scripts/gravar_demo.py            regrava docs/imagens/demo.webp (animação do README; precisa de ffmpeg e pdftoppm)
.venv/Scripts/python -m banco.armazenamento_pg criar-esquema   cria as tabelas no Neon (DATABASE_URL)
.venv/Scripts/python -m banco.sandbox criar-snapshot   recria o snapshot da Sandbox (só quando mudar requirements*)
TEST_DATABASE_URL=... pytest tests/test_armazenamento.py   contrato também contra o Postgres
```

Neon: projeto `banco-de-horas` (`aws-sa-east-1`), branches `main` e `testes`. As strings de conexão (pooled) ficam em `.env.neon`, fora do git; carregue com `set -a; . ./.env.neon; set +a` antes de `criar-esquema` ou dos testes de contrato.

Vercel: projeto `banco-de-horas-intranet` (desde 2026-12-08; o antigo, `banco-de-horas`, foi apagado), com os domínios `banco-de-horas-plum.vercel.app` e `banco-de-horas-intranet-two.vercel.app`. Variáveis de ambiente e snapshots da Sandbox pertencem ao projeto: se ele for recriado, os dois somem. Os segredos de produção ficam em `.env.vercel`, fora do git, com cópia no gerenciador de senhas; recupere a `CHAVE_CIFRA` de lá antes de gerar outra, porque uma chave nova invalida as senhas guardadas. Snapshot novo: `vercel link` no projeto, `vercel env pull` e `criar-snapshot` com o `.env.local` carregado.

Git: a branch padrão do repositório (`guidesiderio/banco-de-horas-intranet`) é `main`, e push em `main` gera o deploy de produção na Vercel. Push em outra branch não gera deploy (`git.deploymentEnabled` no `vercel.json`); trabalhe numa branch e junte em `main` quando estiver pronto.

Dependências: `requirements.txt` é o que a Vercel instala (sem Playwright); `requirements-worker.txt` acrescenta Playwright e keyring (Sandbox e uso local); `requirements-dev.txt` acrescenta pytest, httpx e uvicorn.

Testes:

```
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m pytest tests/test_calculo.py::test_dias_formato_real -q
```

`tests/test_coleta.py` sobe `tests/intranet_simulada.py` (login `fulano`/`segredo`) e roda a coleta ponta a ponta com Playwright; serve também para testar o app sem acesso à intranet real. No Windows, prefixe `PYTHONIOENCODING=utf-8` ao rodar scripts que imprimem acentos ou o sinal de menos.

## Arquitetura

Fluxo: `coleta.py` (Playwright) -> `parser.py` (HTML -> dict) -> `dados/meses/AAAA-MM.json` + `dados/html/AAAA-MM.html` -> `calculo.py` (consolidação) -> `servidor.py` (`/api/dados`) -> `dashboard/index.html`.

- `config.py` carrega `.env` da raiz e define `DADOS`/`DEBUG`; credenciais vêm de `INTRANET_USUARIO`/`INTRANET_SENHA` ou do keyring (serviço `banco-de-horas-intranet`).
- `coleta.py`: login genérico (primeiro campo de texto visível + campo de senha), abre `INTRANET_FREQUENCIA_URL`, escolhe ano/mês nos `<select>` e clica "Buscar". Sempre recoleta o mês atual e o anterior. `coletar_intranet(usuario, senha, repo, usuario_id, modo, cfg)` serve aos dois modos (local e SaaS); modos `historico`, `recentes`, `tudo`, `pendentes`. Em falha levanta `ErroColeta` (etapa + mensagem) ou `SenhaInvalida`; `debug/<etapa>.png/.html` só com `DEBUG=1`. O `coletar()` local converte em `SystemExit`.
- O JSON salvo já é a página parseada. Mudou o parser? Os meses salvos só refletem a mudança depois de `coletar --tudo` ou de reprocessar `dados/html/*.html`.
- `calculo.py` é a regra de negócio; `servidor.py` recalcula a cada requisição, mas carrega o módulo uma vez, então reinicie o `painel` depois de editar Python.
- `dashboard/index.html` é um arquivo único (HTML+CSS+JS) com Chart.js e a fonte JetBrains Mono vendorizados em `dashboard/vendor/`; não depende de CDN. No modo local (`/api/dados` com `modo_local`) o painel abre direto; no SaaS mostra a tela de entrada, acompanha a coleta e tem Sair e Excluir conta. Sem sessão, mostra a página inicial (abertura, um dia de exemplo e o formulário) e um painel de exemplo em `/#exemplo`, desenhado com os dados fictícios de `dashboard/exemplo.json`. Com dados na tela, o topo tem "Relatório PDF" e "Planilha CSV" (todos os dias, `;` e BOM para o Excel). O PDF é uma retrospectiva de uma página A4 desenhada em vetor por `dashboard/relatorio.js` com o jsPDF (`vendor/jspdf.umd.min.js`, 2.5.2) e a JetBrains Mono em TTF reduzida a Latin-1 (`vendor/fonts/jetbrains-mono-{regular,bold}.ttf`; o jsPDF não lê woff2); os dois scripts só carregam no primeiro clique. A tabela passa a duas colunas acima de 12 meses para caber na página. Depois de entrar, o painel abre do topo. As animações de entrada (classe `revelar`, contagem do saldo, barras do dia de exemplo) só rodam sem `prefers-reduced-motion`. Mudou o formato da saída de `calculo.consolidar` ou do parser? Rode `scripts/gerar_exemplo.py`; `tests/test_exemplo.py` falha enquanto o arquivo estiver desatualizado. As tags `og:` apontam para `https://banco-de-horas-plum.vercel.app/cartao.png`; mudou o domínio, mude também essas tags.

SaaS: `app.py` -> `banco/web.py` (FastAPI nas funções da Vercel em `gru1`); Neon via `banco/armazenamento_pg.py` (esquema em `banco/esquema.sql`); `tests/memoria.py` implementa o mesmo contrato em memória. `/api/entrar` e o lote (`/api/cron` ou "Disparar lote" no `/admin`) disparam `banco/sandbox.py`, que cria uma Sandbox em `gru1` a partir de `SNAPSHOT_ID`, envia o pacote `banco` e roda `python -m banco.worker --coleta <id> | --todos [--parte i/n]`. O lote se divide em partes de até 60 usuários (no máximo 10 Sandboxes em paralelo); cada parte coleta os usuários com `id % n == i`. Quem falha por erro que não seja senha recusada é coletado de novo em até três rodadas, depois de 1, 5 e 10 minutos (repescagem), enquanto a parte estiver nos primeiros 35 minutos. Senhas cifradas com Fernet (`banco/cifra.py`). `/api/conferir-lote` (ou "Conferir e mandar e-mail" no `/admin`) roda `banco/alerta.py`, que confere as coletas do lote das últimas 20 horas e manda e-mail pelo Resend se houver erro, coleta parada ou lote que não rodou; o aviso sai da função, não da Sandbox. Sem domínio próprio, o Resend envia de `onboarding@resend.dev` e só para o e-mail do dono da conta. Variáveis: `DATABASE_URL`, `CHAVE_CIFRA`, `CHAVE_SESSAO`, `CRON_SECRET`, `SNAPSHOT_ID`, `INTRANET_LOGIN_URL`, `INTRANET_FREQUENCIA_URL`, `RESEND_API_KEY`, `ALERTA_EMAIL`, `ADMIN_SENHA_HASH`, `SANDBOX_MINUTOS_MAX` (opcional, padrão 45, o teto do Hobby), `CADASTRO_ABERTO` (opcional; só com `1` o `/api/entrar` cria conta nova, e sem ela um login desconhecido recebe 403 antes de gravar tentativa). Desde 2026-12-08 não há cron no `vercel.json`: o lote e a conferência só rodam à mão, e o cadastro está fechado em produção. Para religar, acrescente ao `vercel.json` os crons de `/api/cron` e `/api/conferir-lote`. A intranet responde 403 a acessos de fora do Brasil, por isso nada roda fora de `gru1` e não há região de reserva. "Hoje" é calculado no fuso `America/Fortaleza` (`banco/tempo.py`).

Painel de controle: `/admin` (`dashboard/admin.html`) e rotas `/api/admin/*` em `banco/admin.py`, ligados só com `ADMIN_SENHA_HASH` (hash scrypt da senha do administrador; sem ela, 404). A sessão é o cookie `admin` (12 horas, `path=/api/admin`), separado da sessão do estagiário; 5 senhas erradas por hora bloqueiam a entrada (chave `#admin` em `tentativas`). Toda ação fica em `acoes_admin`, só com o id do usuário. A recoleta do admin cria uma coleta do tipo `admin` e roda `python -m banco.worker --admin <id> --modo recentes|historico`. Conta `bloqueado` não entra, não coleta e recebe 403 em `/api/dados`. `/?ver=<id>` abre o painel de um estagiário com a sessão de admin.

Notas de operação, planos antigos e o histórico de pendências ficam em `docs/privado/`, fora do git. O repositório é público: não grave nele IDs de infraestrutura, dados de usuários nem detalhes da rede do Tribunal.

## Particularidades da intranet real (descobertas na prática)

- Login fica em `https://www.tjpi.jus.br/intranet/sistema/Login`; a tela de frequência é `.../intranet/presenca/DynMostraRegistroFrequencia-expandir?id=<id>`.
- Ao trocar o ano, a lista de meses é recarregada por AJAX (`CarregaMesesRegistroFrequencia`); a coleta espera o mês aparecer antes de selecionar.
- "Buscar" não recarrega a página: faz um POST por AJAX para `DynMostraRegistroFrequencia-submit` e escreve a resposta em `#divList`. Mês sem registro (antes do estágio) volta sem "Registro Mensal"; a coleta espera essa resposta e só 2 s depois dela, em vez dos 15 s de `ESPERA_MES_MS`. A intranet simulada imita esse AJAX.
- A célula do dia contém um balão oculto (`display: none`) com o horário do regime antes do número do dia; o parser usa só texto visível nas colunas Dia/Trabalhado/Informações.
- Cada batida aparece como `HH:MM` visível e `HH:MM:SS` num balão oculto; o parser prefere a versão com segundos e descarta a duplicata. Com segundos, o bruto bate exatamente com o "Trabalhado" do sistema.
- O link de Frequência às vezes demora a aparecer no menu depois do login; a coleta espera até 10 s e recarrega a página inicial uma vez.
- No dia 1, de madrugada, a lista de meses ainda não traz o mês que começou; a coleta pula o mês atual quando ele não aparece.
- "Em Aberto" = faltou a batida de saída; a intranet conta zero horas no dia.
- O saldo do sistema zera todo mês ("Saldo Inicial 00:00:00"); o "Saldo Acumulado" exibido é igual ao do mês.
- Do Brasil, o login headless passa sem captcha, e o link de frequência do menu basta: a SaaS não precisa de `INTRANET_FREQUENCIA_URL` (teste em `gru1`).
- Desde 2026-12, a intranet recusa conexões de parte dos IPs de saída das Sandboxes em `gru1` (o Chromium mostra `ERR_SOCKET_NOT_CONNECTED`). Em 08/12 as quatro Sandboxes de um disparo caíram em IP recusado, e o lote foi desligado. O disparo baixa o login com curl e troca a Sandbox que não recebe a página com o campo de senha (`criar_alcancando_intranet`). Só conferir se houve resposta não basta: em 07/12 o curl recebeu algo em 100 ms e o Chromium caiu do mesmo jeito.
- O Neon derruba a conexão parada. O worker fecha a conexão antes de cada espera da repescagem; sem isso, a consulta ao acordar falha e encerra o lote.
- A imagem da Sandbox é Ubuntu 26.04 com Python 3.14. O pip instala no site do usuário, então `sudo python3 -m playwright install-deps` não acha o pacote; use `sudo env PYTHONPATH=...` como em `banco/sandbox.py`.
- A imagem da Sandbox não tem `shutdown`; o PID 1 é o `sandbox-init` da Vercel, e `sudo kill -TERM 1` para a VM em poucos segundos. É assim que o worker se desliga ao terminar.
- O SDK da Sandbox aceita o `VERCEL_OIDC_TOKEN` que `vercel env pull` grava em `.env.local` (vale cerca de 12 horas); não precisa de token pessoal.

## Regras de cálculo

- `excedente do dia = max(0, bruto das batidas - trabalhado do sistema)`, zero se o dia está em aberto. Batida sem par é ignorada no bruto.
- `saldo real do mês = saldo do mês (sistema) + excedentes do mês`.
- Acumulados (sistema e real) são a soma corrida dos saldos mensais, não o "Saldo Acumulado" da página.
- `dias_sem_saida` = dias em aberto, exceto o dia de hoje.

## Dashboard

Tema "Tech Neobrutalism": folha técnica creme quadriculada com moldura e carimbos, selos numerados mostarda (#f2c230), painéis com borda de 2px e sombra dura, títulos de painel em aba, barras em texto `[|||---]`, hachura para valores da intranet e mostarda para valores reais, tijolo (#b23a2a) só para negativos. Uma única família tipográfica (JetBrains Mono). Mudanças de UI devem manter esse tema.
