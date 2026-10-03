# Banco de horas real (intranet TJ-PI)

O sistema de frequência da intranet limita cada dia a 5h para estagiário: quem trabalha
7h vê "05:00:00" na coluna Trabalhado, e as 2h restantes somem do saldo. Esta ferramenta
entra na intranet, lê a tela "Registro Frequência" de cada mês, recalcula o tempo pelas
batidas e mostra o saldo real num dashboard local.

## Como o saldo real é calculado

Para cada dia:

```
bruto     = soma dos pares entrada/saída das batidas
excedente = max(0, bruto - trabalhado do sistema)     (0 se o dia está "Em Aberto")
```

E então:

```
saldo real do mês     = Saldo do Mês (sistema) + excedentes do mês
saldo real acumulado  = soma dos saldos reais de todos os meses coletados
```

O sistema zera o saldo todo mês (Saldo Inicial 00:00:00), por isso o acumulado é a soma
dos saldos mensais, e não o "Saldo Acumulado" exibido na intranet.

Feriados, abonos, ausências e a meta mensal continuam valendo exatamente como o sistema
calcula; só o tempo cortado pelo limite diário volta para a conta. Exemplo: batidas
07:30 e 14:40 dão 7h10 brutas, o sistema conta 05:00:00, o excedente é 02:10:00.

A tela mostra as batidas como HH:MM e guarda os segundos num balão oculto; a ferramenta
usa os segundos (09:28:14 a 14:09:43 dá 04:41:29, igual ao sistema). Se os segundos
faltarem e o bruto ficar abaixo do valor do sistema, vale o do sistema.

## Instalação e uso

Requer Python 3.10 ou mais recente.

**Windows:** dê dois cliques em `iniciar.bat` (ou rode `iniciar.bat` no terminal).
**Linux/macOS:** `./iniciar.sh`.

Na primeira vez o script cria o ambiente virtual, instala as dependências e o Chromium do
Playwright, e cria o arquivo `.env`. Preencha nele:

- `INTRANET_LOGIN_URL`: endereço da página de login da intranet.
- `INTRANET_FREQUENCIA_URL`: endereço da tela "Registro Frequência" (copie da barra do
  navegador). Se ficar vazio, a ferramenta procura um link com "Frequência" no menu.
- `INICIO_ESTAGIO`: primeiro mês do estágio, no formato `AAAA-MM`.

Depois grave usuário e senha no cofre do sistema operacional (Gerenciador de Credenciais
do Windows, Keychain no macOS):

```
.venv\Scripts\python -m banco configurar      (Windows)
.venv/bin/python -m banco configurar          (Linux/macOS)
```

A partir daí, `iniciar.bat` (ou `./iniciar.sh`) coleta os meses e abre o dashboard em
http://127.0.0.1:8765. Para atualizar, rode `python -m banco coletar` e recarregue a página.

### Outros comandos

```
python -m banco coletar          coleta meses novos + mês atual e anterior
python -m banco coletar --tudo   recoleta todos os meses desde INICIO_ESTAGIO
python -m banco painel           abre o dashboard só com os dados salvos
python -m banco resumo           imprime a tabela de saldos no terminal
python -m banco importar X.html  lê páginas salvas com Ctrl+S no navegador
```

## Onde ficam os dados

- Senha: no cofre do sistema operacional, nunca em arquivo do projeto. Como alternativa
  existem `INTRANET_USUARIO`/`INTRANET_SENHA` no `.env` (texto puro, menos seguro).
- Meses coletados: `dados/meses/AAAA-MM.json` e o HTML original em `dados/html/`.
- `.env`, `dados/` e `debug/` estão no `.gitignore`.

## Se a coleta falhar

A ferramenta foi escrita sem acesso à intranet real, então os seletores de login e de
período são genéricos (campo de senha, selects de ano/mês, botão "Buscar"). Quando algo
não bate, e `DEBUG=1` está no `.env`, ela salva `debug/<etapa>.png` e `debug/<etapa>.html`
com o estado da página.

- Rode com `MOSTRAR_NAVEGADOR=1` no `.env` para ver o navegador agindo.
- Se o login tiver captcha ou exigir outro passo, salve a tela de frequência de cada mês
  com Ctrl+S e use `python -m banco importar arquivo.html`.
- O HTML em `debug/` (sem a senha) é o que permite ajustar o parser para a página real.

## Testes

```
pip install -r requirements-dev.txt
python -m pytest -q
```

`tests/intranet_simulada.py` imita o login e a tela de frequência para testar a coleta
de ponta a ponta com o Playwright.

## Versão web

Há também uma versão para vários estagiários, feita para a Vercel. Cada um entra com o
usuário e a senha da intranet; na primeira entrada o sistema confere a senha e lê todo o
histórico, e depois atualiza os dados toda madrugada (03:00 no Piauí).

- API FastAPI (`app.py` -> `banco/web.py`) nas funções da Vercel em `gru1` (São Paulo),
  servindo também o `dashboard/`.
- Dados em Postgres (Neon). A senha fica cifrada com Fernet; a chave (`CHAVE_CIFRA`) fica
  só nas variáveis da Vercel.
- A coleta roda numa Vercel Sandbox em `gru1`, criada a partir de um snapshot com Python,
  Playwright e Chromium (`banco/sandbox.py`, `banco/worker.py`). A intranet responde 403 a
  acessos de fora do Brasil, por isso tudo roda em São Paulo.
- Para testar sem a intranet real: `python scripts/dev_web.py` e abra http://localhost:8000
  (login `fulano` / `segredo`).

Desenho completo em `docs/superpowers/specs/2026-10-03-saas-vercel-design.md`.
