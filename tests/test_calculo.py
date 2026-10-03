from pathlib import Path

from banco.calculo import consolidar, tempo_bruto
from banco.parser import ler_pagina

FIXTURE = Path(__file__).parent / "fixtures" / "frequencia_2026_09.html"


def pagina():
    return ler_pagina(FIXTURE.read_text("utf-8"))


def test_resumo():
    p = pagina()
    assert (p["ano"], p["mes"]) == (2026, 9)
    r = p["resumo"]
    assert r["saldo_mes"] == -(7 * 3600 + 56 * 60 + 21)
    assert r["meta_mensal"] == 105 * 3600
    assert r["trabalhadas"] == 97 * 3600 + 3 * 60 + 39
    assert r["presencas"] == 20 and r["ausencias"] == 0 and r["em_aberto"] == 1


def test_dias():
    dias = {d["dia"]: d for d in pagina()["dias"]}
    assert len(dias) == 7
    assert dias[28]["em_aberto"] and dias[28]["batidas"] == [7 * 3600 + 9 * 60]
    assert dias[24]["info"] == "Reunião"
    assert dias[26]["semana"] == "Sáb"


def test_tempo_bruto_ignora_batida_sem_par():
    assert tempo_bruto([0, 3600, 7200]) == 3600


def test_saldo_real():
    d = consolidar([pagina()])
    dias = {x["dia"]: x for x in d["meses"][0]["dias"]}
    assert dias[25]["excedente"] == 2 * 3600 + 10 * 60   # 07:30-14:40 = 7h10
    assert dias[24]["excedente"] == 1 * 3600 + 30 * 60   # 4h + 2h30 = 6h30
    assert dias[29]["excedente"] == 0                     # bruto 4:41 < sistema 4:41:29
    assert dias[30]["excedente"] == 0
    assert dias[28]["excedente"] == 0                     # em aberto
    assert d["meses"][0]["dias_sem_saida"] == [28]
    assert d["totais"]["dias_sem_saida"] == 1
    excedente = 3 * 3600 + 40 * 60
    t = d["totais"]
    assert t["excedente_total"] == excedente
    assert t["saldo_acumulado_real"] == -(7 * 3600 + 56 * 60 + 21) + excedente


def test_dias_formato_real():
    # Estrutura da intranet: regime e segundos das batidas em balões ocultos
    html = """<p>Registro Mensal - 9/2026</p><table><thead><tr><th>Dia</th><th>Trabalhado</th>
    <th>Registro</th><th>Informações sobre o dia</th></tr></thead><tbody><tr>
    <td><div style="display: none;">SEG,TER de 08:00 às 13:00</div><strong>29</strong><div>Ter</div></td>
    <td><span>04:41:29</span></td>
    <td><div>09:28<div style="display: none;">09:28:14</div></div>
        <div>14:09<div style="display: none;">14:09:43</div></div></td>
    <td></td></tr></tbody></table>"""
    (d,) = ler_pagina(html)["dias"]
    assert (d["dia"], d["semana"]) == (29, "Ter")
    assert d["batidas"] == [9 * 3600 + 28 * 60 + 14, 14 * 3600 + 9 * 60 + 43]
    assert tempo_bruto(d["batidas"]) == d["trabalhado_sistema"]


def test_acumulado_soma_saldos_mensais():
    # O saldo do sistema zera todo mês; o acumulado soma os saldos de cada mês
    def mes(m, saldo, batidas):
        return {"ano": 2026, "mes": m, "resumo": {"saldo_mes": saldo, "saldo_acumulado": saldo},
                "dias": [{"dia": 1, "semana": "Seg", "trabalhado_sistema": 5 * 3600,
                          "em_aberto": False, "batidas": batidas, "info": ""}]}
    d = consolidar([mes(1, -3 * 3600, [8 * 3600, 15 * 3600]),   # excedente 2h, real -1h
                    mes(2, -1800, [8 * 3600, 14 * 3600])])       # excedente 1h, real +30min
    a, b = d["meses"]
    assert (a["saldo_mes_real"], b["saldo_mes_real"]) == (-3600, 1800)
    assert b["saldo_acumulado_sistema"] == -3 * 3600 - 1800
    assert b["saldo_acumulado_real"] == -1800
    t = d["totais"]
    assert t["saldo_acumulado_real"] == -1800
    assert (t["meses_positivos"], t["meses_negativos"]) == (1, 1)
