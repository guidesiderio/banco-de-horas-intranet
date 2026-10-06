# Painel de controle do administrador

Data: 2026-10-06
Situação: aprovado em conversa, aguardando revisão do texto

## Objetivo

Dar ao dono do serviço uma página web para acompanhar e operar a SaaS sem SQL no Neon nem `vercel curl`. Hoje, para ver usuários e coletas, é preciso consultar as tabelas pelo conector do Neon; para disparar o lote ou testar o alerta, `vercel curl` com o `CRON_SECRET`; e não há como bloquear uma conta ou recoletar um usuário específico.

A entrega está pronta quando, a partir de `/admin`, com a senha do administrador, for possível:

- ver todos os usuários, com situação, histórico, meses, última coleta e tentativas recentes;
- ver as coletas recentes, filtradas por tipo e por usuário, e o registro das ações do administrador;
- recoletar um usuário (meses recentes ou histórico inteiro) e acompanhar o progresso;
- bloquear e reativar uma conta, zerar as tentativas de login e excluir uma conta;
- abrir o painel de um estagiário do jeito que ele vê;
- disparar o lote, conferir o lote (com ou sem e-mail), mandar o e-mail de teste e encerrar entradas abandonadas.

## Decisões tomadas

| Tema | Decisão |
|---|---|
| Quem acessa | Só o dono; sem papéis nem vários administradores |
| Autenticação | Senha própria do administrador (`ADMIN_SENHA_HASH`), independente da conta da intranet |
| Comandos | Só ações pré-definidas, cada uma com rota própria; sem SQL nem shell pela web |
| Onde fica | `banco/admin.py` (rotas) e `dashboard/admin.html` (tela), no mesmo deploy da Vercel |
| Conta bloqueada | Não coleta, não entra e perde o acesso aos dados já coletados até ser reativada |
| Registro | Toda ação do administrador vira uma linha em `acoes_admin`, só com o id do usuário |
| Tema | Mantém o "Tech Neobrutalism" descrito no `CLAUDE.md` |

Abordagens descartadas: pôr o painel dentro de `index.html` e `web.py`, que já têm 904 e 283 linhas e fariam todo visitante baixar o código do admin; e uma ferramenta local (Streamlit ou CLI) ligada direto ao Neon, que não abre no celular, depende de `.env.neon` e do token OIDC de 12 horas para disparar Sandbox, e repetiria a lógica dos endpoints.

Também descartados: entrar no admin com um login da intranet listado em variável (quem tivesse a sessão de 30 dias ou a senha da intranet teria acesso a todos os dados) e um console SQL somente leitura (exporia `senha_cifrada` e `senha_pendente`).

## Autenticação

`ADMIN_SENHA_HASH` guarda o hash da senha calculado com `hashlib.scrypt`, no formato `scrypt:<n>:<r>:<p>:<sal base64>:<hash base64>` (dois-pontos, e não `$`, para o valor não ser expandido por shell nem por `.env`). A comparação usa `hmac.compare_digest`. O valor é gerado por `python -m banco.admin gerar-hash`, que pede a senha duas vezes com `getpass` e imprime a linha para colar na Vercel. Sem a variável, todas as rotas `/api/admin/*` e `GET /admin` respondem 404.

`POST /api/admin/entrar` com `{senha}`:

- antes de conferir, conta as tentativas da chave `#admin` na última hora em `tentativas`; com 5 ou mais, responde 429;
- senha errada registra a tentativa e responde 401;
- senha certa grava o cookie `admin`, assinado com `CHAVE_SESSAO` e `salt="admin"`, `max_age` de 12 horas, `httponly`, `secure`, `samesite="strict"` e `path="/api/admin"`, e registra a ação `entrar`.

O cookie do estagiário (`sessao`) não dá acesso ao admin, e o cookie `admin` não dá acesso a `/api/dados`. `POST /api/admin/sair` apaga o cookie e registra `sair`. O cron já apaga as tentativas com mais de uma hora, o que vale também para `#admin`; a chave não colide com logins da intranet, que não começam por `#`.

A dependência `admin_logado` responde 404 sem `ADMIN_SENHA_HASH` e 401 sem cookie válido. Todas as rotas abaixo, exceto `entrar`, usam essa dependência.

## Modelo de dados

Acréscimo em `banco/esquema.sql`:

```sql
create table if not exists acoes_admin (
  id         bigserial primary key,
  em         timestamptz not null default now(),
  acao       text not null,
  usuario_id bigint,
  detalhe    text
);
create index if not exists acoes_admin_em on acoes_admin (em desc);
```

`usuario_id` não tem chave estrangeira: o registro sobrevive à exclusão da conta. A tabela nunca guarda o login da intranet, para que "excluir apaga tudo", prometido no aviso da tela de entrada, continue verdadeiro.

Situação nova em `usuarios.situacao`: `bloqueado`. Efeitos:

- o lote já a ignora, porque `usuarios_ativos()` só devolve `ativo`;
- `POST /api/entrar` responde 403 ("Conta bloqueada. Fale com o responsável pelo serviço.") quando o login existe e está bloqueado, antes de contar ou registrar tentativa e antes de disparar Sandbox;
- `GET /api/dados` responde 403 com a mesma mensagem e fecha a sessão;
- reativar grava `ativo`; se a senha guardada estiver vencida, o lote seguinte marca `senha_desatualizada`, como hoje.

Métodos novos no contrato `Armazenamento` (`banco/armazenamento.py`), implementados em `banco/armazenamento_pg.py` e `tests/memoria.py`:

- `usuarios_resumo(desde_tentativas)`: uma linha por usuário com `id`, `usuario_intranet`, `situacao`, `historico_completo`, `criado_em`, `meses` (contagem), `atualizado_em` (máximo de `coletado_em`), a última coleta (`tipo`, `estado`, `erro`, `inicio`) e `tentativas` desde o instante dado; em Postgres, uma consulta com subconsultas laterais;
- `coletas_recentes(tipo, usuario_id, limite)`: coletas em ordem decrescente de início, com filtros opcionais;
- `registrar_acao(acao, usuario_id, detalhe)` e `acoes(limite)`.

`Usuario` ganha o campo `criado_em`, já presente na tabela.

## Rotas

Todas em `banco/admin.py`, um `APIRouter` com prefixo `/api/admin`, incluído em `web.app` antes do `mount` dos arquivos estáticos. Reaproveitam as dependências `armazenamento` e `disparador` de `web.py`, e com elas os overrides de `scripts/dev_web.py` e dos testes.

Leitura:

| Rota | Resposta |
|---|---|
| `GET /resumo` | Usuários por situação, o último disparo do lote (`estado`, `progresso`, `erro`, `inicio`) e `alerta.problemas_do_lote(arm, agora)` |
| `GET /usuarios` | `usuarios_resumo` com a janela de tentativas de `web.JANELA_TENTATIVAS` |
| `GET /coletas?tipo=&usuario_id=&limite=50` | `coletas_recentes`; `limite` entre 1 e 200 |
| `GET /coletas/{id}` | `estado`, `progresso`, `erro` de uma coleta de qualquer tipo |
| `GET /usuarios/{id}/dados` | O mesmo corpo de `/api/dados` para aquele usuário, inclusive bloqueado; 404 se não existir |
| `GET /acoes` | As 100 ações mais recentes |

Ações por usuário (404 se o usuário não existir; cada uma registra a ação com o `usuario_id`):

| Rota | Efeito |
|---|---|
| `POST /usuarios/{id}/recoletar` com `{modo}` | `modo` é `recentes` ou `historico` (422 para outro valor). 409 se o usuário estiver `validando` ou `bloqueado`, ou se houver coleta `admin` aberta para ele iniciada há menos de 15 minutos. Cria coleta do tipo `admin` e dispara `["--admin", <coleta_id>, "--modo", modo]` com `MINUTOS_ENTRADA`. Se o disparo falhar, marca a coleta como erro ("o coletor não iniciou") e responde 503. Responde 202 com `coleta_id` |
| `POST /usuarios/{id}/bloquear` | Grava `bloqueado` |
| `POST /usuarios/{id}/reativar` | Grava `ativo`; 409 se o usuário não estiver bloqueado |
| `POST /usuarios/{id}/zerar-tentativas` | `apagar_tentativas(usuario_intranet)` |
| `DELETE /usuarios/{id}` com `{confirmar}` | 400 se `confirmar` for diferente do login; senão `apagar_usuario` e `apagar_tentativas`, como em "Excluir minha conta" |

Comandos de operação (cada um registra a ação, com o resultado resumido em `detalhe`):

| Rota | Efeito |
|---|---|
| `POST /lote` | Chama `disparar_lote(arm, disp)`, extraída do corpo atual de `/api/cron` (limpeza de tentativas, encerramento de abandonadas e disparo em partes). O registro continua do tipo `cron`, para a conferência do lote contar esse disparo. `/api/cron` passa a chamar a mesma função |
| `POST /conferir-lote` com `{enviar_email}` | Devolve `problemas_do_lote`; manda o e-mail só com `enviar_email` verdadeiro e havendo problemas. A lógica de envio sai de `/api/conferir-lote` para uma função comum |
| `POST /email-teste` | Envia `alerta.TESTE`, como `/api/conferir-lote?teste=1` |
| `POST /encerrar-abandonadas` | `web.encerrar_abandonadas(arm)`; devolve quantas entradas encerrou |

## Worker

`banco/worker.py` ganha o modo `--admin <coleta_id> --modo <recentes|historico>`, exclusivo com `--coleta` e `--todos`. `executar_admin(arm, coleta_id, modo, cfg)`:

- lê a coleta e o usuário; se a coleta não existir ou o usuário tiver sido apagado, encerra a coleta com erro;
- marca `coletando`, decifra `senha_cifrada` e chama o coletor com o modo pedido, atualizando o progresso como no lote;
- `SenhaInvalida` marca o usuário `senha_desatualizada` e a coleta como erro ("a intranet recusou a senha guardada");
- `ErroColeta` e qualquer outra exceção marcam a coleta como erro com a mensagem;
- com `historico` concluído, chama `marcar_historico_completo`;
- se o usuário estava `senha_desatualizada` e a coleta terminou, volta a `ativo`, porque a senha guardada voltou a funcionar;
- termina com a coleta `concluida`.

O alerta do lote não muda: só conta coletas `cron`. O pacote `banco` é enviado à Sandbox a cada disparo, então o snapshot não precisa ser recriado.

## Tela

`GET /admin` em `web.py`, registrada antes do `mount`, devolve `dashboard/admin.html` (404 sem `ADMIN_SENHA_HASH`). A página tem `<meta name="robots" content="noindex">` e nenhum link da página pública aponta para ela. O arquivo também fica acessível como `/admin.html` pelos arquivos estáticos; isso não expõe nada, porque a página não traz dados e toda informação vem das rotas protegidas.

Arquivo único (HTML, CSS e JS), no tema do dashboard, com a fonte de `dashboard/vendor/`. Ao abrir, chama `GET /api/admin/resumo`; com 401, mostra a tela de entrada (um campo de senha e as mensagens de 401 e 429). Depois de entrar, cinco painéis com selos numerados:

1. Situação: contagem por situação, último lote e a lista de problemas atuais.
2. Usuários: tabela com login, situação, histórico, meses, atualizado em, última coleta e tentativas; até 640 px, cada linha vira um cartão. Clicar numa linha abre as ações do usuário: ver painel, recoletar recentes, recoletar histórico, bloquear ou reativar, zerar tentativas, excluir. A recoleta acompanha `GET /api/admin/coletas/{id}` a cada 3 s até um estado final e então recarrega a tabela.
3. Comandos: disparar lote, conferir lote, conferir e mandar e-mail, e-mail de teste, encerrar abandonadas. A resposta aparece num bloco de saída em texto.
4. Coletas: tabela com filtro por tipo (`entrada`, `cron`, `admin`) e por usuário.
5. Registro: as ações do administrador.

O cabeçalho tem o botão Sair. A página não usa `alert`, `confirm` nem `prompt`: bloquear, zerar tentativas, disparar lote e encerrar abandonadas pedem um segundo clique no mesmo botão ("Confirmar ..."), que volta ao normal depois de 5 s; excluir abre um campo onde é preciso digitar o login, e o botão só se habilita quando o texto bate. Qualquer 401 durante o uso volta para a tela de entrada.

## Painel do usuário visto pelo administrador

"Ver painel" abre `/?ver=<id>` numa aba nova. Em `dashboard/index.html`, com `ver` no endereço:

- os dados vêm de `/api/admin/usuarios/<id>/dados` (o cookie `admin` vai junto, porque o caminho começa com `/api/admin`);
- Sair, Excluir conta e o rodapé da conta ficam ocultos, como no modo local e no exemplo;
- uma faixa no topo, no estilo da faixa do exemplo, mostra "Visão do administrador: <login>";
- 401 mostra "Sessão de administrador expirada. Entre de novo em /admin." no lugar da tela de entrada do estagiário.

Nenhuma mudança no `render()` nem no tema.

## Testes

- `tests/test_admin.py`, com `TestClient`, `Memoria` e disparador falso, como `tests/test_web.py`: 404 sem `ADMIN_SENHA_HASH`; 401 com senha errada e 429 na sexta tentativa da hora; cookie com `path=/api/admin`, `samesite=strict` e validade de 12 horas; cookie de estagiário recusado no admin e cookie de admin recusado em `/api/dados`; cada rota de leitura; cada ação com a linha em `acoes_admin`; recoleta com 409 (validando, bloqueado, coleta aberta), 422 (modo inválido) e 503 (disparo falhou); exclusão recusada com login errado; `POST /lote` e `/api/cron` usando `disparar_lote`; `GET /admin` com e sem a variável.
- `tests/test_web.py`: conta bloqueada recebe 403 em `/api/entrar` sem registrar tentativa nem disparar; 403 em `/api/dados` com cookie apagado; fora do lote.
- `tests/test_worker.py`: `executar_admin` com senha aceita (`recentes` e `historico`, este marcando histórico completo), senha recusada, usuário apagado.
- `tests/test_armazenamento.py`: contrato de `usuarios_resumo`, `coletas_recentes`, `registrar_acao` e `acoes` em memória e, com `TEST_DATABASE_URL`, no Postgres.
- `tests/test_admin.py` também confere `gerar_hash` e `senha_admin_confere` (hash certo, errado, formato inválido).
- `scripts/dev_web.py` define `ADMIN_SENHA_HASH` para a senha `admin` e trata `--admin` no disparador local. A tela é conferida no navegador com a intranet simulada, em largura de desktop e de 375 px.

## Implantação

1. Aplicar `banco/esquema.sql` no Neon (branch `testes` para os testes de contrato, depois `main`).
2. Gerar o hash com `python -m banco.admin gerar-hash` e cadastrar `ADMIN_SENHA_HASH` na Vercel (produção).
3. Push em `main`.
4. Atualizar `CLAUDE.md` (rotas, variável, comando) e `docs/pendencias.md`.

Nenhuma variável muda na Sandbox e o snapshot continua o mesmo.

## Fora do escopo

Vários administradores ou papéis, autenticação em dois fatores, console SQL, edição de dados de meses, envio de mensagem a estagiários e paginação das tabelas (com dezenas de usuários, uma página basta).
