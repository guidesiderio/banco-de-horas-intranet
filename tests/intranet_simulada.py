"""Servidor que imita a intranet (login + tela de frequência) para testar a coleta."""
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

FIXTURE = (Path(__file__).parent / "fixtures" / "frequencia_2026_09.html").read_text("utf-8")
# Na fixture, o formulário de período vem antes do <fieldset>; o resto é o conteúdo do mês
CABECALHO, CONTEUDO = FIXTURE.split("<fieldset>", 1)
CONTEUDO = "<fieldset>" + CONTEUDO.replace("</body></html>", "")
# Como na intranet real, cada ano tem sua lista de meses, recarregada por AJAX quando o ano muda
# Julho de 2025 vem antes do estágio: a intranet oferece o mês, mas a página não tem registro
MESES_POR_ANO = {"2025": [("7", "Julho"), ("8", "Agosto"), ("9", "Setembro"), ("11", "Novembro")],
                 "2026": [("8", "Agosto"), ("9", "Setembro")]}
ATRASO_AJAX = 0.4
SEM_REGISTRO = {("2025", "7")}
# Segundos até o script pôr o link de Frequência no menu; None: o menu nunca traz o link
ATRASO_MENU = 0
# Como na intranet real, "Buscar" é um botão que envia ano e mês por POST (AJAX) e troca
# só o conteúdo de #divList; a página não é recarregada
URL_BUSCA = "/intranet/presenca/DynMostraRegistroFrequencia-submit"
SCRIPT = """<script>
document.querySelector("select[name=ano]").addEventListener("change", e => {
  fetch("/meses?ano=" + e.target.value).then(r => r.json()).then(lista => {
    document.querySelector("select[name=mes]").innerHTML =
      lista.map(([v, t]) => `<option value="${v}">${t}</option>`).join("");
  });
});
document.querySelector("#btBuscar").addEventListener("click", () => {
  const lista = document.querySelector("#divList");
  lista.innerHTML = "&nbsp;";
  const corpo = new URLSearchParams({ano: document.querySelector("select[name=ano]").value,
                                     mes: document.querySelector("select[name=mes]").value});
  fetch("%s", {method: "POST", body: corpo}).then(r => r.text()).then(html => { lista.innerHTML = html; });
});
</script>""" % URL_BUSCA


def conteudo_mes(ano: str, mes: str) -> str:
    if (ano, mes) in SEM_REGISTRO:
        return re.sub(r"<fieldset><legend>Registro Mensal - \d+/\d+</legend>.*?</fieldset>", "", CONTEUDO,
                      flags=re.S)
    return CONTEUDO.replace("Registro Mensal - 9/2026", f"Registro Mensal - {mes}/{ano}")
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
        if url.path == "/meses":
            time.sleep(ATRASO_AJAX)
            ano = parse_qs(url.query).get("ano", ["2026"])[0]
            corpo = json.dumps(MESES_POR_ANO.get(ano, []))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(corpo.encode())
            return
        if url.path == "/frequencia":
            if "sessao=ok" not in self.headers.get("Cookie", ""):
                return self._html(LOGIN)
            ano, mes = "2026", "9"
            anos = "".join(f'<option value="{a}"{" selected" if a == ano else ""}>{a}</option>' for a in MESES_POR_ANO)
            meses = "".join(f'<option value="{v}"{" selected" if v == mes else ""}>{t}</option>'
                            for v, t in MESES_POR_ANO.get(ano, []))
            html = re.sub(r'<select name="ano">.*?</select>', f'<select name="ano">{anos}</select>', CABECALHO)
            html = re.sub(r'<select name="mes">.*?</select>', f'<select name="mes">{meses}</select>', html)
            html = html.replace('<input type="submit" value="Buscar"></form>',
                                '<button type="button" id="btBuscar">Buscar</button></form>')
            html += f'<div id="divList">{conteudo_mes(ano, mes)}</div>{SCRIPT}</body></html>'
            return self._html(html)
        if "sessao=ok" in self.headers.get("Cookie", ""):
            if ATRASO_MENU is None:
                return self._html('<html><head><title>Início</title></head><body></body></html>')
            if not ATRASO_MENU:
                return self._html('<html><body><a href="/frequencia">Registro Frequência</a></body></html>')
            return self._html('<html><head><title>Início</title></head><body><script>setTimeout(() => {'
                              'document.body.innerHTML = \'<a href="/frequencia">Registro Frequência</a>\';'
                              f'}}, {int(ATRASO_MENU * 1000)});</script></body></html>')
        return self._html(LOGIN)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        dados = parse_qs(self.rfile.read(n).decode())
        if self.path == URL_BUSCA and "sessao=ok" in self.headers.get("Cookie", ""):
            time.sleep(ATRASO_AJAX)
            return self._html(conteudo_mes(dados["ano"][0], dados["mes"][0]))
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
