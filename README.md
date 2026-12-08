# Banco de horas real

Serviço web que recalcula o banco de horas dos estagiários do TJ-PI sem o limite diário que a intranet aplica.

No ar em https://banco-de-horas-plum.vercel.app, com o cadastro de novos usuários fechado. O painel de exemplo, com dados fictícios, fica aberto em [`/#exemplo`](https://banco-de-horas-plum.vercel.app/#exemplo).

![Da página inicial ao painel de exemplo e à retrospectiva em PDF](docs/imagens/demo.webp)

## O problema

O registro de frequência da intranet do Tribunal de Justiça do Piauí conta no máximo 5h por dia para estagiário. Quem bate 08:00 e 14:30 trabalhou 6h30, mas a coluna "Trabalhado" mostra 05:00:00, e a 1h30 restante some do saldo. Somadas ao longo de meses, essas sobras mudam o resultado: no exemplo do painel, a intranet mostra −17:10:00 e o saldo com todas as horas é +10:13:00.

O serviço entra na intranet com o usuário e a senha do estagiário, lê a tela "Registro Frequência" de cada mês, refaz a conta a partir das batidas e mostra o resultado num painel. Ele só lê; não registra ponto nem altera nada na intranet.

## O painel

![Página inicial](docs/imagens/inicio.png)

![Painel com saldo geral e saldo mês a mês](docs/imagens/painel.png)

O saldo geral abre o painel, ao lado do valor que a intranet mostra. Logo abaixo vêm o saldo de cada mês (gráfico e tabela), a lista de dias sem batida de saída e o registro dia a dia, com as batidas e o cálculo de cada dia. O painel também baixa uma retrospectiva do período em PDF, de uma página só (saldo, gráfico dos meses, destaques como o dia mais longo e a tabela consolidada), e uma planilha CSV com todos os dias coletados, pronta para abrir no Excel. O PDF é desenhado em vetor no próprio navegador, com o jsPDF e a mesma fonte do site.

| Dia a dia | No celular |
|---|---|
| ![Horas por dia e registro de batidas](docs/imagens/dia-a-dia.png) | ![Painel no celular](docs/imagens/celular.png) |

O visual imita uma folha técnica: papel quadriculado, moldura com carimbos, painéis com borda grossa e sombra dura. Valores da intranet aparecem hachurados e valores reais em mostarda; vermelho só para negativos. Tudo em JetBrains Mono, com a fonte e o Chart.js servidos pelo próprio projeto, sem CDN.

## Como o saldo é calculado

Para cada dia:

```
bruto     = soma dos pares entrada/saída das batidas
excedente = max(0, bruto − trabalhado na intranet)     (0 se o dia está "Em Aberto")
```

E para o período:

```
saldo real do mês    = saldo do mês na intranet + excedentes do mês
saldo real acumulado = soma dos saldos reais de todos os meses
```

A intranet zera o saldo todo mês ("Saldo Inicial 00:00:00"), por isso o acumulado é a soma dos meses. Feriados, abonos, ausências e a meta mensal continuam como a intranet calcula; só o tempo cortado pelo limite volta para a conta.

A tela mostra as batidas como HH:MM e guarda os segundos num balão oculto. O parser usa a versão com segundos, e com ela o bruto bate exatamente com o "Trabalhado" da intranet nos dias abaixo de 5h (09:28:14 a 14:09:43 dá 04:41:29 nos dois).

## Arquitetura

```mermaid
flowchart LR
  N[Navegador] -->|HTML, /api| F["Função Vercel (FastAPI)<br/>gru1, São Paulo"]
  F <--> DB[("Neon Postgres")]
  F -->|cria| S["Vercel Sandbox<br/>Python + Playwright + Chromium"]
  A["Painel do administrador<br/>disparo manual"] --> F
  S -->|login e leitura| I["Intranet TJ-PI"]
  S -->|grava meses| DB
  F -->|alerta de falha| E["Resend (e-mail)"]
```

- Função web (`banco/web.py`): FastAPI numa função Python da Vercel. Serve o painel, cuida da sessão e calcula o saldo a cada requisição a partir dos meses guardados.
- Coleta (`banco/coleta.py`, `banco/worker.py`): um Chromium real, porque a intranet monta a tela de frequência com AJAX. Roda numa Vercel Sandbox criada a partir de um snapshot que já tem Python, Playwright e Chromium; a cada disparo só o código do pacote `banco` é enviado.
- Parser (`banco/parser.py`): BeautifulSoup sobre o HTML da página, usando só o texto visível nas colunas certas.
- Banco (`banco/armazenamento_pg.py`): Postgres no Neon. O mesmo contrato tem uma implementação em memória (`tests/memoria.py`) e os mesmos testes rodam contra as duas.

### Decisões que vieram de testes na intranet real

- A intranet responde 403 a acessos de fora do Brasil. Testei de duas Sandboxes: `iad1` (EUA) recebeu 403 e `gru1` (São Paulo) recebeu a página de login. Por isso tudo roda em `gru1`, sem região de reserva.
- Ao trocar o ano, a lista de meses chega por AJAX; o botão "Buscar" também não recarrega a página, faz um POST e escreve a resposta num `div`. A coleta espera essas respostas em vez de esperar um tempo fixo. Num mês vazio, isso derrubou a espera de 18,3 s para 5,8 s.
- No dia 1, de madrugada, a intranet ainda não oferece o mês que começou, e o link de Frequência às vezes demora a aparecer no menu depois do login. A coleta lida com os dois casos; ambos apareceram primeiro como erro no lote.

### Lote de coleta

O lote recoleta todos os usuários ativos. Ele rodou toda madrugada por um cron da Vercel até dezembro de 2026; hoje é disparado à mão pelo painel do administrador ("Disparar lote", ou "Recoletar" numa conta só). Para agendá-lo de novo, basta acrescentar ao `vercel.json` os crons de `/api/cron` (o lote) e `/api/conferir-lote` (o alerta por e-mail).

A função tem 60 s e uma Sandbox no plano Hobby dura até 45 minutos, então o lote é dividido em partes de até 60 usuários, até 10 Sandboxes em paralelo. Cada parte coleta os usuários com `id % n == i`, uma divisão que não muda se alguém se cadastrar entre o disparo e a coleta. Quem falha por um erro passageiro da intranet é tentado de novo depois de 1, 5 e 10 minutos. A conferência olha o lote das últimas 20 horas e manda e-mail se houver erro, coleta parada ou parte que não rodou.

### Senhas e privacidade

- A senha da intranet fica cifrada com Fernet (`banco/cifra.py`); a chave só existe nas variáveis de ambiente da Vercel. A tela de entrada avisa que a senha fica guardada e como apagar a conta.
- Na primeira entrada a senha fica "pendente" até a intranet aceitá-la. Se a intranet recusar, o cadastro é desfeito.
- Contas novas só são criadas com `CADASTRO_ABERTO=1`. Com o cadastro fechado, um login desconhecido é recusado antes de qualquer coisa ser gravada; quem já tem conta continua entrando.
- Cada login tem no máximo 3 tentativas de entrada por hora.
- "Excluir minha conta" apaga usuário, senha, meses coletados e o registro de tentativas.

### Painel do administrador

`/admin` mostra usuários por situação, o último lote e os problemas encontrados, as coletas recentes e um registro de cada ação tomada. Dali dá para recoletar, bloquear ou excluir uma conta e disparar o lote ou o alerta à mão. A senha do administrador é um hash scrypt numa variável de ambiente; 5 senhas erradas por hora bloqueiam a entrada. O registro de ações guarda só o id do usuário, nunca o login.

![Painel do administrador](docs/imagens/admin.png)

## Testes

```
python -m pytest -q
```

São mais de 200 testes. `tests/intranet_simulada.py` imita o login e a tela de frequência, inclusive os AJAX e o balão com segundos, e os testes de coleta rodam o Playwright de ponta a ponta contra ela. As telas são testadas no Chromium em largura de desktop e de celular. O contrato de armazenamento roda contra a memória sempre e contra o Postgres quando `TEST_DATABASE_URL` está definida.

## Rodar localmente

Requer Python 3.10 ou mais recente.

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt     (Linux/macOS: .venv/bin/python)
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python scripts/dev_web.py
```

Abra http://localhost:8000 e entre com `fulano` / `segredo`. O servidor de desenvolvimento usa um banco em memória e a intranet simulada, então não precisa de acesso ao TJ-PI. O painel do administrador fica em http://localhost:8000/admin, com a senha `admin`.

### Modo local, para um usuário só

O projeto começou como uma ferramenta de linha de comando, e ela continua funcionando. `iniciar.bat` (Windows) ou `./iniciar.sh` prepara o ambiente e cria o `.env`; preencha nele `INTRANET_LOGIN_URL` e `INICIO_ESTAGIO` (`AAAA-MM`) e grave a senha no cofre do sistema operacional:

```
python -m banco configurar       grava usuário e senha no cofre do sistema
python -m banco                  coleta os meses pendentes e abre o painel em http://127.0.0.1:8765
python -m banco coletar --tudo   recoleta todos os meses desde INICIO_ESTAGIO
python -m banco resumo           tabela de saldos no terminal
python -m banco importar X.html  lê páginas salvas com Ctrl+S, se o login automático falhar
```

Os meses ficam em `dados/meses/AAAA-MM.json`, com o HTML original em `dados/html/`. Com `DEBUG=1` no `.env`, uma coleta que falha salva a tela da etapa em `debug/`.

## Stack

Python 3.12, FastAPI, Playwright, BeautifulSoup, psycopg 3, cryptography. Front-end em um único arquivo HTML com CSS e JavaScript sem framework, mais Chart.js. Infraestrutura na Vercel (Functions, Sandbox) e no Neon, com e-mail pelo Resend.

## Licença

MIT, veja [`LICENSE`](LICENSE). Os arquivos de terceiros em `dashboard/vendor/` mantêm as licenças próprias: Chart.js e jsPDF (MIT) e a fonte JetBrains Mono (SIL Open Font License, em `dashboard/vendor/fonts/OFL-jetbrains-mono.txt`).

Projeto independente, sem vínculo oficial com o TJ-PI.
