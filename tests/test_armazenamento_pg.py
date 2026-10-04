"""Reaproveitamento da conexão em Postgres, sem banco: psycopg.connect é trocado por um falso."""
import pytest

pytest.importorskip("psycopg")
from banco import armazenamento_pg  # noqa: E402
from banco.armazenamento_pg import Postgres  # noqa: E402


class ConexaoFalsa:
    def __init__(self):
        self.closed = False
        self.broken = False
        self.consultas = []

    def execute(self, sql, params=None):
        self.consultas.append(sql)
        return self

    def fetchone(self):
        return {"n": 0}

    def close(self):
        self.closed = True


@pytest.fixture
def conexoes(monkeypatch):
    abertas = []

    def conectar(url, **kw):
        abertas.append(ConexaoFalsa())
        return abertas[-1]
    monkeypatch.setattr(armazenamento_pg.psycopg, "connect", conectar)
    return abertas


def test_reaproveita_a_conexao_ate_fechar(conexoes):
    pg = Postgres("postgresql://falso")
    assert conexoes == []  # só conecta na primeira consulta
    pg.registrar_tentativa("ana")
    pg.tentativas_desde("ana", None)
    pg.apagar_tentativas("ana")
    assert len(conexoes) == 1 and len(conexoes[0].consultas) == 3
    pg.fechar()
    assert conexoes[0].closed
    pg.fechar()  # fechar de novo não falha


def test_troca_conexao_caida(conexoes):
    pg = Postgres("postgresql://falso")
    pg.registrar_tentativa("ana")
    conexoes[0].broken = True
    pg.registrar_tentativa("ana")
    conexoes[1].closed = True
    pg.registrar_tentativa("ana")
    assert len(conexoes) == 3 and [len(c.consultas) for c in conexoes] == [1, 1, 1]


def test_api_fecha_a_conexao_ao_fim_da_requisicao(conexoes, monkeypatch):
    from banco import web
    monkeypatch.setenv("DATABASE_URL", "postgresql://falso")
    dep = web.armazenamento()
    arm = next(dep)
    arm.registrar_tentativa("ana")
    with pytest.raises(StopIteration):
        next(dep)
    assert conexoes[0].closed
