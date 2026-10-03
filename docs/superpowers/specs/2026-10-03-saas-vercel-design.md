# Banco de horas como SaaS na Vercel

Data: 2026-10-03
Situação: aprovado em conversa, aguardando revisão do texto

## Objetivo

Transformar a ferramenta local em um site onde cada estagiário do TJ-PI entra com a própria conta da intranet e vê o saldo real do banco de horas, recalculado sem o limite diário de 5h. O dashboard, o parser e a regra de cálculo atuais são reaproveitados.

Escala prevista: dezenas de usuários. Decisões que só se justificam acima disso (fila, monitoramento externo, testes de carga) ficam fora.

## Decisões tomadas

| Tema | Decisão |
|---|---|
| Senha da intranet | Guardada cifrada no banco, usada pela coleta agendada |
| Login no SaaS | Com usuário e senha da intranet; não existe conta separada |
| Worker de coleta | Vercel Sandbox efêmera, região `gru1` |
| Stack web | Python com FastAPI nas funções da Vercel |
| Banco | Neon (Postgres), via Marketplace da Vercel |
| Frequência | Uma coleta por dia, às 03:00 no horário do Piauí; o botão "Atualizar da intranet" sai do dashboard |
| Primeiro acesso | A mesma sessão que valida a senha já coleta o histórico completo |
| Orquestração | A função cria a Sandbox diretamente, sem fila |

## Restrição verificada: bloqueio geográfico

Em 2026-10-03 foi feito um GET em `https://www.tjpi.jus.br/intranet/sistema/Login` a partir de duas Sandboxes:

| Região | Status | Resultado |
|---|---|---|
| `iad1` (EUA) | 403 | Página "Error 403", sem formulário |
| `gru1` (São Paulo) | 200 | Página de login com campo de senha |

O servidor respondeu pelo mesmo IP nas duas, então o bloqueio depende da origem do acesso. Consequências:

- o worker roda fixo em `gru1`, sem região de reserva;
- as funções da Vercel também ficam em `gru1`, para reduzir latência com o Neon e manter tudo na mesma região.

Risco ainda não verificado: o teste usou `curl`. O comportamento da intranet com Chromium headless e login real é o primeiro passo do plano de implementação.

## Arquitetura

```
Navegador -> Vercel (projeto banco-de-horas, funções em gru1)
  dashboard/            HTML estático atual + tela de entrada
  api/ (FastAPI)
    POST /api/entrar          entra ou cadastra; pode disparar Sandbox
    POST /api/sair            apaga a sessão
    GET  /api/dados           consolidar(meses do usuário da sessão)
    GET  /api/coleta/{id}     estado de uma coleta de entrada
    GET  /api/cron            chamado pelo Vercel Cron; dispara a coleta de todos
  Neon (Postgres)

Sandbox (gru1, criada a partir de snapshot, efêmera)
  python -m banco.worker --coleta <id>     entrada de um usuário
  python -m banco.worker --todos           lote noturno
  rede restrita a *.tjpi.jus.br e ao host do Neon
```

O snapshot contém Python 3.13, as dependências de `requirements.txt`, o Chromium do Playwright e o código do pacote `banco`. Cada deploy que muda o worker gera um snapshot novo; o ID do snapshot fica numa variável de ambiente do projeto.

## Componentes

| Unidade | Responsabilidade | Depende de |
|---|---|---|
| `banco/parser.py` | HTML da frequência para dict (sem mudança) | nada |
| `banco/calculo.py` | Consolidação e saldos (muda só o uso de `hoje()`) | `banco/tempo.py` |
| `banco/tempo.py` (novo) | `hoje()` no fuso `America/Fortaleza` | nada |
| `banco/cifra.py` (novo) | Cifrar e decifrar senha com Fernet; chave em `CHAVE_CIFRA` | `cryptography` |
| `banco/armazenamento.py` (novo) | Interface de leitura e gravação de usuários, meses e coletas, com duas implementações: arquivos (desenvolvimento local) e Postgres | `psycopg` |
| `banco/coleta.py` | Login e leitura dos meses; passa a receber usuário e senha como parâmetros e a gravar pela interface de armazenamento | Playwright, `parser.py` |
| `banco/worker.py` (novo) | Ponto de entrada da Sandbox: carrega usuários, decifra, chama `coleta.py`, registra o resultado | `coleta.py`, `cifra.py`, `armazenamento.py` |
| `banco/sandbox.py` (novo) | Cria a Sandbox em `gru1` a partir do snapshot e inicia o comando do worker, sem esperar o fim | SDK da Vercel Sandbox |
| `api/` (novo) | FastAPI: sessão, entrada, dados, estado da coleta, cron | `armazenamento.py`, `calculo.py`, `sandbox.py` |
| `dashboard/index.html` | Ganha a tela de entrada e a tela "conferindo/coletando"; perde o botão Atualizar; mostra "última atualização em ..." | `/api/*` |

Saem do caminho de produção: `keyring`, credenciais no `.env`, o servidor `http.server` e os comandos `importar` e `configurar`. Os comandos locais continuam funcionando para desenvolvimento com o armazenamento em arquivos.

## Modelo de dados

```sql
create table usuarios (
  id               bigserial primary key,
  usuario_intranet text not null unique,
  senha_cifrada    bytea not null,
  senha_pendente   bytea,             -- senha nova aguardando validação na intranet
  situacao         text not null,     -- validando | ativo | senha_desatualizada
  criado_em        timestamptz not null default now()
);

create table meses (
  usuario_id   bigint not null references usuarios(id) on delete cascade,
  ano_mes      text not null,         -- AAAA-MM
  pagina_json  jsonb not null,        -- saída do parser
  html         text not null,         -- página bruta, para reprocessar se o parser mudar
  coletado_em  timestamptz not null,
  primary key (usuario_id, ano_mes)
);

create table coletas (
  id          uuid primary key,
  usuario_id  bigint references usuarios(id) on delete cascade,  -- nulo no registro do lote
  tipo        text not null,          -- entrada | cron
  estado      text not null,          -- pendente | validando | coletando | concluida | senha_invalida | erro
  progresso   text,                   -- ex.: "mês 4 de 12"
  erro        text,                   -- etapa e mensagem, sem conteúdo da página
  inicio      timestamptz not null default now(),
  fim         timestamptz
);
```

Na criação de um usuário novo, `senha_cifrada` recebe a senha digitada e `situacao` fica `validando`; se a intranet recusar, a linha é apagada.

## Fluxo de dados

Entrada (`POST /api/entrar` com usuário e senha):

1. Usuário ativo e senha igual à guardada (comparação em tempo constante): cria a sessão e devolve o dashboard.
2. Usuário novo, ou senha diferente da guardada: grava a senha cifrada como pendente (ou cria o usuário em `validando`), cria uma linha em `coletas` com `tipo=entrada`, dispara a Sandbox com `--coleta <id>` e devolve `{coleta_id}`.
3. A tela consulta `GET /api/coleta/{id}` a cada 3 segundos. Estados: `validando`, `coletando` (com progresso), `concluida`, `senha_invalida`, `erro`.
4. Quando o worker confirma o login na intranet, a senha pendente passa a ser a senha guardada e o usuário fica `ativo`. A partir do estado `coletando`, a resposta de `/api/coleta/{id}` define o cookie de sessão.
5. No cadastro, o worker coleta todos os meses disponíveis. Num usuário existente que trocou a senha, coleta o mês atual e o anterior.

O `coleta_id` é um UUID aleatório e só vale para a coleta de entrada que o criou.

Lote noturno:

1. Vercel Cron às `0 6 * * *` (UTC), que corresponde a 03:00 no Piauí, chama `GET /api/cron` com `CRON_SECRET`.
2. A função dispara uma Sandbox com `--todos` e responde na hora.
3. O worker percorre os usuários `ativo` um por vez, recoleta o mês atual e o anterior e grava uma linha em `coletas` por usuário.

Sessão: cookie `HttpOnly`, `Secure`, `SameSite=Lax`, assinado com `CHAVE_SESSAO`, validade de 30 dias.

## Tratamento de erros

| Situação | Comportamento |
|---|---|
| Intranet recusa a senha na entrada de usuário novo | `senha_invalida`; a linha do usuário é apagada |
| Intranet recusa a senha nova de usuário existente | `senha_invalida`; a senha pendente é apagada e a guardada continua |
| Intranet recusa a senha no lote noturno | Usuário vira `senha_desatualizada` e sai do lote até validar uma senha nova na entrada |
| Intranet fora do ar, timeout ou 403 | Coleta `erro`; usuário continua `ativo`; o próximo lote tenta de novo |
| Falha de um usuário no meio do lote | Registra o erro e segue para o próximo |
| Sandbox não sobe em `gru1` | Coleta `erro`, sem região de reserva |
| Mais de 3 validações na intranet para o mesmo usuário em 1 hora | `POST /api/entrar` responde 429, sem disparar Sandbox |
| `CHAVE_CIFRA` ausente no worker | O worker encerra antes de abrir o navegador |
| `/api/cron` sem `CRON_SECRET` válido | 401 |

O `debug/<etapa>.png/.html` não é gerado no servidor, porque a página pode conter dados pessoais. `coletas.erro` guarda só etapa e mensagem. Capturas continuam disponíveis localmente com `DEBUG=1`.

## Segurança

- `CHAVE_CIFRA`, `CHAVE_SESSAO`, `CRON_SECRET` e a URL do Neon ficam como variáveis sensíveis da Vercel. A chave de cifra nunca vai para o banco.
- A Sandbox recebe as variáveis só no comando que executa, e a política de rede permite apenas `*.tjpi.jus.br` e o host do Neon.
- Senhas nunca aparecem em logs, respostas da API nem em `coletas.erro`.
- A conta do usuário pode ser apagada por ele (`on delete cascade` remove meses e coletas). O endpoint de exclusão entra no plano.

## Testes

| Camada | Abordagem |
|---|---|
| `parser.py`, `calculo.py` | Testes atuais, mais um teste de `hoje()` às 22:00 no Piauí (01:00 UTC do dia seguinte) |
| `cifra.py` | Ida e volta; chave errada falha; chave ausente impede o início |
| `armazenamento.py` | Um conjunto de testes de contrato aplicado às duas implementações; o Postgres usa uma branch `testes` do Neon via `TEST_DATABASE_URL` e é pulado sem ela |
| API | `TestClient` com disparo de Sandbox falso; cobre os casos de entrada, sessão, estado da coleta, limite de tentativas e cron sem segredo |
| Worker | Ponta a ponta com Playwright contra `tests/intranet_simulada.py`, gravando na branch `testes`: cadastro, senha inválida, lote com um usuário falhando |
| Intranet real | Manual, uma vez, antes do resto: Chromium headless em `gru1` com a conta do Guilherme coletando o mês atual |
| Deploy | Preview com a proteção de deploy da Vercel ligada; produção só depois de uso real no preview |

## Fora do escopo

- Fila (Vercel Queues), coletas paralelas e novas tentativas automáticas no mesmo dia.
- Coleta sob demanda pelo usuário.
- Domínio próprio, cobrança e termos de uso.
- Monitoramento externo e testes de carga.

## Pendências fora do código

- Preço e limites da Vercel Sandbox e do Neon para o volume previsto ainda não foram verificados na documentação.
