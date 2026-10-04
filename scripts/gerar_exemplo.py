"""Gera dashboard/exemplo.json, o painel de exemplo da página inicial, com dados fictícios.

Uso: .venv/Scripts/python scripts/gerar_exemplo.py
Rode de novo sempre que mudar o formato da saída de calculo.consolidar ou do parser;
tests/test_exemplo.py falha enquanto o arquivo estiver desatualizado.
"""
from __future__ import annotations

import json
import sys
from calendar import monthrange
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from banco import config  # noqa: E402
from banco.calculo import consolidar  # noqa: E402

ARQUIVO = config.RAIZ / "dashboard" / "exemplo.json"
ANO, MESES = 2026, range(3, 9)
LIMITE = 5 * 3600
SEMANA = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
FERIADOS = {(4, 3), (4, 21), (5, 1), (6, 4)}
# Dias fora do comum: (entrada, saída) em "HH:MM"; saída None = sem batida de saída; () = falta
ESPECIAIS = {
    3: {4: ("08:00", "14:10"), 11: ("07:55", "13:40"), 18: ("08:05", "12:35"), 25: ("08:00", "14:30")},
    4: {8: ("08:00", "14:05"), 15: ("08:10", None), 22: ("07:50", "13:55"), 29: ("08:00", "13:45")},
    5: {6: ("08:00", "12:20"), 7: (), 13: ("08:00", "13:30"), 20: ("08:15", "12:45"), 27: ("08:00", "12:30")},
    6: {3: ("07:45", "14:15"), 10: ("08:00", "15:30"), 17: ("08:00", "13:50"), 24: ("08:00", "14:20"),
        30: ("08:00", "14:00")},
    7: {1: ("08:00", "14:00"), 8: ("08:05", "13:35"), 15: ("08:00", "14:40"), 22: ("08:00", None),
        29: ("07:50", "14:05")},
    8: {5: ("08:00", "14:30"), 12: ("08:00", "13:40"), 19: ("08:00", "15:00"), 26: ("07:55", "14:10"),
        28: ("08:00", "14:00")},
}


def _seg(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 3600 + int(m) * 60


def _dia_comum(mes: int, dia: int) -> tuple[int, int]:
    # Entrada entre 07:58 e 08:02 e saída de 0 a 3 minutos depois das 5h, sem aleatoriedade
    entrada = 8 * 3600 - 120 + (dia * 7 + mes * 3) % 5 * 60
    return entrada, entrada + LIMITE + (dia + mes) % 4 * 60


def montar_pagina(ano: int, mes: int) -> dict:
    """Página no formato de parser.ler_pagina, com a conta que a intranet faz (5h no máximo por dia)."""
    dias, meta, trabalhadas, presencas, ausencias, em_aberto = [], 0, 0, 0, 0, 0
    for d in range(1, monthrange(ano, mes)[1] + 1):
        semana = date(ano, mes, d).weekday()
        reg = {"dia": d, "semana": SEMANA[semana], "trabalhado_sistema": 0,
               "em_aberto": False, "batidas": [], "info": ""}
        dias.append(reg)
        if semana >= 5:
            continue
        if (mes, d) in FERIADOS:
            reg["info"] = "Feriado"
            continue
        meta += LIMITE
        especial = ESPECIAIS[mes].get(d)
        if especial == ():
            reg["info"] = "Ausência"
            ausencias += 1
            continue
        if especial:
            entrada, saida = _seg(especial[0]), (_seg(especial[1]) if especial[1] else None)
        else:
            entrada, saida = _dia_comum(mes, d)
        if saida is None:
            reg.update(batidas=[entrada], em_aberto=True)
            em_aberto += 1
        else:
            reg.update(batidas=[entrada, saida], trabalhado_sistema=min(saida - entrada, LIMITE))
        trabalhadas += reg["trabalhado_sistema"]
        presencas += 1
    saldo = trabalhadas - meta
    return {"ano": ano, "mes": mes, "dias": dias, "resumo": {
        "saldo_inicial": 0, "saldo_mes": saldo, "saldo_acumulado": saldo, "meta_mensal": meta,
        "a_cumprir": meta, "trabalhadas": trabalhadas, "presencas": presencas,
        "ausencias": ausencias, "em_aberto": em_aberto}}


def montar_exemplo() -> dict:
    """O mesmo corpo de /api/dados, para o painel desenhar o exemplo com render()."""
    corpo = consolidar([montar_pagina(ANO, m) for m in MESES])
    corpo.update(usuario="exemplo", situacao="ativo", atualizado_em="2026-08-31T09:00:00+00:00")
    return corpo


def main() -> None:
    ARQUIVO.write_text(json.dumps(montar_exemplo(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"gravado {ARQUIVO.relative_to(config.RAIZ)}")


if __name__ == "__main__":
    main()
