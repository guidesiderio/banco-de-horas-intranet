create table if not exists usuarios (
  id               bigserial primary key,
  usuario_intranet text not null unique,
  senha_cifrada    bytea not null,
  senha_pendente   bytea,
  situacao         text not null,
  criado_em        timestamptz not null default now()
);

-- O padrão true vale para os usuários anteriores à coluna, que já tinham o histórico;
-- criar_usuario grava false
alter table usuarios add column if not exists historico_completo boolean not null default true;

create table if not exists meses (
  usuario_id   bigint not null references usuarios(id) on delete cascade,
  ano_mes      text not null,
  pagina_json  jsonb not null,
  html         text not null,
  coletado_em  timestamptz not null default now(),
  primary key (usuario_id, ano_mes)
);

create table if not exists coletas (
  id          uuid primary key,
  usuario_id  bigint references usuarios(id) on delete set null,
  tipo        text not null,
  estado      text not null,
  progresso   text,
  erro        text,
  inicio      timestamptz not null default now(),
  fim         timestamptz
);
create index if not exists coletas_usuario on coletas (usuario_id, tipo, inicio desc);

create table if not exists tentativas (
  usuario_intranet text not null,
  em               timestamptz not null default now()
);
create index if not exists tentativas_nome on tentativas (usuario_intranet, em);

-- Ações do painel de controle. Sem chave estrangeira: o registro sobrevive à exclusão da
-- conta, e por isso guarda só o id, nunca o login da intranet
create table if not exists acoes_admin (
  id         bigserial primary key,
  em         timestamptz not null default now(),
  acao       text not null,
  usuario_id bigint,
  detalhe    text
);
create index if not exists acoes_admin_em on acoes_admin (em desc);
