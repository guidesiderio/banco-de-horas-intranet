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
    excedente = 3 * 3600 + 40 * 60
    t = d["totais"]
    assert t["excedente_total"] == excedente
    assert t["saldo_acumulado_real"] == -(7 * 3600 + 56 * 60 + 21) + excedente
