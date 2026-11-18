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
    monkeypatch.setattr(coleta, "ESPERA_MES_MS", 1500)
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
    # 2025 tem novembro e 2026 não: a lista de cada ano chega por AJAX depois da troca.
    # Julho de 2025 aparece na lista, mas não tem registro (antes do estágio): é pulado.
    assert feitos == [(2025, 8), (2025, 9), (2025, 11), (2026, 8), (2026, 9)]
    assert logins == [1]
    assert progresso[0] == (1, 6, 2025, 7) and progresso[-1] == (6, 6, 2026, 9)
    assert [p["mes"] for p in arm.meses(7)] == [8, 9, 11, 8, 9] and arm.meses(8) == []


def test_mes_sem_registro_nao_espera_o_tempo_todo(intranet, monkeypatch):
    # Na intranet real, cada mês vazio do começo do histórico custava ESPERA_MES_MS inteiro
    import time
    from banco import coleta
    monkeypatch.setattr(coleta, "ESPERA_MES_MS", 20000)
    marcas = []
    feitos = coleta.coletar_intranet("fulano", "segredo", Memoria(), 1, "historico", intranet,
                                     ao_progredir=lambda *_: marcas.append(time.monotonic()))
    # marcas[0] e marcas[1] cercam julho de 2025, o mês sem registro
    assert feitos[0] == (2025, 8) and marcas[1] - marcas[0] < 8


def test_recentes_coleta_mes_atual_e_anterior(intranet):
    from banco.coleta import coletar_intranet
    assert coletar_intranet("fulano", "segredo", Memoria(), 1, "recentes", intranet) == [(2026, 8), (2026, 9)]


def test_mes_atual_fora_da_lista_e_pulado_no_dia_1(intranet, monkeypatch):
    # Lote de 01/11/2026, 03h44: a intranet ainda não oferecia novembro
    from banco import tempo
    from banco.coleta import coletar_intranet
    monkeypatch.setattr(tempo, "agora", lambda: datetime(2026, 10, 1, 3, 44, tzinfo=tempo.FUSO))
    assert coletar_intranet("fulano", "segredo", Memoria(), 1, "recentes", intranet) == [(2026, 9)]


def test_mes_passado_fora_da_lista_continua_erro(intranet, monkeypatch):
    from banco import tempo
    from banco.coleta import PeriodoIndisponivel, coletar_intranet
    from tests import intranet_simulada
    monkeypatch.setitem(intranet_simulada.MESES_POR_ANO, "2026", [("9", "Setembro")])
    with pytest.raises(PeriodoIndisponivel) as e:
        coletar_intranet("fulano", "segredo", Memoria(), 1, "recentes", intranet)
    assert "8/2026" in str(e.value)


def test_menu_que_demora_a_aparecer(intranet, monkeypatch):
    from banco import config
    from banco.coleta import coletar_intranet
    from tests import intranet_simulada
    monkeypatch.delenv("INTRANET_FREQUENCIA_URL")
    monkeypatch.setattr(intranet_simulada, "ATRASO_MENU", 1.0)
    cfg = config.carregar()
    assert coletar_intranet("fulano", "segredo", Memoria(), 1, "recentes", cfg) == [(2026, 8), (2026, 9)]


def test_menu_sem_link_diz_o_titulo_da_pagina(intranet, monkeypatch):
    from banco import coleta, config
    from banco.coleta import ErroColeta, coletar_intranet
    from tests import intranet_simulada
    monkeypatch.delenv("INTRANET_FREQUENCIA_URL")
    monkeypatch.setattr(coleta, "ESPERA_MENU_MS", 500)
    monkeypatch.setattr(intranet_simulada, "ATRASO_MENU", None)
    with pytest.raises(ErroColeta) as e:
        coletar_intranet("fulano", "segredo", Memoria(), 1, "recentes", config.carregar())
    assert e.value.etapa == "frequencia" and "Início" in str(e.value)


def test_senha_errada_vira_senha_invalida_sem_chamar_ao_logar(intranet):
    from banco.coleta import SenhaInvalida, coletar_intranet
    logins = []
    with pytest.raises(SenhaInvalida) as e:
        coletar_intranet("fulano", "errada", Memoria(), 1, "recentes", intranet, ao_logar=lambda: logins.append(1))
    assert e.value.etapa == "login" and logins == []
    assert "errada" not in str(e.value)


def test_mes_sem_registro_depois_do_primeiro_com_dados_e_erro(intranet, monkeypatch):
    from banco import coleta
    from banco.coleta import ErroColeta, coletar_intranet
    from tests import intranet_simulada
    monkeypatch.setattr(intranet_simulada, "SEM_REGISTRO", {("2025", "9")})
    with pytest.raises(ErroColeta) as e:
        coletar_intranet("fulano", "segredo", Memoria(), 1, "historico", intranet)
    assert e.value.etapa == "mes" and "9/2025" in str(e.value)


def test_mes_zerado_conta_como_antes_do_estagio():
    # Formato real de 9/2025 na intranet: dias listados, nenhuma batida, meta 0
    from banco.coleta import antes_do_estagio
    zerado = {"dias": [{"dia": 1, "batidas": []}], "resumo": {"meta_mensal": 0, "saldo_mes": 0}}
    com_meta = {"dias": [{"dia": 1, "batidas": []}], "resumo": {"meta_mensal": 324000, "saldo_mes": -324000}}
    com_batida = {"dias": [{"dia": 1, "batidas": ["07:00:00"]}], "resumo": {"meta_mensal": 0, "saldo_mes": 0}}
    assert antes_do_estagio(zerado)
    assert not antes_do_estagio(com_meta) and not antes_do_estagio(com_batida)
