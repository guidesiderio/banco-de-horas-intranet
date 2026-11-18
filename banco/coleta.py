"""Login na intranet e coleta mês a mês da tela "Registro Frequência"."""
from __future__ import annotations

import os
import re
from collections.abc import Callable

from . import config, tempo
from .armazenamento import ArquivosMeses, RepositorioMeses
from .parser import ler_pagina, normalizar

MESES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]

CAMPO_TEXTO = ("input:visible:not([type=password]):not([type=hidden]):not([type=submit])"
               ":not([type=button]):not([type=checkbox]):not([type=radio]):not([type=image])")

ESPERA_LOGIN_MS = 20000
ESPERA_AJAX_MS = 10000
ESPERA_MENU_MS = 10000
ESPERA_MES_MS = 15000
ESPERA_POS_RESPOSTA_MS = 2000
URL_BUSCA = "DynMostraRegistroFrequencia-submit"  # POST que o botão "Buscar" faz
USUARIO_LOCAL = 0  # o modo local guarda um único usuário em dados/


class ErroColeta(Exception):
    def __init__(self, etapa: str, mensagem: str):
        super().__init__(f"{etapa}: {mensagem}")
        self.etapa, self.mensagem = etapa, mensagem


class PeriodoIndisponivel(ErroColeta):
    """O ano ou o mês pedido não aparece nos <select> da tela de frequência."""

    def __init__(self, mensagem: str):
        super().__init__("periodo", mensagem)


class SenhaInvalida(ErroColeta):
    def __init__(self, mensagem: str = "a intranet recusou usuário ou senha"):
        super().__init__("login", mensagem)


def meses_entre(inicio: tuple[int, int], fim: tuple[int, int]) -> list[tuple[int, int]]:
    ano, mes = inicio
    saida = []
    while (ano, mes) <= fim:
        saida.append((ano, mes))
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return saida


def mes_atual_e_anterior() -> list[tuple[int, int]]:
    hoje = tempo.hoje()
    anterior = (hoje.year - 1, 12) if hoje.month == 1 else (hoje.year, hoje.month - 1)
    return [anterior, (hoje.year, hoje.month)]


def _depurar(page, nome: str) -> str:
    if not config.DEBUG_ATIVO:
        return ""
    config.DEBUG.mkdir(exist_ok=True)
    page.screenshot(path=str(config.DEBUG / f"{nome}.png"), full_page=True)
    (config.DEBUG / f"{nome}.html").write_text(page.content(), "utf-8")
    return f" Veja debug/{nome}.png e debug/{nome}.html"


def _login(page, cfg: config.Config, usuario: str, senha: str) -> None:
    page.goto(cfg.login_url, wait_until="networkidle")
    campo_senha = page.locator("input[type=password]:visible").first
    if campo_senha.count() == 0:
        return  # já autenticado
    page.locator(CAMPO_TEXTO).first.fill(usuario)
    campo_senha.fill(senha)
    campo_senha.press("Enter")
    try:
        page.locator("input[type=password]:visible").first.wait_for(state="detached", timeout=ESPERA_LOGIN_MS)
    except Exception:
        pass
    page.wait_for_load_state("networkidle")
    if page.locator("input[type=password]:visible").count() > 0:
        _depurar(page, "login")
        raise SenhaInvalida()


def _abrir_frequencia(page, cfg: config.Config) -> None:
    if cfg.frequencia_url:
        page.goto(cfg.frequencia_url, wait_until="networkidle")
        return
    link = page.get_by_role("link", name=re.compile(r"frequ[eê]ncia", re.I)).first
    # O menu às vezes não está na página logo depois do login (lote de 27/10, 28/10, 17/11 e
    # 18/11/2026): espera o link e, se não vier, recarrega a página inicial uma vez
    for tentativa in range(2):
        try:
            link.wait_for(state="attached", timeout=ESPERA_MENU_MS)
            break
        except Exception:  # noqa: BLE001
            if tentativa == 0:
                page.goto(cfg.login_url, wait_until="networkidle")
    else:
        titulo = page.title() or "sem título"
        raise ErroColeta("frequencia", f"não achei o link de Frequência na página '{titulo}'; "
                         "defina INTRANET_FREQUENCIA_URL." + _depurar(page, "menu"))
    link.click()
    page.wait_for_load_state("networkidle")


def _opcoes(select) -> list[tuple[str, str]]:
    return select.evaluate("s => Array.from(s.options).map(o => [o.value, o.text])")


def _selects(page):
    sel_ano = sel_mes = None
    for s in page.locator("select:visible").all():
        textos = [normalizar(t) for _, t in _opcoes(s)]
        if any(re.fullmatch(r"\d{4}", t) for t in textos):
            sel_ano = s
        elif any(t in MESES for t in textos):
            sel_mes = s
    if not (sel_ano and sel_mes):
        raise ErroColeta("periodo", "não achei os campos de ano e mês." + _depurar(page, "periodo"))
    return sel_ano, sel_mes


def _trocar_ano(page, sel_ano, valor: str) -> None:
    """Escolhe o ano e espera a lista de meses daquele ano, que a intranet recarrega por AJAX.

    Ler a lista logo depois de trocar o ano devolve os meses do ano anterior.
    """
    try:
        with page.expect_response(lambda r: r.request.resource_type in ("xhr", "fetch"),
                                  timeout=ESPERA_AJAX_MS):
            sel_ano.select_option(value=valor)
    except Exception:  # noqa: BLE001  sem AJAX: a lista já é a do ano escolhido
        return
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(300)  # a resposta chega antes de o script trocar as opções


def meses_disponiveis(page) -> list[tuple[int, int]]:
    """Todos os (ano, mês) oferecidos nos <select>, até o mês atual."""
    sel_ano, sel_mes = _selects(page)
    hoje = tempo.hoje()
    limite = (hoje.year, hoje.month)
    saida = set()
    for valor, texto in _opcoes(sel_ano):
        if not re.fullmatch(r"\d{4}", texto.strip()):
            continue
        ano = int(texto.strip())
        _trocar_ano(page, sel_ano, valor)
        for _, nome in _opcoes(sel_mes):
            nome = normalizar(nome)
            if nome in MESES and (ano, MESES.index(nome) + 1) <= limite:
                saida.add((ano, MESES.index(nome) + 1))
    return sorted(saida)


def _selecionar_periodo(page, ano: int, mes: int) -> None:
    sel_ano, sel_mes = _selects(page)
    valor_ano = next((v for v, t in _opcoes(sel_ano) if t.strip() == str(ano)), None)
    if valor_ano is None:
        raise PeriodoIndisponivel(f"o ano {ano} não aparece na lista." + _depurar(page, "periodo"))
    _trocar_ano(page, sel_ano, valor_ano)
    valor_mes = None
    for tentativa in range(40):
        valor_mes = next((v for v, t in _opcoes(sel_mes) if normalizar(t) == MESES[mes - 1]), None)
        if valor_mes is not None:
            break
        if tentativa == 20:
            sel_ano.select_option(value=valor_ano)
        page.wait_for_timeout(250)
    if valor_mes is None:
        raise PeriodoIndisponivel(f"o mês {mes}/{ano} não aparece na lista." + _depurar(page, "periodo"))
    sel_mes.select_option(value=valor_mes)
    botao = page.locator(
        "button:has-text('Buscar'), input[type=submit][value*='Buscar' i], "
        "input[type=button][value*='Buscar' i], a:has-text('Buscar')"
    ).first
    # "Buscar" envia o período por AJAX e escreve a resposta em #divList. Mês sem registro
    # volta sem "Registro Mensal"; com a resposta em mãos, basta uma espera curta
    espera = ESPERA_MES_MS
    try:
        with page.expect_response(lambda r: URL_BUSCA in r.url, timeout=ESPERA_MES_MS):
            botao.click()
        espera = ESPERA_POS_RESPOSTA_MS
    except Exception:  # noqa: BLE001  sem a resposta esperada: vale a espera longa
        pass
    page.wait_for_load_state("networkidle")
    try:
        page.get_by_text(re.compile(rf"Registro Mensal\s*-\s*0?{mes}\s*/\s*{ano}")).first.wait_for(timeout=espera)
    except Exception:
        raise ErroColeta("mes", f"a página não mostrou 'Registro Mensal - {mes}/{ano}'."
                         + _depurar(page, f"mes-{ano}-{mes:02d}")) from None


def antes_do_estagio(pagina: dict) -> bool:
    """Mês que a intranet oferece, mas sem meta e sem batidas (antes do início do estágio)."""
    return not pagina["resumo"].get("meta_mensal") and not any(d.get("batidas") for d in pagina["dias"])


def _escolher_meses(page, repo: RepositorioMeses, usuario_id: int, modo: str,
                    cfg: config.Config) -> list[tuple[int, int]]:
    if modo == "historico":
        return meses_disponiveis(page)
    recentes = mes_atual_e_anterior()
    if modo == "recentes":
        return recentes
    hoje = tempo.hoje()
    todos = meses_entre(cfg.inicio, (hoje.year, hoje.month))
    if modo == "tudo":
        return todos
    if modo == "pendentes":
        # Mês atual e anterior sempre são recoletados (justificativas podem mudar)
        return [m for m in todos if m in recentes or not repo.tem_mes(usuario_id, *m)]
    raise ValueError(f"modo de coleta desconhecido: {modo}")


def coletar_intranet(usuario: str, senha: str, repo: RepositorioMeses, usuario_id: int, modo: str,
                     cfg: config.Config,
                     ao_progredir: Callable[[int, int, int, int], None] | None = None,
                     ao_logar: Callable[[], None] | None = None) -> list[tuple[int, int]]:
    from playwright.sync_api import sync_playwright

    if not cfg.login_url:
        raise ErroColeta("configuracao", "defina INTRANET_LOGIN_URL")
    coletados = []
    with sync_playwright() as p:
        navegador = p.chromium.launch(headless=not cfg.mostrar_navegador,
                                      executable_path=os.getenv("CHROMIUM_PATH") or None)
        try:
            page = navegador.new_page()
            _login(page, cfg, usuario, senha)
            if ao_logar:
                ao_logar()
            _abrir_frequencia(page, cfg)
            pendentes = _escolher_meses(page, repo, usuario_id, modo, cfg)
            hoje = tempo.hoje()
            for i, (ano, mes) in enumerate(pendentes, 1):
                if ao_progredir:
                    ao_progredir(i, len(pendentes), ano, mes)
                try:
                    _selecionar_periodo(page, ano, mes)
                except PeriodoIndisponivel:
                    # No dia 1, de madrugada, a intranet ainda não oferece o mês que começou
                    # (lote de 01/11/2026); o mês entra na lista no decorrer do dia
                    if (ano, mes) == (hoje.year, hoje.month):
                        continue
                    raise
                except ErroColeta as e:
                    # A intranet oferece o ano inteiro, inclusive os meses antes do estágio,
                    # que não têm "Registro Mensal". Só esses, do começo da lista, são pulados.
                    if modo == "historico" and not coletados and e.etapa == "mes":
                        continue
                    raise
                html = page.content()
                pagina = ler_pagina(html)
                pagina["ano"], pagina["mes"] = ano, mes
                if not pagina["dias"] and not pagina["resumo"]:
                    _depurar(page, f"vazio-{ano}-{mes:02d}")
                    continue
                if modo == "historico" and not coletados and antes_do_estagio(pagina):
                    continue
                repo.salvar_mes(usuario_id, pagina, html)
                coletados.append((ano, mes))
        finally:
            navegador.close()
    return coletados


def coletar(tudo: bool = False) -> list[tuple[int, int]]:
    """Coleta local: um usuário, credenciais do cofre do sistema ou do .env."""
    usuario, senha = config.credenciais()
    try:
        return coletar_intranet(
            usuario, senha, ArquivosMeses(config.DADOS), USUARIO_LOCAL,
            "tudo" if tudo else "pendentes", config.carregar(),
            ao_progredir=lambda i, n, ano, mes: print(f"Coletando {mes:02d}/{ano} ({i} de {n})...", flush=True),
        )
    except ErroColeta as e:
        raise SystemExit(f"Coleta falhou em {e}") from None


def importar(caminhos: list[str]) -> None:
    """Lê páginas salvas manualmente (Ctrl+S no navegador)."""
    from pathlib import Path

    repo = ArquivosMeses(config.DADOS)
    for caminho in caminhos:
        html = Path(caminho).read_text("utf-8", errors="replace")
        pagina = ler_pagina(html)
        if not pagina["ano"]:
            print(f"{caminho}: não achei 'Registro Mensal - M/AAAA', ignorado")
            continue
        repo.salvar_mes(USUARIO_LOCAL, pagina, html)
        print(f"{caminho}: {pagina['mes']:02d}/{pagina['ano']} com {len(pagina['dias'])} dias")


def carregar_meses() -> list[dict]:
    return ArquivosMeses(config.DADOS).meses(USUARIO_LOCAL)
