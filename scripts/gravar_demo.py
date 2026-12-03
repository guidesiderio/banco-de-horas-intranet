"""Grava docs/imagens/demo.webp (animado): página inicial, painel de exemplo e a retrospectiva em PDF.

Uso: .venv/Scripts/python scripts/gravar_demo.py
Sobe o scripts/dev_web.py, grava a navegação com o Playwright e converte o vídeo com o ffmpeg.
A página do PDF é desenhada com o pdftoppm (Poppler). Os dois precisam estar no PATH.
"""
from __future__ import annotations

import base64
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parent.parent
SAIDA = RAIZ / "docs" / "imagens" / "demo.webp"
URL = "http://localhost:8000"
TELA = {"width": 1280, "height": 800}

# Seta desenhada na página, porque o vídeo do Playwright não mostra o ponteiro
CURSOR = """
addEventListener("DOMContentLoaded", () => {
  const c = document.createElement("div");
  c.innerHTML = '<svg width="22" height="22" viewBox="0 0 22 22"><path d="M3 2l15 9-6.5 1.5L8.5 19z" fill="#23211c" stroke="#fffdf5" stroke-width="1.5" stroke-linejoin="round"/></svg>';
  c.style.cssText = "position:fixed;left:-40px;top:-40px;z-index:2147483647;pointer-events:none;transition:transform .12s";
  document.documentElement.appendChild(c);
  addEventListener("mousemove", e => { c.style.left = e.clientX - 3 + "px"; c.style.top = e.clientY - 2 + "px"; });
  addEventListener("mousedown", () => c.style.transform = "scale(.82)");
  addEventListener("mouseup", () => c.style.transform = "");
});
"""


def esperar_servidor() -> None:
    for _ in range(60):
        try:
            urllib.request.urlopen(URL, timeout=1)
            return
        except OSError:
            time.sleep(0.5)
    sys.exit("o servidor de desenvolvimento não respondeu")


def apontar(pag, seletor: str, clicar: bool = True) -> None:
    caixa = pag.locator(seletor).bounding_box()
    pag.mouse.move(caixa["x"] + caixa["width"] / 2, caixa["y"] + caixa["height"] / 2, steps=25)
    pag.wait_for_timeout(350)
    if clicar:
        pag.mouse.down(); pag.wait_for_timeout(120); pag.mouse.up()


def rolar(pag, ate: int, passos: int = 40) -> None:
    inicio = pag.evaluate("scrollY")
    for i in range(1, passos + 1):
        t = i / passos
        suave = t * t * (3 - 2 * t)
        pag.evaluate(f"scrollTo(0, {inicio + (ate - inicio) * suave})")
        pag.wait_for_timeout(25)


def gravar(pasta: Path) -> tuple[Path, float]:
    with sync_playwright() as p:
        nav = p.chromium.launch()
        ctx = nav.new_context(viewport=TELA, record_video_dir=str(pasta), record_video_size=TELA,
                              accept_downloads=True)
        ctx.add_init_script(CURSOR)
        comeco = time.monotonic()
        pag = ctx.new_page()
        pag.goto(URL, wait_until="networkidle")
        pag.evaluate("document.fonts.ready.then(() => true)")
        corte = time.monotonic() - comeco
        pag.mouse.move(900, 620)
        pag.wait_for_timeout(2200)

        apontar(pag, "#verExemplo")
        pag.wait_for_selector("#faixaExemplo:not([hidden])")
        pag.wait_for_timeout(2600)

        alvo = pag.evaluate("document.getElementById('t2').getBoundingClientRect().top + scrollY - 20")
        rolar(pag, alvo)
        pag.wait_for_timeout(1800)
        alvo = pag.evaluate("document.getElementById('tabelaMeses').getBoundingClientRect().top + scrollY - 120")
        rolar(pag, alvo, 30)
        pag.wait_for_timeout(600)
        apontar(pag, "#tabelaMeses .mes-btn >> text=jun/26")
        pag.wait_for_timeout(2400)

        rolar(pag, 0, 45)
        pag.wait_for_timeout(500)
        with pag.expect_download() as baixado:
            apontar(pag, "#baixarPdf")
        pdf = pasta / "retrospectiva.pdf"
        baixado.value.save_as(pdf)
        pag.wait_for_timeout(900)

        subprocess.run(["pdftoppm", "-png", "-r", "110", "-singlefile", str(pdf), str(pasta / "pagina")], check=True)
        dados = base64.b64encode((pasta / "pagina.png").read_bytes()).decode()
        # A página do PDF sobe por cima do painel, como se tivesse sido aberta
        pag.evaluate("""src => new Promise(pronto => {
          const fundo = document.createElement("div");
          fundo.style.cssText = "position:fixed;inset:0;z-index:2147483646;background:rgba(35,33,28,.55);" +
            "display:grid;justify-items:center;align-items:start;overflow:hidden";
          const img = document.createElement("img");
          img.id = "paginaPdf";
          img.style.cssText = "width:640px;margin-top:60px;border:2px solid #23211c;box-shadow:8px 8px 0 #23211c;" +
            "transition:transform 2.4s cubic-bezier(.45,0,.3,1) .9s";
          img.onload = pronto;
          img.src = src;
          fundo.appendChild(img);
          document.body.appendChild(fundo);
        })""", f"data:image/png;base64,{dados}")
        pag.evaluate("requestAnimationFrame(() => paginaPdf.style.transform = 'translateY(-440px)')")
        pag.wait_for_timeout(4800)

        video = Path(pag.video.path())
        ctx.close()
        nav.close()
    return video, corte


def converter(video: Path, corte: float) -> None:
    # WebP animado: o GitHub mostra no README e fica bem menor que GIF com o papel quadriculado
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{corte:.2f}", "-i", str(video),
                    "-vf", "fps=12,scale=960:-1:flags=lanczos", "-c:v", "libwebp_anim", "-lossless", "0",
                    "-quality", "60", "-compression_level", "6", "-loop", "0", str(SAIDA)], check=True)


def main() -> None:
    for programa in ("ffmpeg", "pdftoppm"):
        if not shutil.which(programa):
            sys.exit(f"{programa} não está no PATH")
    servidor = subprocess.Popen([sys.executable, str(RAIZ / "scripts" / "dev_web.py")],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        esperar_servidor()
        with tempfile.TemporaryDirectory() as tmp:
            video, corte = gravar(Path(tmp))
            converter(video, corte)
    finally:
        servidor.terminate()
    print(f"{SAIDA.relative_to(RAIZ)}: {SAIDA.stat().st_size // 1024} kB")


if __name__ == "__main__":
    main()
