# Arquitetura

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

Python 3.12, FastAPI, Playwright, BeautifulSoup, psycopg 3 e cryptography. O front-end do painel é um arquivo HTML com CSS e JavaScript sem framework, mais Chart.js; o PDF é desenhado em vetor no navegador, com o jsPDF. Fontes e bibliotecas são servidas pelo próprio projeto, sem CDN.

## Leitura da intranet

- A tela mostra as batidas como HH:MM e guarda os segundos num balão oculto. O parser usa a versão com segundos, e com ela o bruto bate com o "Trabalhado" da intranet nos dias abaixo de 5h (09:28:14 a 14:09:43 dá 04:41:29 nos dois).
- Ao trocar o ano, a lista de meses chega por AJAX. O botão "Buscar" também não recarrega a página: faz um POST e escreve a resposta num `div`. A coleta espera essas respostas em vez de um tempo fixo, o que num mês vazio reduziu a espera de 18,3 s para 5,8 s.
- No dia 1, de madrugada, a intranet ainda não oferece o mês que começou, e o link de Frequência às vezes demora a aparecer no menu depois do login. A coleta lida com os dois casos.

## Lote de coleta

O lote recoleta todos os usuários ativos. Ele rodou toda madrugada por um cron da Vercel até dezembro de 2026; hoje é disparado à mão pelo painel do administrador ("Disparar lote", ou "Recoletar" numa conta só). Para agendá-lo de novo, basta acrescentar ao `vercel.json` os crons de `/api/cron` (o lote) e `/api/conferir-lote` (o alerta por e-mail).

A função tem 60 s e uma Sandbox no plano Hobby dura até 45 minutos, então o lote é dividido em partes de até 60 usuários, até 10 Sandboxes em paralelo. Cada parte coleta os usuários com `id % n == i`, uma divisão que não muda se alguém se cadastrar entre o disparo e a coleta. Quem falha por um erro passageiro da intranet é tentado de novo depois de 1, 5 e 10 minutos. A conferência olha o lote das últimas 20 horas e manda e-mail se houver erro, coleta parada ou parte que não rodou.

## Senhas e privacidade

- A senha da intranet fica cifrada com Fernet (`banco/cifra.py`); a chave fica fora do banco e do repositório. A tela de entrada avisa que a senha fica guardada e como apagar a conta.
- Na primeira entrada a senha fica "pendente" até a intranet aceitá-la. Se a intranet recusar, o cadastro é desfeito.
- Contas novas só são criadas com `CADASTRO_ABERTO=1`. Com o cadastro fechado, um login desconhecido é recusado antes de qualquer coisa ser gravada; quem já tem conta continua entrando.
- Cada login tem no máximo 3 tentativas de entrada por hora.
- "Excluir minha conta" apaga usuário, senha, meses coletados e o registro de tentativas.

## Painel do administrador

`/admin` mostra usuários por situação, o último lote e os problemas encontrados, as coletas recentes e um registro de cada ação tomada. Dali dá para recoletar, bloquear ou excluir uma conta e disparar o lote ou o alerta à mão. A senha do administrador é um hash scrypt numa variável de ambiente; 5 senhas erradas por hora bloqueiam a entrada. O registro de ações guarda só o id do usuário, nunca o login.

![Painel do administrador](imagens/admin.png)

## Visual

O painel imita uma folha técnica: papel quadriculado, moldura com carimbos, painéis com borda grossa e sombra dura. Valores da intranet aparecem hachurados e valores reais em mostarda; vermelho só para negativos. Tudo em JetBrains Mono.
