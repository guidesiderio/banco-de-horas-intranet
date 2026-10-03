from datetime import date, datetime, timezone
from pathlib import Path

from banco import tempo
from banco.calculo import consolidar
from banco.parser import ler_pagina

FIXTURE = Path(__file__).parent / "fixtures" / "frequencia_2026_09.html"


def test_hoje_usa_fuso_do_piaui():
    # 01:00 UTC de 04/10 = 22:00 de 03/10 no Piauí
    assert tempo.hoje(datetime(2026, 10, 4, 1, 0, tzinfo=timezone.utc)) == date(2026, 10, 3)


def test_dia_em_aberto_de_hoje_no_piaui_nao_conta(monkeypatch):
    pagina = ler_pagina(FIXTURE.read_text("utf-8"))  # 9/2026, dia 28 em aberto
    momento = datetime(2026, 9, 29, 1, 0, tzinfo=timezone.utc)  # 22:00 de 28/09 no Piauí
    monkeypatch.setattr(tempo, "agora", lambda: momento.astimezone(tempo.FUSO))
    assert consolidar([pagina])["meses"][0]["dias_sem_saida"] == []
