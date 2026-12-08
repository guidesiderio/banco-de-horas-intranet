from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from banco import alerta, cifra, web
from banco.sandbox import MINUTOS_MAXIMOS
from banco.worker import LIMITE_REPESCAGEM_S
from tests.memoria import DisparadorFalso, Memoria


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setenv("CHAVE_CIFRA", cifra.gerar_chave())
    monkeypatch.setenv("CHAVE_SESSAO", "segredo-de-teste")
    monkeypatch.setenv("CADASTRO_ABERTO", "1")
    monkeypatch.setenv("CRON_SECRET", "cron-teste")
    arm, disp = Memoria(), DisparadorFalso()
    web.app.dependency_overrides[web.armazenamento] = lambda: arm
    web.app.dependency_overrides[web.disparador] = lambda: disp
    cliente = TestClient(web.app, base_url="https://testserver")
    yield cliente, arm, disp
    web.app.dependency_overrides.clear()


def ativo(arm, nome="ana", senha="certa"):
    u = arm.criar_usuario(nome, cifra.cifrar(senha))
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.salvar_mes(u.id, {"ano": 2026, "mes": 9, "dias": [], "resumo": {"saldo_mes": 3600}}, "<html/>")
    return arm.usuario(u.id)


def entrar(cliente, usuario="ana", senha="certa"):
    return cliente.post("/api/entrar", json={"usuario": usuario, "senha": senha})


def test_cadastro_novo_dispara_coleta_sem_sessao(ctx):
    cliente, arm, disp = ctx
    r = entrar(cliente, "nova", "x")
    assert r.status_code == 202 and "sessao" not in r.cookies
    cid = r.json()["coleta_id"]
    assert disp.chamadas == [(["--coleta", cid], 15)]
    assert arm.buscar_usuario("nova").situacao == "validando"


def test_cadastro_fechado_recusa_login_novo_sem_guardar_nada(ctx, monkeypatch):
    cliente, arm, disp = ctx
    monkeypatch.delenv("CADASTRO_ABERTO")
    r = entrar(cliente, "nova", "x")
    assert r.status_code == 403 and r.json() == {"erro": web.CADASTRO_FECHADO}
    assert arm.buscar_usuario("nova") is None
    assert arm.tentativas_desde("nova", datetime.now(timezone.utc) - timedelta(hours=1)) == 0
    assert disp.chamadas == []


def test_cadastro_fechado_ainda_deixa_quem_tem_conta_entrar_e_trocar_a_senha(ctx, monkeypatch):
    cliente, arm, disp = ctx
    monkeypatch.setenv("CADASTRO_ABERTO", "0")
    ativo(arm)
    assert entrar(cliente).status_code == 200
    r = entrar(cliente, senha="nova-senha")
    assert r.status_code == 202 and len(disp.chamadas) == 1


def test_ativo_com_senha_certa_entra_sem_sandbox(ctx):
    cliente, arm, disp = ctx
    ativo(arm)
    r = entrar(cliente)
    assert r.status_code == 200 and r.json() == {"ok": True}
    d = cliente.get("/api/dados")
    assert d.status_code == 200
    corpo = d.json()
    assert corpo["totais"]["saldo_acumulado_sistema"] == 3600
    assert corpo["usuario"] == "ana" and corpo["situacao"] == "ativo" and corpo["atualizado_em"]
    assert disp.chamadas == []


def test_senha_guardada_com_chave_antiga_revalida_em_vez_de_quebrar(ctx):
    cliente, arm, disp = ctx
    u = arm.criar_usuario("ana", cifra.cifrar("certa", chave=cifra.gerar_chave()))
    arm.confirmar_senha(u.id, u.senha_cifrada)
    r = entrar(cliente)
    assert r.status_code == 202 and len(disp.chamadas) == 1
    assert cifra.decifrar(arm.usuario(u.id).senha_pendente) == "certa"


def test_ativo_com_senha_diferente_revalida_sem_trocar_a_guardada(ctx):
    cliente, arm, disp = ctx
    u = ativo(arm)
    r = entrar(cliente, "ana", "nova")
    assert r.status_code == 202 and len(disp.chamadas) == 1
    u2 = arm.usuario(u.id)
    assert cifra.decifrar(u2.senha_pendente) == "nova" and cifra.decifrar(u2.senha_cifrada) == "certa"


def test_clique_duplo_reaproveita_a_coleta(ctx):
    cliente, arm, disp = ctx
    a = entrar(cliente, "nova", "x").json()["coleta_id"]
    b = entrar(cliente, "nova", "x").json()["coleta_id"]
    assert a == b and len(disp.chamadas) == 1


def test_limite_de_tentativas_vale_para_usuario_inexistente(ctx):
    cliente, arm, disp = ctx
    for _ in range(3):
        r = entrar(cliente, "fantasma", "errada")
        assert r.status_code == 202
        # o worker recusou a senha e apagou o usuário
        cid = r.json()["coleta_id"]
        arm.atualizar_coleta(cid, "senha_invalida")
        arm.apagar_usuario(arm.buscar_usuario("fantasma").id)
    r = entrar(cliente, "fantasma", "errada")
    assert r.status_code == 429 and len(disp.chamadas) == 3


def test_falha_ao_disparar_desfaz_cadastro(ctx):
    cliente, arm, disp = ctx
    disp.falhar = True
    r = entrar(cliente, "nova", "x")
    assert r.status_code == 503
    assert arm.buscar_usuario("nova") is None
    assert [c.estado for c in arm.coletas.values()] == ["erro"]


def test_acompanhar_coleta_e_receber_sessao(ctx):
    cliente, arm, disp = ctx
    cid = entrar(cliente, "nova", "x").json()["coleta_id"]
    r = cliente.get(f"/api/coleta/{cid}")
    assert r.json()["estado"] == "pendente" and "sessao" not in r.cookies
    u = arm.buscar_usuario("nova")
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.atualizar_coleta(cid, "coletando", progresso="mês 2 de 9")
    r = cliente.get(f"/api/coleta/{cid}")
    assert r.json() == {"estado": "coletando", "progresso": "mês 2 de 9", "erro": None}
    assert "sessao" in r.cookies
    assert cliente.get("/api/dados").status_code == 200


def test_senha_invalida_no_cadastro_chega_a_tela(ctx):
    cliente, arm, disp = ctx
    cid = entrar(cliente, "nova", "x").json()["coleta_id"]
    arm.atualizar_coleta(cid, "senha_invalida")
    arm.apagar_usuario(arm.buscar_usuario("nova").id)
    r = cliente.get(f"/api/coleta/{cid}")
    assert r.status_code == 200 and r.json()["estado"] == "senha_invalida"
    assert "sessao" not in r.cookies


def test_coleta_abandonada_vira_erro_e_apaga_cadastro(ctx):
    cliente, arm, disp = ctx
    cid = entrar(cliente, "nova", "x").json()["coleta_id"]
    arm.coletas[cid].inicio -= timedelta(minutes=16)
    r = cliente.get(f"/api/coleta/{cid}")
    assert r.json()["estado"] == "erro"
    assert arm.buscar_usuario("nova") is None


CRON = {"Authorization": "Bearer cron-teste"}


def envelhecer(arm, cid, minutos=16):
    arm.coletas[cid].inicio -= timedelta(minutes=minutos)


def test_cron_encerra_cadastro_abandonado(ctx):
    cliente, arm, disp = ctx
    cid = entrar(cliente, "nova", "x").json()["coleta_id"]
    recente = entrar(cliente, "outra", "y").json()["coleta_id"]
    envelhecer(arm, cid)
    cliente.get("/api/cron", headers=CRON)
    assert arm.coleta(cid).estado == "erro" and arm.buscar_usuario("nova") is None
    # A que ainda está no prazo continua como estava
    assert arm.coleta(recente).estado == "pendente"
    assert arm.buscar_usuario("outra").situacao == "validando"


def test_troca_de_senha_abandonada_antes_do_login_descarta_a_senha_nova(ctx):
    cliente, arm, disp = ctx
    u = ativo(arm)
    cid = entrar(cliente, "ana", "nova").json()["coleta_id"]
    envelhecer(arm, cid)
    cliente.get("/api/cron", headers=CRON)
    u2 = arm.usuario(u.id)
    assert u2.situacao == "ativo" and u2.senha_pendente is None
    assert cifra.decifrar(u2.senha_cifrada) == "certa"


def test_troca_de_senha_abandonada_depois_do_login_fica_como_esta(ctx):
    cliente, arm, disp = ctx
    u = ativo(arm)
    cid = entrar(cliente, "ana", "nova").json()["coleta_id"]
    arm.confirmar_senha(u.id, arm.usuario(u.id).senha_pendente)
    arm.atualizar_coleta(cid, "coletando")
    envelhecer(arm, cid)
    cliente.get("/api/cron", headers=CRON)
    assert arm.coleta(cid).estado == "erro"
    assert cifra.decifrar(arm.usuario(u.id).senha_cifrada) == "nova"


def test_abandonada_nao_desfaz_entrada_mais_nova(ctx):
    cliente, arm, disp = ctx
    velha = entrar(cliente, "nova", "x").json()["coleta_id"]
    envelhecer(arm, velha, 11)
    # Passados os 10 minutos de reaproveitamento, a nova tentativa abre outra coleta
    nova = entrar(cliente, "nova", "x").json()["coleta_id"]
    assert nova != velha
    envelhecer(arm, velha, 5)
    cliente.get("/api/cron", headers=CRON)
    assert arm.coleta(velha).estado == "erro" and arm.coleta(nova).estado == "pendente"
    u = arm.buscar_usuario("nova")
    assert u.situacao == "validando" and u.senha_pendente is not None


def test_coleta_inexistente_invalida_ou_do_cron(ctx):
    cliente, arm, disp = ctx
    assert cliente.get("/api/coleta/nao-existe").status_code == 404
    c = arm.criar_coleta(None, "cron")
    assert cliente.get(f"/api/coleta/{c.id}").status_code == 404


def test_dados_sem_sessao_e_conta_apagada(ctx):
    cliente, arm, disp = ctx
    assert cliente.get("/api/dados").status_code == 401
    u = ativo(arm)
    entrar(cliente)
    arm.apagar_usuario(u.id)
    r = cliente.get("/api/dados")
    assert r.status_code == 401


def test_cookie_adulterado(ctx):
    cliente, arm, disp = ctx
    ativo(arm)
    cliente.cookies.set("sessao", "1.adulterado", domain="testserver")
    assert cliente.get("/api/dados").status_code == 401


def test_sair_e_excluir_conta(ctx):
    cliente, arm, disp = ctx
    u = ativo(arm)
    entrar(cliente)
    assert cliente.post("/api/sair").status_code == 200
    assert cliente.get("/api/dados").status_code == 401
    entrar(cliente)
    arm.registrar_tentativa(u.usuario_intranet)
    arm.registrar_tentativa("outra")
    assert cliente.delete("/api/conta").status_code == 200
    assert arm.usuario(u.id) is None and arm.meses(u.id) == []
    assert arm.tentativas_desde(u.usuario_intranet, datetime.now(timezone.utc) - timedelta(hours=1)) == 0
    assert len(arm.tentativas) == 1
    assert cliente.delete("/api/conta").status_code == 401


def test_cron(ctx):
    cliente, arm, disp = ctx
    assert cliente.get("/api/cron").status_code == 401
    assert cliente.get("/api/cron", headers={"Authorization": "Bearer errado"}).status_code == 401
    ok = {"Authorization": "Bearer cron-teste"}
    assert cliente.get("/api/cron", headers=ok).json() == {"ok": True, "usuarios": 0, "partes": 0}
    assert disp.chamadas == []
    ativo(arm, "ana")
    ativo(arm, "bia")
    assert cliente.get("/api/cron", headers=ok).json() == {"ok": True, "usuarios": 2, "partes": 1}
    # A Sandbox do lote recebe o teto, para caber a repescagem do worker
    assert disp.chamadas == [(["--todos"], MINUTOS_MAXIMOS)]
    assert MINUTOS_MAXIMOS * 60 > LIMITE_REPESCAGEM_S + 5 * 60


def test_cron_apaga_tentativas_fora_da_janela(ctx):
    cliente, arm, disp = ctx
    agora = datetime.now(timezone.utc)
    arm.tentativas = [("antiga", agora - timedelta(hours=2)), ("recente", agora - timedelta(minutes=30))]
    cliente.get("/api/cron", headers={"Authorization": "Bearer cron-teste"})
    assert [nome for nome, _ in arm.tentativas] == ["recente"]


def test_cron_respeita_o_teto_da_sandbox(ctx):
    cliente, arm, disp = ctx
    for i in range(20):
        ativo(arm, f"u{i}")
    cliente.get("/api/cron", headers={"Authorization": "Bearer cron-teste"})
    assert disp.chamadas == [(["--todos"], 45)]


def test_cron_divide_o_lote_em_partes(ctx):
    cliente, arm, disp = ctx
    for i in range(130):
        ativo(arm, f"u{i}")
    r = cliente.get("/api/cron", headers=CRON).json()
    assert r == {"ok": True, "usuarios": 130, "partes": 3}
    assert sorted(disp.chamadas) == [(["--todos", "--parte", f"{i}/3"], 45) for i in range(3)]
    registro = next(c for c in arm.coletas.values() if c.tipo == "cron")
    assert registro.progresso == "130 usuários enviados ao coletor em 3 partes"


def test_cron_nao_passa_de_dez_partes(ctx):
    cliente, arm, disp = ctx
    for i in range(700):
        ativo(arm, f"u{i}")
    assert cliente.get("/api/cron", headers=CRON).json()["partes"] == 10


def test_cron_registra_parte_que_nao_iniciou(ctx):
    cliente, arm, disp = ctx
    for i in range(61):
        ativo(arm, f"u{i}")
    original = disp.disparar

    def disparar(args, minutos):
        if args[-1] == "1/2":
            raise RuntimeError("cota")
        original(args, minutos)
    disp.disparar = disparar
    assert cliente.get("/api/cron", headers=CRON).status_code == 503
    assert disp.chamadas == [(["--todos", "--parte", "0/2"], 45)]
    registro = next(c for c in arm.coletas.values() if c.tipo == "cron")
    assert registro.erro == "o coletor não iniciou em 1 de 2 partes (parte 2: RuntimeError)"



def test_cron_leva_o_token_da_requisicao_a_cada_parte(ctx):
    # Na Vercel, o runtime põe os cabeçalhos da requisição numa ContextVar, e o SDK da
    # Sandbox tira dela o x-vercel-oidc-token; as partes rodam em threads do pool
    from vercel.headers import get_headers, set_headers

    cliente, arm, disp = ctx
    for i in range(130):
        ativo(arm, f"u{i}")
    tokens = []
    disp.disparar = lambda args, minutos: tokens.append((get_headers() or {}).get("x-vercel-oidc-token"))

    async def runtime(scope, receive, send):
        set_headers({"x-vercel-oidc-token": "token-da-requisicao"})
        await web.app(scope, receive, send)

    r = TestClient(runtime, base_url="https://testserver").get("/api/cron", headers=CRON)
    assert r.status_code == 200
    assert tokens == ["token-da-requisicao"] * 3


def test_conferir_lote(ctx, monkeypatch):
    cliente, arm, disp = ctx
    enviados = []
    monkeypatch.setattr(web.alerta, "enviar", lambda p, chave, destino: enviados.append((p, chave, destino)) or "id")
    ok = {"Authorization": "Bearer cron-teste"}
    assert cliente.get("/api/conferir-lote").status_code == 401
    # Sem RESEND_API_KEY, o problema aparece só na resposta
    r = cliente.get("/api/conferir-lote", headers=ok).json()
    assert r == {"ok": True, "problemas": ["o lote não rodou nas últimas 20 horas"], "email": "sem configuração"}
    monkeypatch.setenv("RESEND_API_KEY", "re_teste")
    monkeypatch.setenv("ALERTA_EMAIL", "eu@exemplo.com")
    assert cliente.get("/api/conferir-lote", headers=ok).json()["email"] == "enviado"
    assert enviados == [(["o lote não rodou nas últimas 20 horas"], "re_teste", "eu@exemplo.com")]
    # Lote em ordem: nenhum e-mail
    cliente.get("/api/cron", headers=ok)
    assert cliente.get("/api/conferir-lote", headers=ok).json() == {"ok": True, "problemas": [], "email": "não precisou"}
    assert len(enviados) == 1


def test_conferir_lote_em_modo_teste_envia_mesmo_sem_problema(ctx, monkeypatch):
    cliente, arm, disp = ctx
    enviados = []
    monkeypatch.setattr(web.alerta, "enviar", lambda p, chave, destino: enviados.append(p) or "id")
    monkeypatch.setenv("RESEND_API_KEY", "re_teste")
    monkeypatch.setenv("ALERTA_EMAIL", "eu@exemplo.com")
    ok = {"Authorization": "Bearer cron-teste"}
    assert cliente.get("/api/conferir-lote?teste=1").status_code == 401
    cliente.get("/api/cron", headers=ok)
    assert cliente.get("/api/conferir-lote?teste=1", headers=ok).json()["email"] == "enviado"
    assert enviados == [[alerta.TESTE]]


def test_conferir_lote_com_falha_no_envio(ctx, monkeypatch):
    cliente, arm, disp = ctx
    monkeypatch.setenv("RESEND_API_KEY", "re_teste")
    monkeypatch.setenv("ALERTA_EMAIL", "eu@exemplo.com")

    def falha(*a):
        raise OSError("sem rede")

    monkeypatch.setattr(web.alerta, "enviar", falha)
    r = cliente.get("/api/conferir-lote", headers={"Authorization": "Bearer cron-teste"})
    assert r.status_code == 502 and r.json()["email"] == "falhou: OSError"


def test_entrada_vazia(ctx):
    cliente, arm, disp = ctx
    assert entrar(cliente, "  ", "x").status_code == 400


def test_esperar_conferencia_alheia_nao_gasta_tentativas(ctx):
    cliente, arm, disp = ctx
    entrar(cliente, "nova", "certa")
    for _ in range(10):
        assert entrar(cliente, "nova", "outra").status_code == 409
    assert arm.tentativas_desde("nova", datetime.now(timezone.utc) - timedelta(hours=1)) == 1


def test_dashboard_estatico(ctx):
    cliente, arm, disp = ctx
    r = cliente.get("/")
    assert r.status_code == 200 and "Banco de horas real" in r.text


def test_senha_diferente_durante_conferencia_nao_recebe_a_coleta_alheia(ctx):
    cliente, arm, disp = ctx
    legitima = entrar(cliente, "nova", "certa").json()["coleta_id"]
    r = entrar(cliente, "nova", "chute")
    assert r.status_code == 409 and r.json().get("coleta_id") != legitima
    assert r.headers["retry-after"] == "15" and 540 < r.json()["aguardar_s"] <= 600
    assert len(disp.chamadas) == 1
    assert cifra.decifrar(arm.buscar_usuario("nova").senha_cifrada) == "certa"


def test_exemplo_estatico_sem_sessao(ctx):
    cliente, arm, disp = ctx
    r = cliente.get("/exemplo.json")
    assert r.status_code == 200 and r.json()["usuario"] == "exemplo"


def test_pagina_inicial_tem_previa_do_link_e_icone(ctx):
    cliente, arm, disp = ctx
    html = cliente.get("/").text
    assert '<meta property="og:image" content="https://banco-de-horas-plum.vercel.app/cartao.png">' in html
    assert '<meta property="og:title" content="Banco de horas real">' in html
    assert '<link rel="icon" href="icone.svg" type="image/svg+xml">' in html
    assert 'href="data:,"' not in html
    for caminho in ("/cartao.png", "/icone.svg", "/icone-180.png"):
        assert cliente.get(caminho).status_code == 200, caminho


def test_conta_bloqueada_nao_entra_nem_gasta_tentativa(ctx):
    cliente, arm, disp = ctx
    u = ativo(arm)
    arm.definir_situacao(u.id, "bloqueado")
    for senha in ("certa", "outra"):
        r = entrar(cliente, "ana", senha)
        assert r.status_code == 403 and r.json() == {"erro": web.BLOQUEADA}
        assert "sessao" not in r.cookies
    assert arm.tentativas == [] and disp.chamadas == []


def test_conta_bloqueada_perde_o_acesso_aos_dados(ctx):
    cliente, arm, disp = ctx
    u = ativo(arm)
    entrar(cliente)
    arm.definir_situacao(u.id, "bloqueado")
    r = cliente.get("/api/dados")
    assert r.status_code == 403 and r.json() == {"erro": web.BLOQUEADA}
    assert 'sessao=""' in r.headers["set-cookie"]


def test_conta_bloqueada_fica_fora_do_lote(ctx):
    cliente, arm, disp = ctx
    u = ativo(arm)
    arm.definir_situacao(u.id, "bloqueado")
    assert cliente.get("/api/cron", headers={"Authorization": "Bearer cron-teste"}).json()["usuarios"] == 0


def test_disparar_lote_direto(ctx):
    cliente, arm, disp = ctx
    assert web.disparar_lote(arm, disp) == {"ok": True, "usuarios": 0, "partes": 0}
    ativo(arm)
    assert web.disparar_lote(arm, disp) == {"ok": True, "usuarios": 1, "partes": 1}
    disp.falhar = True
    assert web.disparar_lote(arm, disp) == {
        "ok": False, "erro": "o coletor não iniciou em 1 de 1 partes (parte 1: RuntimeError)"}


def test_avisar_por_email(ctx, monkeypatch):
    enviados = []
    monkeypatch.setattr(web.alerta, "enviar", lambda p, chave, destino: enviados.append(p) or "id")
    assert web.avisar_por_email([]) == "não precisou"
    assert web.avisar_por_email(["x"]) == "sem configuração"
    monkeypatch.setenv("RESEND_API_KEY", "re_teste")
    monkeypatch.setenv("ALERTA_EMAIL", "eu@exemplo.com")
    assert web.avisar_por_email(["x"]) == "enviado" and enviados == [["x"]]


def test_encerrar_abandonadas_conta_as_encerradas(ctx):
    cliente, arm, disp = ctx
    r = entrar(cliente, "nova", "x")
    arm.coletas[r.json()["coleta_id"]].inicio -= timedelta(minutes=20)
    assert web.encerrar_abandonadas(arm) == 1
    assert web.encerrar_abandonadas(arm) == 0
