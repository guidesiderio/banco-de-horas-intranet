import json

from scripts.gerar_exemplo import ARQUIVO, montar_exemplo


def test_exemplo_versionado_bate_com_o_gerador():
    # Falha quando calculo.py muda e ninguém roda scripts/gerar_exemplo.py
    assert json.loads(ARQUIVO.read_text("utf-8")) == montar_exemplo()


def test_exemplo_sustenta_o_argumento_da_pagina():
    dados = montar_exemplo()
    t = dados["totais"]
    assert t["saldo_acumulado_sistema"] < 0 < t["saldo_acumulado_real"]
    assert t["dias_sem_saida"] >= 2
    assert any(m["saldo_mes_real"] < 0 for m in dados["meses"])
    assert (t["saldo_acumulado_sistema"], t["saldo_acumulado_real"]) == (-61800, 36780)


def test_exemplo_tem_os_campos_que_o_painel_le():
    dados = montar_exemplo()
    assert dados["usuario"] == "exemplo" and dados["situacao"] == "ativo"
    assert [(m["ano"], m["mes"]) for m in dados["meses"]] == [(2026, m) for m in range(3, 9)]
