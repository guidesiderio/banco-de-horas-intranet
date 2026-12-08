"""Tela inicial e modo de exemplo no navegador, contra a API com armazenamento em memória."""
import re
import socket
import threading
import time

import pytest

pytest.importorskip("playwright")
import uvicorn  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from banco import cifra, web  # noqa: E402
from tests.memoria import DisparadorFalso, Memoria  # noqa: E402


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
    # "localhost", não 127.0.0.1: o Chromium só aceita o cookie Secure da sessão em http no localhost
    yield f"http://localhost:{porta}", arm, disp
    srv.should_exit = True
    t.join(5)
    web.app.dependency_overrides.clear()


@pytest.fixture
def pagina(navegador):
    contexto = navegador.new_context(viewport={"width": 375, "height": 740})
    yield contexto.new_page()
    contexto.close()


def test_sem_sessao_mostra_a_tela_inicial_e_esconde_o_painel(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/")
    expect(pagina.locator("#abertura")).to_be_visible()
    expect(pagina.locator("#abertura h1")).to_have_text("A intranet conta no máximo 5h por dia. Este painel soma o resto.")
    expect(pagina.locator("#comoFunciona")).to_be_visible()
    expect(pagina.locator("#formEntrada")).to_be_visible()
    expect(pagina.get_by_text("Projeto independente, sem vínculo oficial com o TJ-PI.")).to_be_visible()
    expect(pagina.locator("#saldoNumero")).to_be_hidden()


def test_botao_entrar_leva_ao_formulario(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/")
    pagina.click("#irEntrar")
    expect(pagina.locator("#formEntrada input[name=usuario]")).to_be_focused()
    expect(pagina.locator("#formEntrada")).to_be_in_viewport()


def test_coleta_em_andamento_esconde_a_apresentacao(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/")
    expect(pagina.locator("#abertura")).to_be_visible()
    pagina.fill("#formEntrada input[name=usuario]", "nova")
    pagina.fill("#formEntrada input[name=senha]", "certa")
    pagina.click("#formEntrada button[type=submit]")
    # O DisparadorFalso não roda o worker: a coleta fica pendente e a tela segue acompanhando
    expect(pagina.locator("#painelColeta")).to_be_visible()
    expect(pagina.locator("#abertura")).to_be_hidden()
    expect(pagina.locator("#comoFunciona")).to_be_hidden()
    expect(pagina.locator("#formEntrada")).to_be_hidden()


def ativo_com_meses(arm, nome="ana", senha="certa", meses=range(3, 10)):
    u = arm.criar_usuario(nome, cifra.cifrar(senha))
    arm.confirmar_senha(u.id, u.senha_cifrada)
    for m in meses:
        arm.salvar_mes(u.id, {"ano": 2026, "mes": m, "dias": [], "resumo": {"saldo_mes": 0}}, "<html/>")


def test_exemplo_abre_com_dados_ficticios(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/")
    pagina.click("#verExemplo")
    expect(pagina).to_have_url(base + "/#exemplo")
    expect(pagina.locator("#faixaExemplo")).to_be_visible()
    expect(pagina.locator("#saldoNumero")).to_have_text("+10:13:00")
    expect(pagina.locator("#carimboLeitura")).to_have_text("Leitura: exemplo")
    expect(pagina.locator("#conta")).to_be_hidden()
    expect(pagina.locator("#rodapeConta")).to_be_hidden()
    expect(pagina.locator("#abertura")).to_be_hidden()


def test_voltar_sai_do_exemplo(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/")
    pagina.click("#verExemplo")
    expect(pagina.locator("#faixaExemplo")).to_be_visible()
    pagina.go_back()
    expect(pagina.locator("#abertura")).to_be_visible()
    expect(pagina.locator("#faixaExemplo")).to_be_hidden()
    expect(pagina.locator("#saldoNumero")).to_be_hidden()


def test_endereco_do_exemplo_abre_direto(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/#exemplo")
    expect(pagina.locator("#faixaExemplo")).to_be_visible()
    expect(pagina.locator("#saldoNumero")).to_have_text("+10:13:00")


def test_entrar_com_a_minha_conta_leva_ao_formulario(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/#exemplo")
    pagina.click("#sairExemplo")
    expect(pagina.locator("#formEntrada")).to_be_visible()
    expect(pagina.locator("#formEntrada")).to_be_in_viewport()
    expect(pagina.locator("#faixaExemplo")).to_be_hidden()
    expect(pagina).to_have_url(base + "/")


def test_falha_ao_carregar_o_exemplo_mantem_a_tela_inicial(site, pagina):
    base, arm, disp = site
    pagina.route("**/exemplo.json", lambda rota: rota.abort())
    pagina.goto(base + "/")
    pagina.click("#verExemplo")
    expect(pagina.locator("#avisoTexto")).to_contain_text("Não consegui abrir o exemplo")
    expect(pagina.locator("#abertura")).to_be_visible()
    expect(pagina.locator("#faixaExemplo")).to_be_hidden()
    expect(pagina).to_have_url(base + "/")


def test_quem_tem_sessao_volta_ao_proprio_painel_no_ultimo_mes(site, pagina):
    base, arm, disp = site
    ativo_com_meses(arm)  # março a setembro: 7 meses, um a mais que o exemplo
    pagina.goto(base + "/")
    pagina.fill("#formEntrada input[name=usuario]", "ana")
    pagina.fill("#formEntrada input[name=senha]", "certa")
    pagina.click("#formEntrada button[type=submit]")
    expect(pagina.locator("#conta")).to_be_visible()
    pagina.goto(base + "/#exemplo")
    pagina.reload()
    expect(pagina.locator("#faixaExemplo")).to_be_visible()
    expect(pagina.locator("#conta")).to_be_hidden()
    expect(pagina.locator("#tituloDias")).to_have_text("Dia a dia, agosto de 2026")
    pagina.click("#sairExemplo")
    expect(pagina.locator("#conta")).to_be_visible()
    # Sem voltar o seletor ao último mês, o índice 5 do exemplo mostraria agosto de novo
    expect(pagina.locator("#tituloDias")).to_have_text("Dia a dia, setembro de 2026")


def test_exemplo_fica_indisponivel_durante_a_espera_do_409(site, pagina):
    base, arm, disp = site
    # Outra conferência em andamento para o mesmo usuário, com outra senha: a entrada recebe 409 e espera
    u = arm.criar_usuario("nova", cifra.cifrar("outra"))
    arm.criar_coleta(u.id, "entrada")
    pagina.goto(base + "/")
    pagina.fill("#formEntrada input[name=usuario]", "nova")
    pagina.fill("#formEntrada input[name=senha]", "certa")
    pagina.click("#formEntrada button[type=submit]")
    expect(pagina.locator("#erroEntrada")).to_contain_text("Já existe uma conferência em andamento")
    expect(pagina.locator("#verExemplo")).to_be_hidden()


def test_historico_nao_tira_a_tela_da_coleta_durante_a_entrada(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/")
    pagina.click("#verExemplo")
    expect(pagina.locator("#faixaExemplo")).to_be_visible()
    pagina.go_back()
    expect(pagina.locator("#abertura")).to_be_visible()
    pagina.fill("#formEntrada input[name=usuario]", "nova")
    pagina.fill("#formEntrada input[name=senha]", "certa")
    pagina.click("#formEntrada button[type=submit]")
    expect(pagina.locator("#painelColeta")).to_be_visible()
    pagina.go_forward()
    expect(pagina).to_have_url(base + "/")
    expect(pagina.locator("#faixaExemplo")).to_be_hidden()
    expect(pagina.locator("#painelColeta")).to_be_visible()
    pagina.go_back()
    expect(pagina.locator("#painelColeta")).to_be_visible()
    expect(pagina.locator("#formEntrada")).to_be_hidden()


def test_mostrar_senha_alterna_o_campo(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/")
    senha = pagina.locator("#formEntrada input[name=senha]")
    expect(senha).to_have_attribute("type", "password")
    pagina.click("#mostrarSenha")
    expect(senha).to_have_attribute("type", "text")
    expect(pagina.locator("#mostrarSenha")).to_have_attribute("aria-pressed", "true")
    pagina.click("#mostrarSenha")
    expect(senha).to_have_attribute("type", "password")


def test_relatorio_e_planilha_so_aparecem_no_painel(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/")
    expect(pagina.locator("#abertura")).to_be_visible()
    expect(pagina.locator("#ferramentas")).to_be_hidden()
    pagina.click("#verExemplo")
    expect(pagina.locator("#ferramentas")).to_be_visible()
    with pagina.expect_download() as baixado:
        pagina.click("#baixarCsv")
    arquivo = baixado.value
    assert arquivo.suggested_filename == "banco-de-horas-2026-03-a-2026-08.csv"
    texto = open(arquivo.path(), encoding="utf-8-sig").read()
    linhas = texto.splitlines()
    assert linhas[0] == "data;dia_semana;batidas;intranet;bruto;acima_de_5h;sem_saida;observacao"
    # Um dia sem saída do exemplo (22/07/26) sai marcado na planilha
    assert any(l.startswith("2026-07-22;") and ";sim;" in l for l in linhas)


def test_relatorio_pdf_baixa_uma_pagina_sem_abrir_a_impressao(site, pagina):
    base, arm, disp = site
    pagina.goto(base + "/#exemplo")
    expect(pagina.locator("#faixaExemplo")).to_be_visible()
    pagina.evaluate("() => { window.print = () => { window.imprimiu = true } }")
    with pagina.expect_download() as baixado:
        pagina.click("#baixarPdf")
    arquivo = baixado.value
    assert arquivo.suggested_filename == "retrospectiva-banco-de-horas-2026-03-a-2026-08.pdf"
    conteudo = open(arquivo.path(), "rb").read()
    assert conteudo.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page[^s]", conteudo)) == 1
    assert not pagina.evaluate("window.imprimiu === true")
    expect(pagina.locator("#baixarPdf")).to_be_enabled()
    expect(pagina.locator("#baixarPdf")).to_have_text("Relatório PDF")


def test_entrar_com_a_pagina_rolada_abre_o_painel_no_topo(site, pagina):
    base, arm, disp = site
    ativo_com_meses(arm)
    pagina.goto(base + "/")
    pagina.fill("#formEntrada input[name=usuario]", "ana")
    pagina.fill("#formEntrada input[name=senha]", "certa")
    pagina.evaluate("scrollTo(0, document.body.scrollHeight)")
    assert pagina.evaluate("scrollY") > 300
    pagina.click("#formEntrada button[type=submit]")
    expect(pagina.locator("#conta")).to_be_visible()
    assert pagina.evaluate("scrollY") == 0
