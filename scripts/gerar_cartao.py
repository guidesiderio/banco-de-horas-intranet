"""Gera dashboard/cartao.png (prévia do link) e dashboard/icone-180.png (tela inicial do celular).

Uso: .venv/Scripts/python scripts/gerar_cartao.py
As origens são scripts/cartao.html e dashboard/icone.svg.
"""
from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parent.parent
DASHBOARD = RAIZ / "dashboard"


def main() -> None:
    with sync_playwright() as p:
        nav = p.chromium.launch()
        pag = nav.new_page(viewport={"width": 1200, "height": 630})
        pag.goto((RAIZ / "scripts" / "cartao.html").as_uri())
        pag.evaluate("document.fonts.ready.then(() => true)")
        pag.screenshot(path=str(DASHBOARD / "cartao.png"))
        pag.set_viewport_size({"width": 180, "height": 180})
        pag.goto((DASHBOARD / "icone.svg").as_uri())
        pag.screenshot(path=str(DASHBOARD / "icone-180.png"))
        nav.close()
    for nome in ("cartao.png", "icone-180.png"):
        print(nome, (DASHBOARD / nome).stat().st_size // 1024, "kB")


if __name__ == "__main__":
    main()
