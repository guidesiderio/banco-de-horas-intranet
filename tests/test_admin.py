from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from banco import admin, cifra, web
from tests.memoria import DisparadorFalso, Memoria

SENHA = "senha-do-admin"
HASH = admin.gerar_hash(SENHA)


@pytest.fixture
def adm(monkeypatch):
    """Cliente já logado como administrador."""
    monkeypatch.setenv("CHAVE_CIFRA", cifra.gerar_chave())
    monkeypatch.setenv("CHAVE_SESSAO", "segredo-de-teste")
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
    for ruim in ("", "scrypt", "bcrypt:1:2:3:4:5", "scrypt:16384:8:1:@@@:@@@", HASH[:-10], "scrypt:x:8:1:YQ==:YQ=="):
        assert not admin.senha_confere(SENHA, ruim)


def test_sem_variavel_tudo_responde_404(adm, monkeypatch):
    cliente, arm, disp = adm
    monkeypatch.delenv("ADMIN_SENHA_HASH")
    assert cliente.post("/api/admin/entrar", json={"senha": SENHA}).status_code == 404
    assert cliente.get("/api/admin/resumo").status_code == 404
    assert cliente.get("/admin").status_code == 404


def test_pagina_do_admin(adm):
    cliente, arm, disp = adm
    r = novo_cliente().get("/admin")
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
