"""Confere o lote noturno e avisa por e-mail (Resend) quando algo falhou.

O aviso sai da função da Vercel, não do worker: a Sandbox pode morrer no meio do lote
(tempo esgotado, falha ao subir) sem chance de avisar ninguém. A conferência roda pelo
cron de /api/conferir-lote, depois do horário em que o lote termina.
"""
from __future__ import annotations

import json
import re
import urllib.request
from datetime import datetime, timedelta

from .armazenamento import FINAIS, Armazenamento

# O lote começa entre 06:00 e 06:59 UTC (cron do Hobby, precisão de uma hora) e dura até
# 45 minutos; a conferência roda entre 08:00 e 08:59. Vinte horas pegam só o lote do dia
JANELA = timedelta(hours=20)
# Sem domínio próprio, o Resend só envia de resend.dev e só para o e-mail do dono da conta
REMETENTE = "Banco de horas <onboarding@resend.dev>"
URL_RESEND = "https://api.resend.com/emails"
TESTE = "e-mail de teste: o alerta do lote está configurado (nenhuma falha real)"


def problemas_do_lote(arm: Armazenamento, agora: datetime) -> list[str]:
    coletas = arm.coletas_desde("cron", agora - JANELA)
    # A linha do disparo não tem usuário; cada usuário coletado tem a sua
    disparos = [c for c in coletas if c.usuario_id is None]
    por_usuario = [c for c in coletas if c.usuario_id is not None]
    if not disparos:
        return ["o lote não rodou nas últimas 20 horas"]
    saida = [f"o lote não iniciou: {d.erro}" for d in disparos if d.estado == "erro"]
    enviados = 0
    for d in disparos:
        m = re.match(r"(\d+) usuários", d.progresso or "")
        if d.estado == "concluida" and m:
            enviados += int(m.group(1))
    if len(por_usuario) < enviados:
        faltam = enviados - len(por_usuario)
        saida.append(f"{faltam} de {enviados} usuários ficaram sem coleta "
                     "(o coletor parou antes de chegar a eles)")
    for c in por_usuario:
        if c.estado == "erro":
            saida.append(f"usuário {c.usuario_id}: {c.erro}")
        elif c.estado not in FINAIS:
            saida.append(f"usuário {c.usuario_id}: coleta parada em '{c.estado}'")
    return saida


def enviar(problemas: list[str], chave: str, destino: str, abrir=urllib.request.urlopen) -> str:
    n = len(problemas)
    corpo = {
        "from": REMETENTE,
        "to": [destino],
        "subject": f"Banco de horas: {n} problema{'s' if n > 1 else ''} no lote noturno",
        "text": "A conferência do lote noturno encontrou:\n\n" + "\n".join(f"- {p}" for p in problemas)
                + "\n\nDetalhes: select tipo, estado, erro, inicio from coletas order by inicio desc limit 20",
    }
    req = urllib.request.Request(URL_RESEND, data=json.dumps(corpo).encode(), method="POST", headers={
        "Authorization": f"Bearer {chave}",
        "Content-Type": "application/json",
        "User-Agent": "banco-de-horas",
    })
    with abrir(req, timeout=10) as r:
        return json.load(r)["id"]
