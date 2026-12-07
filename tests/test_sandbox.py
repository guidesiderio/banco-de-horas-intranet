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


class SandboxFalsa:
    def __init__(self, codigo: str):
        self.codigo, self.parada, self.comandos = codigo, False, []

    def run_process(self, comando, args, capture_output=False):
        self.comandos.append((comando, args))
        return type("Concluido", (), {"stdout": self.codigo})()

    def stop(self):
        self.parada = True


def criador(*codigos):
    criadas = []

    def criar():
        criadas.append(SandboxFalsa(codigos[len(criadas)]))
        return criadas[-1]
    return criar, criadas


def test_sandbox_que_alcanca_a_intranet_e_usada_direto():
    criar, criadas = criador("ok\n")
    sb = sandbox.criar_alcancando_intranet(criar, "https://intranet/Login")
    assert sb is criadas[0] and not sb.parada
    # A URL vai como argumento do sh, sem passar pelo interpretador
    assert criadas[0].comandos == [("sh", ["-c", sandbox.TESTE_INTRANET, "teste", "https://intranet/Login"])]


def test_sandbox_com_ip_bloqueado_e_trocada():
    # Lotes de 05 e 06/12/2026: a Sandbox saía por um IP que o WAF da intranet derruba
    criar, criadas = criador("", "", "ok")
    sb = sandbox.criar_alcancando_intranet(criar, "u")
    assert sb is criadas[2]
    assert [c.parada for c in criadas] == [True, True, False]


def test_nenhuma_sandbox_alcanca_a_intranet():
    criar, criadas = criador("", "")
    with pytest.raises(sandbox.IntranetInacessivel):
        sandbox.criar_alcancando_intranet(criar, "u", tentativas=2)
    assert all(c.parada for c in criadas)


def test_resposta_sem_pagina_de_login_descarta_a_sandbox():
    # Lote de 07/12/2026: o curl recebeu resposta, mas o Chromium não chegou à intranet
    criar, criadas = criador("", "ok")
    assert sandbox.criar_alcancando_intranet(criar, "u") is criadas[1]
    assert criadas[0].parada


@pytest.mark.parametrize("pagina, passa", [
    ('<form><input type="password" name="senha"></form>', True),
    ("<input TYPE='Password'>", True),
    ("<html>Access denied</html>", False),
    ("", False),
])
def test_teste_da_intranet_exige_o_campo_de_senha(pagina, passa):
    # Roda o comando de verdade, com um curl falso que imprime a página
    import os, shutil, subprocess
    if not shutil.which("sh"):
        pytest.skip("sem sh")
    # O curl falso é uma função do próprio sh, que imprime a página recebida por variável
    r = subprocess.run(["sh", "-c", 'curl() { printf "%s" "$PAGINA"; }; ' + sandbox.TESTE_INTRANET, "teste", "u"],
                       capture_output=True, text=True, env={**os.environ, "PAGINA": pagina})
    assert (r.stdout.strip() == "ok") is passa
