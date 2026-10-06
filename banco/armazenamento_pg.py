"""Armazenamento em Postgres (Neon), usado pela API e pelo worker."""
from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .armazenamento import FINAIS, Acao, Coleta, ResumoUsuario, Usuario, UsuarioJaExiste

ESQUEMA = Path(__file__).with_name("esquema.sql")


def _usuario(l: dict | None) -> Usuario | None:
    if l is None:
        return None
    pendente = l["senha_pendente"]
    return Usuario(l["id"], l["usuario_intranet"], bytes(l["senha_cifrada"]),
                   bytes(pendente) if pendente is not None else None, l["situacao"],
                   l["historico_completo"], l["criado_em"])


def _coleta(l: dict | None) -> Coleta | None:
    if l is None:
        return None
    return Coleta(str(l["id"]), l["usuario_id"], l["tipo"], l["estado"], l["progresso"],
                  l["erro"], l["inicio"], l["fim"])


class Postgres:
    """Uma conexão por instância, aberta na primeira consulta: a API cria uma instância
    por requisição e o worker uma por execução. Feche com fechar()."""

    def __init__(self, url: str):
        self.url = url
        self._con: psycopg.Connection | None = None

    def _conexao(self) -> psycopg.Connection:
        # Conexão caída (o Neon derruba as paradas) é trocada antes da consulta seguinte.
        # A consulta que falhou não é repetida: um insert poderia ficar duplicado
        if self._con is None or self._con.closed or self._con.broken:
            self._con = psycopg.connect(self.url, autocommit=True, row_factory=dict_row)
        return self._con

    def fechar(self) -> None:
        if self._con is not None:
            self._con.close()
            self._con = None

    def _sql(self, sql: str, params: tuple | None = None, uma: bool = False, todas: bool = False):
        cur = self._conexao().execute(sql, params)
        if uma:
            return cur.fetchone()
        if todas:
            return cur.fetchall()
        return None

    def criar_esquema(self) -> None:
        with psycopg.connect(self.url, autocommit=True) as con:
            con.execute(ESQUEMA.read_text("utf-8"))

    # meses
    def salvar_mes(self, usuario_id, pagina, html):
        self._sql(
            "insert into meses (usuario_id, ano_mes, pagina_json, html) values (%s, %s, %s, %s) "
            "on conflict (usuario_id, ano_mes) do update set pagina_json = excluded.pagina_json, "
            "html = excluded.html, coletado_em = now()",
            (usuario_id, f"{pagina['ano']}-{pagina['mes']:02d}", Jsonb(pagina), html))

    def meses(self, usuario_id):
        linhas = self._sql("select pagina_json from meses where usuario_id = %s order by ano_mes",
                           (usuario_id,), todas=True)
        return [l["pagina_json"] for l in linhas]

    def tem_mes(self, usuario_id, ano, mes):
        return self._sql("select 1 from meses where usuario_id = %s and ano_mes = %s",
                         (usuario_id, f"{ano}-{mes:02d}"), uma=True) is not None

    def ultima_atualizacao(self, usuario_id):
        return self._sql("select max(coletado_em) as m from meses where usuario_id = %s",
                         (usuario_id,), uma=True)["m"]

    # usuários
    def buscar_usuario(self, usuario_intranet):
        return _usuario(self._sql("select * from usuarios where usuario_intranet = %s",
                                  (usuario_intranet,), uma=True))

    def usuario(self, id):
        return _usuario(self._sql("select * from usuarios where id = %s", (id,), uma=True))

    def criar_usuario(self, usuario_intranet, senha_cifrada):
        try:
            return _usuario(self._sql(
                "insert into usuarios (usuario_intranet, senha_cifrada, situacao, historico_completo) "
                "values (%s, %s, 'validando', false) returning *", (usuario_intranet, senha_cifrada), uma=True))
        except psycopg.errors.UniqueViolation as e:
            raise UsuarioJaExiste(usuario_intranet) from e

    def definir_senha_pendente(self, id, senha_cifrada):
        self._sql("update usuarios set senha_pendente = %s where id = %s", (senha_cifrada, id))

    def confirmar_senha(self, id, usada):
        # A senha que a intranet aceitou passa a valer; uma pendente diferente é de uma
        # entrada mais nova e fica para o worker dela conferir
        self._sql("update usuarios set senha_cifrada = %s, "
                  "senha_pendente = case when senha_pendente = %s then null else senha_pendente end, "
                  "situacao = 'ativo' where id = %s", (usada, usada, id))

    def definir_situacao(self, id, situacao):
        self._sql("update usuarios set situacao = %s where id = %s", (situacao, id))

    def marcar_historico_completo(self, id):
        self._sql("update usuarios set historico_completo = true where id = %s", (id,))

    def apagar_usuario(self, id):
        self._sql("delete from usuarios where id = %s", (id,))

    def usuarios_ativos(self):
        return [_usuario(l) for l in self._sql(
            "select * from usuarios where situacao = 'ativo' order by id", todas=True)]

    # coletas
    def criar_coleta(self, usuario_id, tipo):
        return _coleta(self._sql(
            "insert into coletas (id, usuario_id, tipo, estado) values (%s, %s, %s, 'pendente') returning *",
            (str(uuid.uuid4()), usuario_id, tipo), uma=True))

    def atualizar_coleta(self, id, estado, progresso=None, erro=None):
        self._sql(
            "update coletas set estado = %s, progresso = coalesce(%s, progresso), "
            "erro = coalesce(%s, erro), fim = case when %s then now() else fim end where id = %s",
            (estado, progresso, erro, estado in FINAIS, id))

    def coleta(self, id):
        try:
            uuid.UUID(id)
        except ValueError:
            return None
        return _coleta(self._sql("select * from coletas where id = %s", (id,), uma=True))

    def coleta_aberta(self, usuario_id, tipo, desde: datetime):
        return _coleta(self._sql(
            "select * from coletas where usuario_id = %s and tipo = %s and not (estado = any(%s)) "
            "and inicio >= %s order by inicio desc limit 1",
            (usuario_id, tipo, list(FINAIS), desde), uma=True))

    def coletas_abertas_antes(self, tipo, antes: datetime):
        return [_coleta(l) for l in self._sql(
            "select * from coletas where tipo = %s and not (estado = any(%s)) and inicio < %s order by inicio",
            (tipo, list(FINAIS), antes), todas=True)]

    def coletas_desde(self, tipo, desde: datetime):
        return [_coleta(l) for l in self._sql(
            "select * from coletas where tipo = %s and inicio >= %s order by inicio",
            (tipo, desde), todas=True)]

    def coletas_recentes(self, tipo=None, usuario_id=None, limite=50):
        return [_coleta(l) for l in self._sql(
            "select * from coletas where (%s::text is null or tipo = %s) "
            "and (%s::bigint is null or usuario_id = %s) order by inicio desc limit %s",
            (tipo, tipo, usuario_id, usuario_id, limite), todas=True)]

    def usuarios_resumo(self, desde_tentativas):
        linhas = self._sql(
            "select u.id, u.usuario_intranet, u.situacao, u.historico_completo, u.criado_em, "
            "m.n as meses, m.ultima as atualizado_em, "
            "c.id as c_id, c.usuario_id as c_usuario_id, c.tipo as c_tipo, c.estado as c_estado, "
            "c.progresso as c_progresso, c.erro as c_erro, c.inicio as c_inicio, c.fim as c_fim, "
            "(select count(*) from tentativas t where t.usuario_intranet = u.usuario_intranet "
            " and t.em >= %s) as tentativas "
            "from usuarios u "
            "left join lateral (select count(*) as n, max(coletado_em) as ultima from meses "
            "                   where usuario_id = u.id) m on true "
            "left join lateral (select * from coletas where usuario_id = u.id "
            "                   order by inicio desc limit 1) c on true "
            "order by u.id", (desde_tentativas,), todas=True)
        saida = []
        for l in linhas:
            coleta = None
            if l["c_id"] is not None:
                coleta = _coleta({k[2:]: v for k, v in l.items() if k.startswith("c_")})
            saida.append(ResumoUsuario(l["id"], l["usuario_intranet"], l["situacao"], l["historico_completo"],
                                       l["criado_em"], l["meses"], l["atualizado_em"], coleta, l["tentativas"]))
        return saida

    # ações do administrador
    def registrar_acao(self, acao, usuario_id=None, detalhe=None):
        self._sql("insert into acoes_admin (acao, usuario_id, detalhe) values (%s, %s, %s)",
                  (acao, usuario_id, detalhe))

    def acoes(self, limite=100):
        return [Acao(l["id"], l["em"], l["acao"], l["usuario_id"], l["detalhe"]) for l in self._sql(
            "select * from acoes_admin order by em desc, id desc limit %s", (limite,), todas=True)]

    # tentativas
    def registrar_tentativa(self, usuario_intranet):
        self._sql("insert into tentativas (usuario_intranet) values (%s)", (usuario_intranet,))

    def tentativas_desde(self, usuario_intranet, desde):
        return self._sql("select count(*) as n from tentativas where usuario_intranet = %s and em >= %s",
                         (usuario_intranet, desde), uma=True)["n"]

    def apagar_tentativas(self, usuario_intranet):
        self._sql("delete from tentativas where usuario_intranet = %s", (usuario_intranet,))

    def apagar_tentativas_antes(self, antes):
        self._sql("delete from tentativas where em < %s", (antes,))


if __name__ == "__main__":
    if sys.argv[1:] != ["criar-esquema"]:
        sys.exit("Uso: python -m banco.armazenamento_pg criar-esquema   (usa DATABASE_URL)")
    Postgres(os.environ["DATABASE_URL"]).criar_esquema()
    print("Esquema criado.")
