"""Tela do painel de controle no navegador, contra a API com armazenamento em memória."""
import socket
import threading
import time

import pytest

pytest.importorskip("playwright")
import uvicorn  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from banco import admin, cifra, web  # noqa: E402
from tests.memoria import DisparadorFalso, Memoria  # noqa: E402

SENHA = "senha-do-admin"


@pytest.fixture(scope="module")
def navegador():
    with sync_playwright() as p:
        nav = p.chromium.launch()
        yield nav
        nav.close()


@pytest.fixture
def site(monkeypatch):
    monkeypatch.setenv("CHAVE_CIFRA", cifra.gerar_chave())
    monkeypatch.setenv("CHAVE_SESSAO", "segredo-de-teste")
    monkeypatch.setenv("CADASTRO_ABERTO", "1")
    monkeypatch.setenv("CRON_SECRET", "cron-teste")
    monkeypatch.setenv("ADMIN_SENHA_HASH", admin.gerar_hash(SENHA))
    arm, disp = Memoria(), DisparadorFalso()
    web.app.dependency_overrides[web.armazenamento] = lambda: arm
    web.app.dependency_overrides[web.disparador] = lambda: disp
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(web.app, host="127.0.0.1", port=porta, log_level="warning"))
    t = threading.Thread(target=srv.run, daemon=True)
    t.start()
    while not srv.started:
        time.sleep(0.05)
    # "localhost", não 127.0.0.1: o Chromium só aceita cookie Secure em http no localhost
    yield f"http://localhost:{porta}", arm, disp
    srv.should_exit = True
    t.join(5)
    web.app.dependency_overrides.clear()


@pytest.fixture(params=[(1280, 900), (375, 740)], ids=["desktop", "celular"])
def pagina(navegador, request):
    largura, altura = request.param
    contexto = navegador.new_context(viewport={"width": largura, "height": altura})
    yield contexto.new_page()
    contexto.close()


def ativo(arm, nome="ana"):
    u = arm.criar_usuario(nome, cifra.cifrar("certa"))
    arm.confirmar_senha(u.id, u.senha_cifrada)
    arm.salvar_mes(u.id, {"ano": 2026, "mes": 9, "dias": [], "resumo": {"saldo_mes": 3600}}, "<html/>")
    return arm.usuario(u.id)


def entrar(pagina, base, senha=SENHA):
    pagina.goto(base + "/admin")
    pagina.locator("#formEntrada input[name=senha]").fill(senha)
    pagina.locator("#formEntrada button").click()


def linha_de(pagina, login):
    return pagina.locator("#tabelaUsuarios tbody tr", has_text=login)


def test_entrada_com_senha_errada_e_certa(site, pagina):
    base, arm, disp = site
    ativo(arm)
    entrar(pagina, base, "errada")
    expect(pagina.locator("#erroEntrada")).to_have_text("Senha incorreta.")
    expect(pagina.locator("#painel")).to_be_hidden()
    pagina.locator("#formEntrada input[name=senha]").fill(SENHA)
    pagina.locator("#formEntrada button").click()
    expect(linha_de(pagina, "ana")).to_be_visible()
    expect(pagina.locator("#situacao")).to_contain_text("ativo")
    expect(pagina.locator("#problemas")).to_contain_text("o lote não rodou")
    expect(pagina.locator("#tabelaAcoes")).to_contain_text("entrar")


def test_sem_rolagem_horizontal(site, pagina):
    base, arm, disp = site
    ativo(arm, "um.login.bem.comprido.da.intranet")
    entrar(pagina, base)
    expect(linha_de(pagina, "um.login")).to_be_visible()
    assert pagina.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_login_com_html_aparece_como_texto(site, pagina):
    base, arm, disp = site
    ativo(arm, '<img src=x onerror="window.invadido=1">')
    entrar(pagina, base)
    expect(linha_de(pagina, "<img src=x")).to_be_visible()
    assert pagina.evaluate("window.invadido") is None


def test_bloquear_com_segundo_clique_e_reativar(site, pagina):
    base, arm, disp = site
    u = ativo(arm)
    entrar(pagina, base)
    linha_de(pagina, "ana").click()
    expect(pagina.locator("#acoesTitulo")).to_contain_text("ana")
    bloquear = pagina.locator("#acoesUsuario [data-acao=bloquear]")
    bloquear.click()
    expect(bloquear).to_have_text("Confirmar bloqueio")
    assert arm.usuario(u.id).situacao == "ativo"
    bloquear.click()
    expect(linha_de(pagina, "ana")).to_contain_text("bloqueado")
    assert arm.usuario(u.id).situacao == "bloqueado"
    expect(bloquear).to_be_hidden()
    pagina.locator("#acoesUsuario [data-acao=reativar]").click()
    expect(linha_de(pagina, "ana")).to_contain_text("ativo")
    expect(pagina.locator("#tabelaAcoes")).to_contain_text("reativar")


def test_recoletar_acompanha_ate_o_fim(site, pagina):
    base, arm, disp = site
    u = ativo(arm)
    entrar(pagina, base)
    linha_de(pagina, "ana").click()
    pagina.locator("#acoesUsuario [data-acao=recentes]").click()
    expect(pagina.locator("#saidaUsuario")).to_contain_text("pendente")
    [(args, minutos)] = disp.chamadas
    assert args[0] == "--admin" and args[2:] == ["--modo", "recentes"]
    arm.atualizar_coleta(args[1], "concluida")
    expect(pagina.locator("#saidaUsuario")).to_contain_text("concluida", timeout=8000)


def test_acompanhamento_nao_escreve_na_saida_de_outro_usuario(site, pagina):
    base, arm, disp = site
    ativo(arm, "ana")
    ativo(arm, "bia")
    entrar(pagina, base)
    linha_de(pagina, "ana").click()
    pagina.locator("#acoesUsuario [data-acao=recentes]").click()
    expect(pagina.locator("#saidaUsuario")).to_contain_text("pendente")
    linha_de(pagina, "bia").click()
    expect(pagina.locator("#acoesTitulo")).to_contain_text("bia")
    [(args, _)] = disp.chamadas
    arm.atualizar_coleta(args[1], "concluida")
    # Mais que os 3 s entre consultas do acompanhamento
    pagina.wait_for_timeout(4000)
    expect(pagina.locator("#saidaUsuario")).to_have_text("")


def test_excluir_so_com_o_login_digitado(site, pagina):
    base, arm, disp = site
    u = ativo(arm)
    entrar(pagina, base)
    linha_de(pagina, "ana").click()
    # O formulário só aparece depois do clique em Excluir
    expect(pagina.locator("#formExcluir")).to_be_hidden()
    pagina.locator("#acoesUsuario [data-acao=excluir]").click()
    expect(pagina.locator("#formExcluir")).to_be_visible()
    botao = pagina.locator("#formExcluir button")
    expect(botao).to_be_disabled()
    pagina.locator("#formExcluir input[name=login]").fill("an")
    expect(botao).to_be_disabled()
    pagina.locator("#formExcluir input[name=login]").fill("ana")
    expect(botao).to_be_enabled()
    botao.click()
    expect(linha_de(pagina, "ana")).to_have_count(0)
    expect(pagina.locator("#acoesUsuario")).to_be_hidden()
    assert arm.usuario(u.id) is None


def test_usuario_excluido_em_outra_aba_fecha_as_acoes(site, pagina):
    base, arm, disp = site
    u = ativo(arm)
    entrar(pagina, base)
    linha_de(pagina, "ana").click()
    arm.apagar_usuario(u.id)
    pagina.locator("#acoesUsuario [data-acao=zerar]").click()
    pagina.locator("#acoesUsuario [data-acao=zerar]").click()
    expect(pagina.locator("#saidaUsuario")).to_contain_text("Usuário não encontrado.")
    pagina.locator("#comandos [data-comando=conferir]").click()
    expect(pagina.locator("#acoesUsuario")).to_be_hidden()


def test_comando_mostra_a_resposta(site, pagina):
    base, arm, disp = site
    entrar(pagina, base)
    pagina.locator("#comandos [data-comando=conferir]").click()
    expect(pagina.locator("#saidaComandos")).to_contain_text("o lote não rodou nas últimas 20 horas")
    lote = pagina.locator("#comandos [data-comando=lote]")
    lote.click()
    expect(lote).to_have_text("Confirmar disparo do lote")
    lote.click()
    expect(pagina.locator("#saidaComandos")).to_contain_text('"usuarios": 0')


def test_sessao_expirada_volta_para_a_entrada(site, pagina):
    base, arm, disp = site
    ativo(arm)
    entrar(pagina, base)
    expect(linha_de(pagina, "ana")).to_be_visible()
    pagina.context.clear_cookies()
    pagina.locator("#comandos [data-comando=conferir]").click()
    expect(pagina.locator("#telaEntrada")).to_be_visible()
    expect(pagina.locator("#erroEntrada")).to_have_text("Sessão encerrada. Entre de novo.")
    expect(pagina.locator("#painel")).to_be_hidden()


def test_filtro_de_coletas(site, pagina):
    base, arm, disp = site
    u = ativo(arm)
    arm.criar_coleta(u.id, "entrada")
    arm.criar_coleta(None, "cron")
    entrar(pagina, base)
    expect(pagina.locator("#tabelaColetas tbody tr")).to_have_count(2)
    pagina.locator("#filtroTipo").select_option("entrada")
    expect(pagina.locator("#tabelaColetas tbody tr")).to_have_count(1)


def test_ver_painel_do_usuario(site, pagina):
    base, arm, disp = site
    u = ativo(arm)
    entrar(pagina, base)
    expect(linha_de(pagina, "ana")).to_be_visible()
    pagina.goto(f"{base}/?ver={u.id}")
    expect(pagina.locator("#faixaAdmin")).to_be_visible()
    expect(pagina.locator("#faixaAdminTexto")).to_have_text("Visão do administrador: ana")
    expect(pagina.locator("#conta")).to_be_hidden()
    expect(pagina.locator("#rodapeConta")).to_be_hidden()
    expect(pagina.locator("#telaEntrada")).to_be_hidden()


def test_ver_painel_sem_sessao_de_admin(site, pagina):
    base, arm, disp = site
    u = ativo(arm)
    pagina.goto(f"{base}/?ver={u.id}")
    expect(pagina.locator("#avisoTexto")).to_contain_text("Sessão de administrador expirada. Entre de novo em /admin.")
    expect(pagina.locator("#telaEntrada")).to_be_hidden()
    expect(pagina.locator("#faixaAdmin")).to_be_hidden()


def test_painel_normal_nao_mostra_a_faixa_do_admin(site, pagina):
    base, arm, disp = site
    ativo(arm)
    pagina.goto(base + "/")
    pagina.locator("#formEntrada input[name=usuario]").fill("ana")
    pagina.locator("#formEntrada input[name=senha]").fill("certa")
    pagina.locator("#formEntrada button[type=submit]").click()
    expect(pagina.locator("#conta")).to_be_visible()
    expect(pagina.locator("#faixaAdmin")).to_be_hidden()
