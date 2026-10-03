import importlib
import json
from datetime import date

import pytest

from tests.intranet_simulada import iniciar

pytest.importorskip("playwright")


def test_coleta_ponta_a_ponta(tmp_path, monkeypatch):
    srv = iniciar()
    base = f"http://127.0.0.1:{srv.server_port}"
    hoje = date.today()
    monkeypatch.setenv("INTRANET_LOGIN_URL", base + "/")
    monkeypatch.setenv("INTRANET_FREQUENCIA_URL", base + "/frequencia")
    monkeypatch.setenv("INICIO_ESTAGIO", f"{hoje.year}-{hoje.month:02d}")
    monkeypatch.setenv("INTRANET_USUARIO", "fulano")
    monkeypatch.setenv("INTRANET_SENHA", "segredo")
    from banco import coleta, config
    monkeypatch.setattr(config, "DADOS", tmp_path)
    monkeypatch.setattr(config, "DEBUG", tmp_path / "debug")

    # A simulada só oferece 2025/2026 e agosto/setembro; restringe ao que existe
    monkeypatch.setattr(coleta, "date", type("D", (), {"today": staticmethod(lambda: date(2026, 9, 30))}))
    monkeypatch.setenv("INICIO_ESTAGIO", "2026-08")
    feitos = coleta.coletar()
    srv.shutdown()
    assert feitos == [(2026, 8), (2026, 9)]
    p = json.loads((tmp_path / "meses" / "2026-08.json").read_text("utf-8"))
    assert (p["ano"], p["mes"]) == (2026, 8) and len(p["dias"]) == 7
