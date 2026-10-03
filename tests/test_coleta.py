import json
from datetime import datetime

import pytest

from tests.intranet_simulada import iniciar
from tests.memoria import Memoria

pytest.importorskip("playwright")


@pytest.fixture
def intranet(monkeypatch, tmp_path):
    srv = iniciar()
    base = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setenv("INTRANET_LOGIN_URL", base + "/")
    monkeypatch.setenv("INTRANET_FREQUENCIA_URL", base + "/frequencia")
    from banco import coleta, config, tempo
    monkeypatch.setattr(config, "DADOS", tmp_path)
    monkeypatch.setattr(config, "DEBUG", tmp_path / "debug")
    # A simulada oferece 2025/2026 e agosto/setembro
    monkeypatch.setattr(tempo, "agora", lambda: datetime(2026, 9, 30, 12, 0, tzinfo=tempo.FUSO))
    monkeypatch.setattr(coleta, "ESPERA_LOGIN_MS", 1500)
    yield config.carregar()
    srv.shutdown()


def test_coleta_local_ponta_a_ponta(intranet, tmp_path, monkeypatch):
    monkeypatch.setenv("INICIO_ESTAGIO", "2026-08")
    monkeypatch.setenv("INTRANET_USUARIO", "fulano")
    monkeypatch.setenv("INTRANET_SENHA", "segredo")
    from banco import coleta
    assert coleta.coletar() == [(2026, 8), (2026, 9)]
    p = json.loads((tmp_path / "meses" / "2026-08.json").read_text("utf-8"))
    assert (p["ano"], p["mes"]) == (2026, 8) and len(p["dias"]) == 7


def test_historico_coleta_todos_os_meses_da_lista(intranet):
    from banco.coleta import coletar_intranet
    arm, logins, progresso = Memoria(), [], []
    feitos = coletar_intranet("fulano", "segredo", arm, 7, "historico", intranet,
                              ao_progredir=lambda i, n, a, m: progresso.append((i, n, a, m)),
                              ao_logar=lambda: logins.append(1))
    assert feitos == [(2025, 8), (2025, 9), (2026, 8), (2026, 9)]
    assert logins == [1]
    assert progresso[0] == (1, 4, 2025, 8) and progresso[-1] == (4, 4, 2026, 9)
    assert [p["mes"] for p in arm.meses(7)] == [8, 9, 8, 9] and arm.meses(8) == []


def test_recentes_coleta_mes_atual_e_anterior(intranet):
    from banco.coleta import coletar_intranet
    assert coletar_intranet("fulano", "segredo", Memoria(), 1, "recentes", intranet) == [(2026, 8), (2026, 9)]


def test_senha_errada_vira_senha_invalida_sem_chamar_ao_logar(intranet):
    from banco.coleta import SenhaInvalida, coletar_intranet
    logins = []
    with pytest.raises(SenhaInvalida) as e:
        coletar_intranet("fulano", "errada", Memoria(), 1, "recentes", intranet, ao_logar=lambda: logins.append(1))
    assert e.value.etapa == "login" and logins == []
    assert "errada" not in str(e.value)
