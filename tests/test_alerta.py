import io
import json
from datetime import datetime, timedelta, timezone

from banco import alerta
from tests.memoria import Memoria


def agora():
    return datetime.now(timezone.utc)


def lote(arm, enviados, estado="concluida", erro=None):
    d = arm.criar_coleta(None, "cron")
    progresso = f"{enviados} usuários enviados ao coletor" if estado == "concluida" else None
    arm.atualizar_coleta(d.id, estado, progresso=progresso, erro=erro)
    return d


def coleta_usuario(arm, nome, estado, erro=None):
    u = arm.criar_usuario(nome, b"x")
    c = arm.criar_coleta(u.id, "cron")
    arm.atualizar_coleta(c.id, estado, erro=erro)
    return u


def test_lote_sem_problemas():
    arm = Memoria()
    lote(arm, 2)
    coleta_usuario(arm, "ana", "concluida")
    coleta_usuario(arm, "bia", "senha_invalida")  # senha trocada é aviso do painel, não falha
    assert alerta.problemas_do_lote(arm, agora()) == []


def test_lote_sem_usuarios_ativos_nao_e_problema():
    arm = Memoria()
    d = arm.criar_coleta(None, "cron")
    arm.atualizar_coleta(d.id, "concluida", progresso="nenhum usuário ativo")
    assert alerta.problemas_do_lote(arm, agora()) == []


def test_lote_que_nao_rodou():
    arm = Memoria()
    assert alerta.problemas_do_lote(arm, agora()) == ["o lote não rodou nas últimas 20 horas"]
    lote(arm, 1)
    assert alerta.problemas_do_lote(arm, agora() + timedelta(hours=21)) == [
        "o lote não rodou nas últimas 20 horas"]


def test_lote_que_nao_iniciou():
    arm = Memoria()
    lote(arm, 0, estado="erro", erro="o coletor não iniciou: SandboxError")
    assert alerta.problemas_do_lote(arm, agora()) == ["o lote não iniciou: o coletor não iniciou: SandboxError"]


def test_erro_parada_e_usuarios_sem_coleta():
    arm = Memoria()
    lote(arm, 4)
    coleta_usuario(arm, "ana", "concluida")
    a = coleta_usuario(arm, "bia", "erro", erro="mes: a página não mostrou 'Registro Mensal - 9/2026'.")
    b = coleta_usuario(arm, "cid", "coletando")
    assert alerta.problemas_do_lote(arm, agora()) == [
        "1 de 4 usuários ficaram sem coleta (o coletor parou antes de chegar a eles)",
        f"usuário {a.id}: mes: a página não mostrou 'Registro Mensal - 9/2026'.",
        f"usuário {b.id}: coleta parada em 'coletando'",
    ]


def test_enviar_monta_o_pedido_ao_resend():
    pedidos = []

    def abrir(req, timeout):
        pedidos.append(req)
        return io.BytesIO(b'{"id": "abc"}')

    assert alerta.enviar(["o lote não rodou"], "re_teste", "eu@exemplo.com", abrir=abrir) == "abc"
    req = pedidos[0]
    corpo = json.loads(req.data)
    assert req.full_url == "https://api.resend.com/emails" and req.get_method() == "POST"
    assert req.get_header("Authorization") == "Bearer re_teste"
    assert corpo["from"] == alerta.REMETENTE and corpo["to"] == ["eu@exemplo.com"]
    assert "o lote não rodou" in corpo["text"] and "1 problema" in corpo["subject"]
