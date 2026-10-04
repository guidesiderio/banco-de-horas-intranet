import pytest

from banco import sandbox


def test_arquivos_codigo_leva_o_pacote_sem_cache():
    arquivos = sandbox.arquivos_codigo()
    assert "banco/worker.py" in arquivos and "banco/esquema.sql" in arquivos
    assert not any("__pycache__" in caminho for caminho in arquivos)


def test_comando_worker_passa_argumentos_sem_interpretar():
    args = sandbox.comando_worker(["--coleta", "abc; rm -rf /"])
    assert args[0] == "-c" and args[-2:] == ["--coleta", "abc; rm -rf /"]
    assert '"$@"' in args[1]


def test_politica_de_rede_libera_intranet_e_banco():
    politica = sandbox.politica_rede("postgresql://u:s@ep-x.sa-east-1.aws.neon.tech/db?sslmode=require")
    assert politica.mode == "custom"
    assert set(politica.allow) == {"tjpi.jus.br", "*.tjpi.jus.br", "ep-x.sa-east-1.aws.neon.tech"}


def test_disparo_sem_configuracao_falha_antes_de_criar_sandbox(monkeypatch):
    for v in ("SNAPSHOT_ID", "DATABASE_URL", "CHAVE_CIFRA", "INTRANET_LOGIN_URL"):
        monkeypatch.delenv(v, raising=False)
    with pytest.raises(RuntimeError, match="SNAPSHOT_ID"):
        sandbox.DisparadorSandbox.do_ambiente().disparar(["--todos"], 10)


def test_dependencias_do_chromium_usam_o_playwright_do_usuario():
    # Na imagem (Ubuntu), o pip instala no site do usuário e "sudo python3" não acha o pacote
    for comando in sandbox.PREPARO_SISTEMA:
        assert 'PYTHONPATH="$PW"' in comando and "sudo env" in comando


def test_worker_desliga_a_sandbox_ao_terminar():
    # A imagem não tem shutdown; encerrar o sandbox-init (PID 1) para a VM (teste de 2026-10-03)
    script = sandbox.comando_worker(["--todos"])[1]
    assert script.endswith("sudo kill -TERM 1") and "shutdown" not in script
