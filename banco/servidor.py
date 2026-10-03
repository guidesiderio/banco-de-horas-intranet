"""Servidor local do dashboard (somente 127.0.0.1)."""
from __future__ import annotations

import json
import threading
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from . import config
from .calculo import consolidar
from .coleta import carregar_meses

PASTA_DASHBOARD = config.RAIZ / "dashboard"


def dados() -> dict:
    corpo = consolidar(carregar_meses())
    corpo["modo_local"] = True
    return corpo


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PASTA_DASHBOARD), **kwargs)

    def _json(self, corpo: dict, status: int = 200) -> None:
        bruto = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(bruto)))
        self.end_headers()
        self.wfile.write(bruto)

    def do_GET(self):
        if self.path == "/api/dados":
            return self._json(dados())
        return super().do_GET()

    def log_message(self, *args):
        pass


def servir(porta: int, abrir: bool = True) -> None:
    servidor = ThreadingHTTPServer(("127.0.0.1", porta), Handler)
    url = f"http://127.0.0.1:{porta}/"
    print(f"Dashboard em {url}  (Ctrl+C para encerrar)")
    if abrir:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrado.")
