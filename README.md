# Banco de horas real

Serviço web que recalcula o banco de horas dos estagiários do Tribunal de Justiça do Piauí (TJ-PI) sem o limite diário que a intranet aplica.

No ar em https://banco-de-horas-plum.vercel.app, com o cadastro de novos usuários fechado. O [painel de exemplo](https://banco-de-horas-plum.vercel.app/#exemplo), com dados fictícios, é aberto a todos.

![Da página inicial ao painel de exemplo e à retrospectiva em PDF](docs/imagens/demo.webp)

## O problema

O registro de frequência da intranet conta no máximo 5h por dia para estagiário. Quem bate 08:00 e 14:30 trabalhou 6h30, mas a coluna "Trabalhado" mostra 05:00:00, e a 1h30 restante some do saldo. No painel de exemplo, a intranet mostra −17:10:00 e o saldo com todas as horas é +10:13:00.

O serviço entra na intranet com o usuário e a senha do estagiário, lê a tela "Registro Frequência" de cada mês e refaz a conta a partir das batidas. Ele só lê: não registra ponto nem altera nada na intranet.

## O painel

- Saldo geral ao lado do valor que a intranet mostra, e saldo de cada mês em gráfico e tabela.
- Registro dia a dia, com as batidas e o cálculo, e a lista de dias sem batida de saída.
- Retrospectiva do período em um PDF de uma página e planilha CSV com todos os dias coletados.

![Página inicial](docs/imagens/inicio.png)

![Painel com saldo geral e saldo mês a mês](docs/imagens/painel.png)

| Dia a dia | No celular |
|---|---|
| ![Horas por dia e registro de batidas](docs/imagens/dia-a-dia.png) | ![Painel no celular](docs/imagens/celular.png) |

## Como o saldo é calculado

```
bruto do dia         = soma dos pares entrada/saída das batidas
excedente do dia     = max(0, bruto − trabalhado na intranet)
saldo real do mês    = saldo do mês na intranet + excedentes do mês
saldo real acumulado = soma dos saldos reais de todos os meses
```

Para interpretar o resultado:

- Dia "Em Aberto" (sem a batida de saída) tem excedente zero, e a intranet conta zero horas nele.
- Feriados, abonos, ausências e a meta mensal continuam como a intranet calcula. Só o tempo cortado pelo limite volta para a conta.
- A intranet zera o saldo todo mês, por isso o acumulado daqui é a soma dos meses.
- O projeto é independente, sem vínculo com o TJ-PI, e o saldo mostrado não é um registro oficial.

## Rodar localmente

Requer Python 3.10 ou mais recente. No Linux e no macOS, troque `.venv/Scripts/python` por `.venv/bin/python`.

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m playwright install chromium
.venv/Scripts/python scripts/dev_web.py
```

Abra http://localhost:8000 e entre com `fulano` / `segredo`. O servidor de desenvolvimento usa um banco em memória e uma intranet simulada, sem acesso ao TJ-PI. O painel do administrador fica em http://localhost:8000/admin, com a senha `admin`.

Para calcular o próprio saldo sem o site, use o [modo local](docs/modo-local.md), que guarda tudo no seu computador.

## Testes

```
.venv/Scripts/python -m pytest -q
```

Os testes de coleta e de tela usam o Chromium contra a intranet simulada. O contrato de armazenamento roda em memória e também no Postgres quando `TEST_DATABASE_URL` está definida.

## Arquitetura e privacidade

FastAPI na Vercel, Postgres no Neon e uma coleta com Playwright em Vercel Sandbox. A senha da intranet fica guardada cifrada, e "Excluir minha conta" apaga usuário, senha e meses coletados. O diagrama, o lote de coleta, os cuidados com a senha e o painel do administrador estão em [docs/arquitetura.md](docs/arquitetura.md).

## Licença

MIT, veja [`LICENSE`](LICENSE). Os arquivos em `dashboard/vendor/` mantêm as licenças próprias: Chart.js e jsPDF (MIT) e a fonte JetBrains Mono ([SIL Open Font License](dashboard/vendor/fonts/OFL-jetbrains-mono.txt)).
