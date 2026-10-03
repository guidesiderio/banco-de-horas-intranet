"""Servidor que imita a intranet (login + tela de frequência) para testar a coleta."""
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

FIXTURE = (Path(__file__).parent / "fixtures" / "frequencia_2026_09.html").read_text("utf-8")
LOGIN = """<html><body><form method="post" action="/login">
<input type="text" name="u"><input type="password" name="p"><input type="submit" value="Entrar">
</form></body></html>"""


class H(BaseHTTPRequestHandler):
    def _html(self, corpo, extra=None):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo.encode())

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/frequencia":
            if "sessao=ok" not in self.headers.get("Cookie", ""):
                return self._html(LOGIN)
            q = parse_qs(url.query)
            ano, mes = q.get("ano", ["2026"])[0], q.get("mes", ["9"])[0]
            html = FIXTURE.replace("Registro Mensal - 9/2026", f"Registro Mensal - {mes}/{ano}")
            html = html.replace("<form>", '<form method="get" action="/frequencia">')
            return self._html(html)
        if "sessao=ok" in self.headers.get("Cookie", ""):
            return self._html('<html><body><a href="/frequencia">Registro Frequência</a></body></html>')
        return self._html(LOGIN)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        dados = parse_qs(self.rfile.read(n).decode())
        if dados.get("u") == ["fulano"] and dados.get("p") == ["segredo"]:
            self.send_response(302)
            self.send_header("Set-Cookie", "sessao=ok; Path=/")
            self.send_header("Location", "/inicio")
            self.end_headers()
            return
        self._html(LOGIN)

    def log_message(self, *a):
        pass


def iniciar(porta=0):
    s = ThreadingHTTPServer(("127.0.0.1", porta), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s
