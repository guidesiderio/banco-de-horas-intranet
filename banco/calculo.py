"""Cálculo do saldo real.

O sistema limita cada dia a LIMITE_DIARIO (5h para estagiário). O saldo real
mantém todas as regras do sistema (feriados, abonos, ausências, meta) e soma
de volta apenas o tempo descartado pelo limite:

    excedente do dia = max(0, tempo bruto das batidas - trabalhado do sistema)
    saldo real do mês = saldo do mês (sistema) + soma dos excedentes do mês
    saldo real acumulado = soma dos saldos reais de cada mês

O saldo do sistema zera todo mês (Saldo Inicial 00:00:00), então o acumulado
é a soma corrida dos saldos mensais, tanto no sistema quanto no real.
"""
from __future__ import annotations

from datetime import date

from . import tempo


def tempo_bruto(batidas: list[int]) -> int:
    """Soma dos pares entrada/saída. Uma batida sem par (dia em aberto) é ignorada."""
    total = 0
    for i in range(0, len(batidas) - 1, 2):
        total += batidas[i + 1] - batidas[i]
    return total


def calcular_dia(dia: dict) -> dict:
    bruto = tempo_bruto(dia["batidas"])
    sistema = dia["trabalhado_sistema"]
    # As batidas aparecem sem segundos (HH:MM); quando o bruto fica abaixo do
    # valor do sistema, o do sistema é o mais preciso e prevalece.
    excedente = 0 if dia["em_aberto"] else max(0, bruto - sistema)
    return {**dia, "bruto": bruto, "real": sistema + excedente, "excedente": excedente}


def calcular_mes(pagina: dict) -> dict:
    dias = [calcular_dia(d) for d in pagina["dias"]]
    resumo = pagina["resumo"]
    excedente = sum(d["excedente"] for d in dias)
    trabalhadas = resumo.get("trabalhadas", sum(d["trabalhado_sistema"] for d in dias))
    saldo_mes = resumo.get("saldo_mes", 0)
    return {
        "ano": pagina["ano"],
        "mes": pagina["mes"],
        "resumo": resumo,
        "dias": dias,
        "excedente": excedente,
        "dias_com_excedente": sum(1 for d in dias if d["excedente"] > 0),
        # "Em Aberto" = faltou a batida de saída; o dia de hoje ainda pode ser fechado
        "dias_sem_saida": [
            d["dia"] for d in dias
            if d["em_aberto"] and date(pagina["ano"], pagina["mes"], d["dia"]) != tempo.hoje()
        ],
        "trabalhadas_sistema": trabalhadas,
        "trabalhadas_real": trabalhadas + excedente,
        "saldo_mes_sistema": saldo_mes,
        "saldo_mes_real": saldo_mes + excedente,
    }


def consolidar(paginas: list[dict]) -> dict:
    meses = sorted((calcular_mes(p) for p in paginas), key=lambda m: (m["ano"], m["mes"]))
    excedente_acum = saldo_sist_acum = saldo_real_acum = 0
    for m in meses:
        excedente_acum += m["excedente"]
        saldo_sist_acum += m["saldo_mes_sistema"]
        saldo_real_acum += m["saldo_mes_real"]
        m["saldo_acumulado_sistema"] = saldo_sist_acum
        m["saldo_acumulado_real"] = saldo_real_acum
        m["excedente_acumulado"] = excedente_acum
    ultimo = meses[-1] if meses else None
    return {
        "meses": meses,
        "totais": {
            "saldo_acumulado_sistema": ultimo["saldo_acumulado_sistema"] if ultimo else 0,
            "saldo_acumulado_real": ultimo["saldo_acumulado_real"] if ultimo else 0,
            "excedente_total": excedente_acum,
            "meses_positivos": sum(1 for m in meses if m["saldo_mes_real"] > 0),
            "meses_negativos": sum(1 for m in meses if m["saldo_mes_real"] < 0),
            "dias_com_excedente": sum(m["dias_com_excedente"] for m in meses),
            "dias_sem_saida": sum(len(m["dias_sem_saida"]) for m in meses),
            "trabalhadas_sistema": sum(m["trabalhadas_sistema"] for m in meses),
            "trabalhadas_real": sum(m["trabalhadas_real"] for m in meses),
        },
    }
