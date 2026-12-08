from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from banco import admin, cifra, web
from banco.sandbox import MINUTOS_MAXIMOS
from tests.memoria import DisparadorFalso, Memoria

SENHA = "senha-do-admin"
HASH = admin.gerar_hash(SENHA)


@pytest.fixture
def adm(monkeypatch):
    """Cliente já logado como administrador."""
    monkeypatch.setenv("CHAVE_CIFRA", cifra.gerar_chave())
    monkeypatch.setenv("CHAVE_SESSAO", "segredo-de-teste")
    monkeypatch.setenv("CADASTRO_ABERTO", "1")
    monkeypatch.setenv("CRON_SECRET", "cron-teste")
    monkeypatch.setenv("ADMIN_SENHA_HASH", HASH)
    arm, disp = Memoria(), DisparadorFalso()
    web.app.dependency_overrides[web.armazenamento] = lambda: arm
    web.app.dependency_overrides[web.disparador] = lambda: disp
    cliente = TestClient(web.app, base_url="https://testserver")
    assert cliente.post("/api/admin/entrar", json={"senha": SENHA}).status_code == 200
    yield cliente, arm, disp
    web.app.dependency_overrides.clear()


def ativo(arm, nome="ana", senha="certa"):
    u = arm.criar_usuario(nome, cifra.cifrar(senha))
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.salvar_mes(u.id, {"ano": 2026, "mes": 9, "dias": [], "resumo": {"saldo_mes": 3600}}, "<html/>")
    return arm.usuario(u.id)


def novo_cliente():
    return TestClient(web.app, base_url="https://testserver")


def test_hash_da_senha():
    assert HASH.startswith("scrypt:16384:8:1:") and HASH.count(":") == 5
    assert admin.senha_confere(SENHA, HASH)
    assert not admin.senha_confere("outra", HASH)
    assert admin.gerar_hash(SENHA) != HASH  # sal novo a cada hash
    for ruim in ("", "scrypt", "bcrypt:1:2:3:4:5", "scrypt:16384:8:1:@@@:@@@", HASH[:-10], "scrypt:x:8:1:YQ==:YQ==",
                 "scrypt:99999999999999999999:8:1:YQ==:YQ==", "scrypt:-1:8:1:YQ==:YQ=="):
        assert not admin.senha_confere(SENHA, ruim)


def test_sem_variavel_tudo_responde_404(adm, monkeypatch):
    cliente, arm, disp = adm
    monkeypatch.delenv("ADMIN_SENHA_HASH")
    assert cliente.post("/api/admin/entrar", json={"senha": SENHA}).status_code == 404
    assert cliente.get("/api/admin/resumo").status_code == 404
    assert cliente.get("/admin").status_code == 404
    # Nem pelo arquivo estático
    assert cliente.get("/admin.html").status_code == 404


def test_pagina_do_admin(adm):
    cliente, arm, disp = adm
    for caminho in ("/admin", "/admin.html"):
        r = novo_cliente().get(caminho)
        assert r.status_code == 200 and 'name="robots" content="noindex"' in r.text
        assert r.headers["cache-control"] == "no-store"


def test_cookie_do_admin(monkeypatch, adm):
    r = novo_cliente().post("/api/admin/entrar", json={"senha": SENHA})
    cookie = r.headers["set-cookie"].lower()
    assert r.json() == {"ok": True}
    for parte in ("admin=", "path=/api/admin", "httponly", "secure", "samesite=strict", "max-age=43200"):
        assert parte in cookie


def test_senha_errada_e_limite_por_hora(adm):
    cliente, arm, disp = adm
    c = novo_cliente()
    for _ in range(5):
        r = c.post("/api/admin/entrar", json={"senha": "errada"})
        assert r.status_code == 401 and r.json() == {"erro": "Senha incorreta."}
    r = c.post("/api/admin/entrar", json={"senha": SENHA})
    assert r.status_code == 429 and "admin" not in r.cookies
    assert arm.tentativas_desde("#admin", datetime.now(timezone.utc) - timedelta(hours=1)) == 5
    # Fora da janela, a senha certa volta a entrar
    arm.tentativas = [(n, em - timedelta(hours=2)) for n, em in arm.tentativas]
    assert c.post("/api/admin/entrar", json={"senha": SENHA}).status_code == 200


def test_hash_malformado_nao_quebra_a_entrada(adm, monkeypatch):
    monkeypatch.setenv("ADMIN_SENHA_HASH", HASH[:20])
    r = novo_cliente().post("/api/admin/entrar", json={"senha": SENHA})
    assert r.status_code == 401 and r.json() == {"erro": "Senha incorreta."}


def test_sem_sessao_ou_com_cookie_alheio(adm):
    cliente, arm, disp = adm
    ativo(arm)
    c = novo_cliente()
    assert c.get("/api/admin/resumo").status_code == 401
    # A sessão do estagiário não abre o admin
    assert c.post("/api/entrar", json={"usuario": "ana", "senha": "certa"}).status_code == 200
    r = c.get("/api/admin/resumo")
    assert r.status_code == 401 and r.json() == {"erro": "Entre com a senha do administrador."}
    # Cookie de admin assinado com outro salt (o da sessão do estagiário) é recusado
    falso = web._assinador().dumps("admin")
    c.cookies.set("admin", falso, domain="testserver", path="/api/admin")
    assert c.get("/api/admin/resumo").status_code == 401


def test_sessao_do_admin_nao_abre_o_painel_do_estagiario(adm):
    cliente, arm, disp = adm
    assert cliente.get("/api/dados").status_code == 401


def test_entrar_e_sair_ficam_no_registro(adm):
    cliente, arm, disp = adm
    assert cliente.post("/api/admin/sair").status_code == 200
    assert cliente.get("/api/admin/resumo").status_code == 401
    assert [a.acao for a in arm.acoes()] == ["sair", "entrar"]


def test_resumo(adm):
    cliente, arm, disp = adm
    ativo(arm, "ana")
    b = ativo(arm, "bia")
    arm.definir_situacao(b.id, "bloqueado")
    r = cliente.get("/api/admin/resumo").json()
    assert r["usuarios"] == 2 and r["por_situacao"] == {"ativo": 1, "bloqueado": 1}
    assert r["ultimo_lote"] is None and r["problemas"] == ["o lote não rodou nas últimas 20 horas"]
    web.disparar_lote(arm, disp)
    r = cliente.get("/api/admin/resumo").json()
    assert r["ultimo_lote"]["estado"] == "concluida" and r["ultimo_lote"]["usuario_id"] is None
    assert r["ultimo_lote"]["progresso"] == "1 usuários enviados ao coletor"


def test_lista_de_usuarios(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    arm.registrar_tentativa("ana")
    c = arm.criar_coleta(u.id, "cron")
    arm.atualizar_coleta(c.id, "erro", erro="falhou")
    [x] = cliente.get("/api/admin/usuarios").json()
    assert (x["id"], x["usuario_intranet"], x["situacao"], x["meses"], x["tentativas"]) == (u.id, "ana", "ativo", 1, 1)
    assert x["ultima_coleta"]["erro"] == "falhou" and x["criado_em"] and x["atualizado_em"]
    assert "senha_cifrada" not in x and "senha_pendente" not in x


def test_coletas_com_filtro_e_limite(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    a = arm.criar_coleta(u.id, "entrada")
    b = arm.criar_coleta(None, "cron")
    assert [c["id"] for c in cliente.get("/api/admin/coletas").json()] == [b.id, a.id]
    assert [c["id"] for c in cliente.get("/api/admin/coletas?tipo=entrada").json()] == [a.id]
    assert [c["id"] for c in cliente.get(f"/api/admin/coletas?usuario_id={u.id}").json()] == [a.id]
    assert len(cliente.get("/api/admin/coletas?limite=1").json()) == 1
    for ruim in ("limite=0", "limite=201", "usuario_id=x"):
        assert cliente.get(f"/api/admin/coletas?{ruim}").status_code == 422


def test_estado_de_uma_coleta(adm):
    cliente, arm, disp = adm
    c = arm.criar_coleta(None, "cron")
    arm.atualizar_coleta(c.id, "coletando", progresso="mês 1 de 2")
    r = cliente.get(f"/api/admin/coletas/{c.id}").json()
    assert (r["estado"], r["progresso"], r["tipo"]) == ("coletando", "mês 1 de 2", "cron")
    assert cliente.get("/api/admin/coletas/nao-existe").status_code == 404


def test_painel_de_um_usuario_inclusive_bloqueado(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    arm.definir_situacao(u.id, "bloqueado")
    r = cliente.get(f"/api/admin/usuarios/{u.id}/dados").json()
    assert r["usuario"] == "ana" and r["situacao"] == "bloqueado"
    assert r["totais"]["saldo_acumulado_sistema"] == 3600
    r = cliente.get("/api/admin/usuarios/999/dados")
    assert r.status_code == 404 and r.json() == {"erro": "Usuário não encontrado."}


def test_registro_de_acoes(adm):
    cliente, arm, disp = adm
    arm.registrar_acao("bloquear", 3)
    [a, b] = cliente.get("/api/admin/acoes").json()
    assert (a["acao"], a["usuario_id"]) == ("bloquear", 3) and b["acao"] == "entrar"


def acoes_de(arm):
    return [(a.acao, a.usuario_id, a.detalhe) for a in arm.acoes() if a.acao not in ("entrar", "sair")]


def test_recoletar(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    r = cliente.post(f"/api/admin/usuarios/{u.id}/recoletar", json={"modo": "historico"})
    assert r.status_code == 202
    cid = r.json()["coleta_id"]
    assert disp.chamadas == [(["--admin", cid, "--modo", "historico"], 15)]
    c = arm.coleta(cid)
    assert (c.tipo, c.usuario_id, c.estado) == ("admin", u.id, "pendente")
    assert acoes_de(arm) == [("recoletar", u.id, "historico")]
    # Outra recoleta com esta aberta é recusada
    r = cliente.post(f"/api/admin/usuarios/{u.id}/recoletar", json={"modo": "recentes"})
    assert r.status_code == 409 and len(disp.chamadas) == 1
    # Depois de terminada, pode de novo
    arm.atualizar_coleta(cid, "concluida")
    assert cliente.post(f"/api/admin/usuarios/{u.id}/recoletar", json={"modo": "recentes"}).status_code == 202


def test_recoleta_aberta_ha_mais_de_15_minutos_nao_trava(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    cid = cliente.post(f"/api/admin/usuarios/{u.id}/recoletar", json={"modo": "recentes"}).json()["coleta_id"]
    arm.coletas[cid].inicio -= timedelta(minutes=16)
    assert cliente.post(f"/api/admin/usuarios/{u.id}/recoletar", json={"modo": "recentes"}).status_code == 202


@pytest.mark.parametrize("situacao", ["validando", "bloqueado"])
def test_recoleta_recusada_pela_situacao(adm, situacao):
    cliente, arm, disp = adm
    u = ativo(arm)
    arm.definir_situacao(u.id, situacao)
    r = cliente.post(f"/api/admin/usuarios/{u.id}/recoletar", json={"modo": "recentes"})
    assert r.status_code == 409 and disp.chamadas == [] and acoes_de(arm) == []


def test_recoleta_com_modo_invalido_ou_usuario_inexistente(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    assert cliente.post(f"/api/admin/usuarios/{u.id}/recoletar", json={"modo": "tudo"}).status_code == 422
    assert cliente.post("/api/admin/usuarios/999/recoletar", json={"modo": "recentes"}).status_code == 404
    assert disp.chamadas == []


def test_recoleta_que_nao_inicia(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    disp.falhar = True
    r = cliente.post(f"/api/admin/usuarios/{u.id}/recoletar", json={"modo": "recentes"})
    assert r.status_code == 503
    [c] = arm.coletas_recentes(tipo="admin")
    assert (c.estado, c.erro) == ("erro", "o coletor não iniciou")
    assert acoes_de(arm) == [("recoletar", u.id, "recentes: o coletor não iniciou")]


def test_bloquear_e_reativar(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    assert cliente.post(f"/api/admin/usuarios/{u.id}/reativar").status_code == 409
    assert cliente.post(f"/api/admin/usuarios/{u.id}/bloquear").status_code == 200
    assert arm.usuario(u.id).situacao == "bloqueado"
    assert cliente.post(f"/api/admin/usuarios/{u.id}/reativar").status_code == 200
    assert arm.usuario(u.id).situacao == "ativo"
    assert acoes_de(arm) == [("reativar", u.id, None), ("bloquear", u.id, None)]


def test_zerar_tentativas(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    arm.registrar_tentativa("ana")
    arm.registrar_tentativa("outro")
    assert cliente.post(f"/api/admin/usuarios/{u.id}/zerar-tentativas").status_code == 200
    assert [n for n, _ in arm.tentativas] == ["outro"]
    assert acoes_de(arm) == [("zerar-tentativas", u.id, None)]


def test_excluir_exige_o_login(adm):
    cliente, arm, disp = adm
    u = ativo(arm)
    arm.registrar_tentativa("ana")
    r = cliente.request("DELETE", f"/api/admin/usuarios/{u.id}", json={"confirmar": "outra"})
    assert r.status_code == 400 and r.json() == {"erro": "O login digitado não confere."}
    assert arm.usuario(u.id) is not None
    r = cliente.request("DELETE", f"/api/admin/usuarios/{u.id}", json={"confirmar": " ana "})
    assert r.status_code == 200
    assert arm.usuario(u.id) is None and arm.meses(u.id) == [] and arm.tentativas == []
    assert acoes_de(arm) == [("excluir", u.id, None)]
    # Já excluído: 404 em qualquer ação
    for metodo, caminho in [("POST", "bloquear"), ("POST", "reativar"), ("POST", "zerar-tentativas")]:
        assert cliente.request(metodo, f"/api/admin/usuarios/{u.id}/{caminho}").status_code == 404
    assert cliente.request("DELETE", f"/api/admin/usuarios/{u.id}", json={"confirmar": "ana"}).status_code == 404


def test_disparar_lote(adm):
    cliente, arm, disp = adm
    ativo(arm)
    r = cliente.post("/api/admin/lote")
    assert r.json() == {"ok": True, "usuarios": 1, "partes": 1}
    assert disp.chamadas == [(["--todos"], MINUTOS_MAXIMOS)]
    assert acoes_de(arm) == [("lote", None, "1 usuários em 1 partes")]
    disp.falhar = True
    r = cliente.post("/api/admin/lote")
    assert r.status_code == 503
    assert r.json() == {"erro": "o coletor não iniciou em 1 de 1 partes (parte 1: RuntimeError)"}
    assert acoes_de(arm)[0] == ("lote", None, "o coletor não iniciou em 1 de 1 partes (parte 1: RuntimeError)")


def test_conferir_lote_sem_e_com_email(adm, monkeypatch):
    cliente, arm, disp = adm
    enviados = []
    monkeypatch.setattr(web.alerta, "enviar", lambda p, chave, destino: enviados.append(p) or "id")
    monkeypatch.setenv("RESEND_API_KEY", "re_teste")
    monkeypatch.setenv("ALERTA_EMAIL", "eu@exemplo.com")
    problemas = ["o lote não rodou nas últimas 20 horas"]
    r = cliente.post("/api/admin/conferir-lote", json={})
    assert r.json() == {"problemas": problemas, "email": "não pedido"} and enviados == []
    r = cliente.post("/api/admin/conferir-lote", json={"enviar_email": True})
    assert r.json() == {"problemas": problemas, "email": "enviado"} and enviados == [problemas]
    assert acoes_de(arm)[0] == ("conferir-lote", None, "1 problemas; e-mail: enviado")


def test_conferir_lote_com_falha_no_envio(adm, monkeypatch):
    cliente, arm, disp = adm
    monkeypatch.setenv("RESEND_API_KEY", "re_teste")
    monkeypatch.setenv("ALERTA_EMAIL", "eu@exemplo.com")

    def falha(*a):
        raise OSError("rede")
    monkeypatch.setattr(web.alerta, "enviar", falha)
    r = cliente.post("/api/admin/conferir-lote", json={"enviar_email": True})
    assert r.status_code == 200 and r.json()["email"] == "falhou: OSError"


def test_email_de_teste(adm, monkeypatch):
    cliente, arm, disp = adm
    enviados = []
    monkeypatch.setattr(web.alerta, "enviar", lambda p, chave, destino: enviados.append(p) or "id")
    assert cliente.post("/api/admin/email-teste").json() == {"email": "sem configuração"}
    monkeypatch.setenv("RESEND_API_KEY", "re_teste")
    monkeypatch.setenv("ALERTA_EMAIL", "eu@exemplo.com")
    assert cliente.post("/api/admin/email-teste").json() == {"email": "enviado"}
    assert enviados == [[web.alerta.TESTE]]

    def falha(*a):
        raise OSError("rede")
    monkeypatch.setattr(web.alerta, "enviar", falha)
    r = cliente.post("/api/admin/email-teste")
    assert r.status_code == 502 and r.json() == {"erro": "O envio falhou: OSError"}
    assert [d for a, _, d in acoes_de(arm)] == ["falhou: OSError", "enviado", "sem configuração"]


def test_encerrar_abandonadas(adm):
    cliente, arm, disp = adm
    r = cliente.post("/api/entrar", json={"usuario": "nova", "senha": "x"})
    arm.coletas[r.json()["coleta_id"]].inicio -= timedelta(minutes=20)
    assert cliente.post("/api/admin/encerrar-abandonadas").json() == {"encerradas": 1}
    assert arm.buscar_usuario("nova") is None
    assert acoes_de(arm) == [("encerrar-abandonadas", None, "1 encerradas")]
