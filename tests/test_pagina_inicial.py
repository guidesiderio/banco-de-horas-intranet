"""Tela inicial e modo de exemplo no navegador, contra a API com armazenamento em memória."""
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
