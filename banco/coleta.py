"""Login na intranet e coleta mês a mês da tela "Registro Frequência"."""
from __future__ import annotations

import json
import os
import re
from datetime import date

from . import config
from .parser import ler_pagina, normalizar

MESES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]

CAMPO_TEXTO = ("input:visible:not([type=password]):not([type=hidden]):not([type=submit])"
               ":not([type=button]):not([type=checkbox]):not([type=radio]):not([type=image])")


def meses_entre(inicio: tuple[int, int], fim: tuple[int, int]) -> list[tuple[int, int]]:
    ano, mes = inicio
    saida = []
    while (ano, mes) <= fim:
        saida.append((ano, mes))
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return saida


def arquivo_mes(ano: int, mes: int):
    return config.DADOS / "meses" / f"{ano}-{mes:02d}.json"


def salvar_mes(pagina: dict, html: str) -> None:
    ano, mes = pagina["ano"], pagina["mes"]
    (config.DADOS / "meses").mkdir(parents=True, exist_ok=True)
    (config.DADOS / "html").mkdir(parents=True, exist_ok=True)
    arquivo_mes(ano, mes).write_text(json.dumps(pagina, ensure_ascii=False, indent=1), "utf-8")
    (config.DADOS / "html" / f"{ano}-{mes:02d}.html").write_text(html, "utf-8")


def _depurar(page, nome: str) -> str:
    config.DEBUG.mkdir(exist_ok=True)
    page.screenshot(path=str(config.DEBUG / f"{nome}.png"), full_page=True)
    (config.DEBUG / f"{nome}.html").write_text(page.content(), "utf-8")
    return f"Veja debug/{nome}.png e debug/{nome}.html"


def _login(page, cfg: config.Config) -> None:
    usuario, senha = config.credenciais()
    page.goto(cfg.login_url, wait_until="networkidle")
    campo_senha = page.locator("input[type=password]:visible").first
    if campo_senha.count() == 0:
        return  # já autenticado
    page.locator(CAMPO_TEXTO).first.fill(usuario)
    campo_senha.fill(senha)
    campo_senha.press("Enter")
    try:
        page.locator("input[type=password]:visible").first.wait_for(state="detached", timeout=20000)
    except Exception:
        pass
    page.wait_for_load_state("networkidle")
    if page.locator("input[type=password]:visible").count() > 0:
        raise SystemExit("Login não foi concluído (usuário/senha ou captcha?). " + _depurar(page, "login"))


def _abrir_frequencia(page, cfg: config.Config) -> None:
    if cfg.frequencia_url:
        page.goto(cfg.frequencia_url, wait_until="networkidle")
        return
    link = page.get_by_role("link", name=re.compile(r"frequ[eê]ncia", re.I)).first
    if link.count() == 0:
        raise SystemExit("Não achei o link de Frequência. Defina INTRANET_FREQUENCIA_URL no .env. "
                         + _depurar(page, "menu"))
    link.click()
    page.wait_for_load_state("networkidle")


def _opcoes(select) -> list[tuple[str, str]]:
    return select.evaluate("s => Array.from(s.options).map(o => [o.value, o.text])")


def _selecionar_periodo(page, ano: int, mes: int) -> None:
    sel_ano = sel_mes = None
    for s in page.locator("select:visible").all():
        textos = [normalizar(t) for _, t in _opcoes(s)]
        if any(re.fullmatch(r"\d{4}", t) for t in textos):
            sel_ano = s
        elif any(t in MESES for t in textos):
            sel_mes = s
    if not (sel_ano and sel_mes):
        raise SystemExit("Não achei os campos de período (ano/mês). " + _depurar(page, "periodo"))
    valor_ano = next(v for v, t in _opcoes(sel_ano) if t.strip() == str(ano))
    sel_ano.select_option(value=valor_ano)
    # A lista de meses é recarregada por AJAX quando o ano muda
    valor_mes = None
    for tentativa in range(40):
        valor_mes = next((v for v, t in _opcoes(sel_mes) if normalizar(t) == MESES[mes - 1]), None)
        if valor_mes is not None:
            break
        if tentativa == 20:
            sel_ano.select_option(value=valor_ano)
        page.wait_for_timeout(250)
    if valor_mes is None:
        raise SystemExit(f"O mês {mes}/{ano} não aparece na lista de meses. " + _depurar(page, "periodo"))
    sel_mes.select_option(value=valor_mes)
    botao = page.locator(
        "button:has-text('Buscar'), input[type=submit][value*='Buscar' i], "
        "input[type=button][value*='Buscar' i], a:has-text('Buscar')"
    ).first
    botao.click()
    page.wait_for_load_state("networkidle")
    alvo = f"Registro Mensal - {mes}/{ano}"
    try:
        page.get_by_text(re.compile(rf"Registro Mensal\s*-\s*0?{mes}\s*/\s*{ano}")).first.wait_for(timeout=15000)
    except Exception:
        raise SystemExit(f"A página não mostrou '{alvo}'. " + _depurar(page, f"mes-{ano}-{mes:02d}"))


def coletar(tudo: bool = False) -> list[tuple[int, int]]:
    from playwright.sync_api import sync_playwright

    cfg = config.carregar()
    if not cfg.login_url:
        raise SystemExit("Defina INTRANET_LOGIN_URL no arquivo .env")
    hoje = date.today()
    atual = (hoje.year, hoje.month)
    anterior = (hoje.year - 1, 12) if hoje.month == 1 else (hoje.year, hoje.month - 1)
    pendentes = [
        (a, m) for a, m in meses_entre(cfg.inicio, atual)
        # Mês atual e anterior sempre são recoletados (justificativas podem mudar)
        if tudo or (a, m) in (atual, anterior) or not arquivo_mes(a, m).exists()
    ]
    coletados = []
    with sync_playwright() as p:
        caminho = os.getenv("CHROMIUM_PATH") or None
        navegador = p.chromium.launch(headless=not cfg.mostrar_navegador, executable_path=caminho)
        page = navegador.new_page()
        _login(page, cfg)
        _abrir_frequencia(page, cfg)
        for ano, mes in pendentes:
            print(f"Coletando {mes:02d}/{ano}...", flush=True)
            _selecionar_periodo(page, ano, mes)
            html = page.content()
            pagina = ler_pagina(html)
            pagina["ano"], pagina["mes"] = ano, mes
            if not pagina["dias"] and not pagina["resumo"]:
                print(f"  aviso: nada lido em {mes:02d}/{ano}. " + _depurar(page, f"vazio-{ano}-{mes:02d}"))
            salvar_mes(pagina, html)
            coletados.append((ano, mes))
        navegador.close()
    return coletados


def importar(caminhos: list[str]) -> None:
    """Lê páginas salvas manualmente (Ctrl+S no navegador)."""
    from pathlib import Path

    for caminho in caminhos:
        html = Path(caminho).read_text("utf-8", errors="replace")
        pagina = ler_pagina(html)
        if not pagina["ano"]:
            print(f"{caminho}: não achei 'Registro Mensal - M/AAAA', ignorado")
            continue
        salvar_mes(pagina, html)
        print(f"{caminho}: {pagina['mes']:02d}/{pagina['ano']} com {len(pagina['dias'])} dias")


def carregar_meses() -> list[dict]:
    pasta = config.DADOS / "meses"
    if not pasta.exists():
        return []
    return [json.loads(f.read_text("utf-8")) for f in sorted(pasta.glob("*.json"))]
