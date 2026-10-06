import os
from datetime import datetime, timedelta, timezone

import pytest

from banco.armazenamento import ArquivosMeses, UsuarioJaExiste
from tests.memoria import Memoria


def _postgres():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL não definida")
    from banco.armazenamento_pg import Postgres
    arm = Postgres(url)
    arm.criar_esquema()
    arm._sql("truncate tentativas, coletas, meses, usuarios, acoes_admin restart identity cascade")
    return arm


@pytest.fixture(params=["memoria", "postgres"])
def arm(request):
    if request.param == "memoria":
        yield Memoria()
        return
    pg = _postgres()
    yield pg
    pg.fechar()


def pagina(ano, mes, saldo=0):
    return {"ano": ano, "mes": mes, "dias": [], "resumo": {"saldo_mes": saldo}}


def agora():
    return datetime.now(timezone.utc)


def test_meses_separados_por_usuario_e_substituidos(arm):
    a = arm.criar_usuario("ana", b"x")
    b = arm.criar_usuario("bia", b"y")
    arm.salvar_mes(a.id, pagina(2026, 9, 1), "<html>1</html>")
    arm.salvar_mes(a.id, pagina(2026, 9, 2), "<html>2</html>")
    arm.salvar_mes(a.id, pagina(2026, 8), "<html/>")
    assert [(p["mes"], p["resumo"]["saldo_mes"]) for p in arm.meses(a.id)] == [(8, 0), (9, 2)]
    assert arm.meses(b.id) == []
    assert arm.tem_mes(a.id, 2026, 9) and not arm.tem_mes(b.id, 2026, 9)
    assert arm.ultima_atualizacao(a.id) is not None and arm.ultima_atualizacao(b.id) is None


def test_usuario_novo_e_duplicado(arm):
    u = arm.criar_usuario("ana", b"cifrada")
    assert (u.situacao, u.senha_cifrada, u.senha_pendente) == ("validando", b"cifrada", None)
    assert u.historico_completo is False
    arm.marcar_historico_completo(u.id)
    assert arm.usuario(u.id).historico_completo is True
    with pytest.raises(UsuarioJaExiste):
        arm.criar_usuario("ana", b"outra")
    assert arm.buscar_usuario("ana").id == u.id
    assert arm.buscar_usuario("ninguem") is None


def test_confirmar_senha_troca_pendente(arm):
    u = arm.criar_usuario("ana", b"velha")
    arm.confirmar_senha(u.id, b"velha")
    arm.definir_senha_pendente(u.id, b"nova")
    arm.confirmar_senha(u.id, b"nova")
    u = arm.usuario(u.id)
    assert (u.senha_cifrada, u.senha_pendente, u.situacao) == (b"nova", None, "ativo")


def test_confirmar_senha_mantem_pendente_de_entrada_mais_nova(arm):
    u = arm.criar_usuario("ana", b"velha")
    arm.confirmar_senha(u.id, b"velha")
    arm.definir_senha_pendente(u.id, b"mais-nova")
    # Um worker antigo, que entrou com "nova", só agora fez login
    arm.confirmar_senha(u.id, b"nova")
    u = arm.usuario(u.id)
    assert (u.senha_cifrada, u.senha_pendente, u.situacao) == (b"nova", b"mais-nova", "ativo")


def test_usuarios_ativos(arm):
    a = arm.criar_usuario("ana", b"x")
    arm.criar_usuario("bia", b"y")
    arm.confirmar_senha(a.id, b"x")
    assert [u.usuario_intranet for u in arm.usuarios_ativos()] == ["ana"]
    arm.definir_situacao(a.id, "senha_desatualizada")
    assert arm.usuarios_ativos() == []


def test_apagar_usuario_mantem_coleta_sem_dono(arm):
    u = arm.criar_usuario("ana", b"x")
    arm.salvar_mes(u.id, pagina(2026, 9), "<html/>")
    c = arm.criar_coleta(u.id, "entrada")
    arm.atualizar_coleta(c.id, "senha_invalida")
    arm.apagar_usuario(u.id)
    assert arm.usuario(u.id) is None and arm.meses(u.id) == []
    c = arm.coleta(c.id)
    assert (c.estado, c.usuario_id) == ("senha_invalida", None)


def test_ciclo_da_coleta(arm):
    u = arm.criar_usuario("ana", b"x")
    c = arm.criar_coleta(u.id, "entrada")
    assert (c.estado, c.fim) == ("pendente", None)
    arm.atualizar_coleta(c.id, "coletando", progresso="mês 1 de 3")
    arm.atualizar_coleta(c.id, "coletando")
    assert arm.coleta(c.id).progresso == "mês 1 de 3"
    assert arm.coleta_aberta(u.id, "entrada", agora() - timedelta(minutes=10)).id == c.id
    assert arm.coleta_aberta(u.id, "entrada", agora() + timedelta(minutes=1)) is None
    arm.atualizar_coleta(c.id, "concluida")
    assert arm.coleta(c.id).fim is not None
    assert arm.coleta_aberta(u.id, "entrada", agora() - timedelta(minutes=10)) is None


def test_coletas_abertas_antes(arm):
    u = arm.criar_usuario("ana", b"x")
    aberta = arm.criar_coleta(u.id, "entrada")
    fechada = arm.criar_coleta(u.id, "entrada")
    arm.atualizar_coleta(fechada.id, "erro", erro="x")
    arm.criar_coleta(None, "cron")
    depois = agora() + timedelta(seconds=5)
    assert [c.id for c in arm.coletas_abertas_antes("entrada", depois)] == [aberta.id]
    assert arm.coletas_abertas_antes("entrada", agora() - timedelta(minutes=1)) == []


def test_coletas_desde(arm):
    u = arm.criar_usuario("ana", b"x")
    lote = arm.criar_coleta(None, "cron")
    c = arm.criar_coleta(u.id, "cron")
    arm.criar_coleta(u.id, "entrada")
    assert [x.id for x in arm.coletas_desde("cron", agora() - timedelta(minutes=10))] == [lote.id, c.id]
    assert arm.coletas_desde("cron", agora() + timedelta(minutes=1)) == []


def test_coleta_inexistente_ou_id_invalido(arm):
    assert arm.coleta("00000000-0000-0000-0000-000000000000") is None
    assert arm.coleta("nao-e-uuid") is None


def test_tentativas(arm):
    for _ in range(3):
        arm.registrar_tentativa("ana")
    arm.registrar_tentativa("bia")
    assert arm.tentativas_desde("ana", agora() - timedelta(hours=1)) == 3
    assert arm.tentativas_desde("ana", agora() + timedelta(seconds=5)) == 0
    arm.apagar_tentativas("ana")
    assert arm.tentativas_desde("ana", agora() - timedelta(hours=1)) == 0
    assert arm.tentativas_desde("bia", agora() - timedelta(hours=1)) == 1
    arm.apagar_tentativas_antes(agora() - timedelta(hours=1))
    assert arm.tentativas_desde("bia", agora() - timedelta(hours=1)) == 1
    arm.apagar_tentativas_antes(agora() + timedelta(seconds=5))
    assert arm.tentativas_desde("bia", agora() - timedelta(hours=1)) == 0


def test_usuario_tem_data_de_cadastro(arm):
    u = arm.criar_usuario("ana", b"x")
    assert u.criado_em is not None
    assert arm.usuario(u.id).criado_em == u.criado_em


def test_usuarios_resumo(arm):
    a = arm.criar_usuario("ana", b"x")
    b = arm.criar_usuario("bia", b"y")
    arm.confirmar_senha(a.id, b"x")
    arm.salvar_mes(a.id, pagina(2026, 8), "<html/>")
    arm.salvar_mes(a.id, pagina(2026, 9), "<html/>")
    antiga = arm.criar_coleta(a.id, "entrada")
    arm.atualizar_coleta(antiga.id, "concluida")
    nova = arm.criar_coleta(a.id, "cron")
    arm.atualizar_coleta(nova.id, "erro", erro="falhou")
    arm.registrar_tentativa("ana")
    arm.registrar_tentativa("ana")
    arm.registrar_tentativa("outro")
    r = arm.usuarios_resumo(agora() - timedelta(hours=1))
    assert [x.id for x in r] == [a.id, b.id]
    ra, rb = r
    assert (ra.usuario_intranet, ra.situacao, ra.historico_completo) == ("ana", "ativo", False)
    assert ra.criado_em is not None and ra.atualizado_em is not None
    assert (ra.meses, ra.tentativas) == (2, 2)
    assert (ra.ultima_coleta.id, ra.ultima_coleta.estado, ra.ultima_coleta.erro) == (nova.id, "erro", "falhou")
    assert (rb.meses, rb.tentativas, rb.atualizado_em, rb.ultima_coleta) == (0, 0, None, None)
    assert arm.usuarios_resumo(agora() + timedelta(minutes=1))[0].tentativas == 0


def test_coletas_recentes(arm):
    a = arm.criar_usuario("ana", b"x")
    b = arm.criar_usuario("bia", b"y")
    c1 = arm.criar_coleta(a.id, "entrada")
    c2 = arm.criar_coleta(None, "cron")
    c3 = arm.criar_coleta(b.id, "admin")
    c4 = arm.criar_coleta(a.id, "admin")
    assert [c.id for c in arm.coletas_recentes()] == [c4.id, c3.id, c2.id, c1.id]
    assert [c.id for c in arm.coletas_recentes(tipo="admin")] == [c4.id, c3.id]
    assert [c.id for c in arm.coletas_recentes(usuario_id=a.id)] == [c4.id, c1.id]
    assert [c.id for c in arm.coletas_recentes(tipo="admin", usuario_id=a.id)] == [c4.id]
    assert [c.id for c in arm.coletas_recentes(limite=2)] == [c4.id, c3.id]


def test_acoes(arm):
    arm.registrar_acao("entrar")
    arm.registrar_acao("bloquear", 7, None)
    arm.registrar_acao("recoletar", 7, "historico")
    a = arm.acoes()
    assert [(x.acao, x.usuario_id, x.detalhe) for x in a] == [
        ("recoletar", 7, "historico"), ("bloquear", 7, None), ("entrar", None, None)]
    assert all(x.em is not None and x.id for x in a)
    assert [x.acao for x in arm.acoes(limite=1)] == ["recoletar"]


def test_arquivos_meses(tmp_path):
    arq = ArquivosMeses(tmp_path)
    assert arq.meses(0) == [] and not arq.tem_mes(0, 2026, 9)
    arq.salvar_mes(0, pagina(2026, 9), "<html/>")
    assert arq.tem_mes(0, 2026, 9)
    assert (tmp_path / "html" / "2026-09.html").read_text("utf-8") == "<html/>"
    assert arq.meses(0)[0]["mes"] == 9
