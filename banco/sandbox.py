"""Dispara o worker numa Vercel Sandbox em São Paulo e cria o snapshot com as dependências.

A intranet responde 403 a acessos de fora do Brasil (teste de 2026-10-03), por isso a
região é fixa e sem reserva. O snapshot tem só Python, pacotes e Chromium; o código do
pacote banco é enviado a cada disparo.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Callable, Protocol
from urllib.parse import urlparse

from . import config

REGIAO = "gru1"
PASTA_APP = "/vercel/app"
PYTHON = "python3"
DOMINIOS_INTRANET = ["tjpi.jus.br", "*.tjpi.jus.br"]
VARIAVEIS_WORKER = ["DATABASE_URL", "CHAVE_CIFRA", "INTRANET_LOGIN_URL", "INTRANET_FREQUENCIA_URL"]
OBRIGATORIAS = ["SNAPSHOT_ID", "DATABASE_URL", "CHAVE_CIFRA", "INTRANET_LOGIN_URL"]
# Duração máxima de uma sessão no plano Hobby (docs/sandbox/pricing, conferido em 2026-10-03);
# no Pro o teto é 24 horas, e SANDBOX_MINUTOS_MAX permite subir este valor
MINUTOS_MAXIMOS = int(os.getenv("SANDBOX_MINUTOS_MAX", "45"))
# A intranet fica atrás de um WAF que derruba toda conexão vinda de uma faixa
# de IPs da Vercel. Em gru1, parte das Sandboxes sai por essa faixa e
# parte por IPs da AWS, que passam (teste de 2026-12-06: 2 de 6 bloqueadas). O IP vale a vida
# toda da Sandbox, e foi isso o ERR_SOCKET_NOT_CONNECTED dos lotes de 05 e 06/12: a repescagem
# rodava na mesma Sandbox. A que não alcança a intranet é descartada e outra é criada
TENTATIVAS_IP = 4
# Só passa quem recebe a página de login (com o campo de senha). Conferir apenas se houve
# resposta não basta: no lote de 07/12 o curl recebeu algo em 100 ms (o login real leva uns
# 330) e o Chromium da mesma Sandbox levou ERR_SOCKET_NOT_CONNECTED nas três tentativas
TESTE_INTRANET = 'curl -s --max-time 8 "$1" | grep -qi "type=.password" && echo ok'

# A imagem é Ubuntu 26.04: o pip instala o Playwright no site do usuário, que o root não
# enxerga; por isso o sudo vai dentro do comando, com PYTHONPATH (teste real de 2026-10-03)
PREPARO_SISTEMA = [
    f'PW=$({PYTHON} -c "import os, playwright; print(os.path.dirname(os.path.dirname(playwright.__file__)))")'
    f' && sudo env PYTHONPATH="$PW" {PYTHON} -m playwright install-deps chromium',
]
PREPARO = [
    f"{PYTHON} -m pip install -q -r /tmp/req/requirements-worker.txt",
    f"{PYTHON} -m playwright install chromium",
]


class IntranetInacessivel(RuntimeError):
    pass


class Disparador(Protocol):
    def disparar(self, args: list[str], minutos: int) -> None: ...


def arquivos_codigo() -> dict[str, bytes]:
    pasta = config.RAIZ / "banco"
    return {f"banco/{p.name}": p.read_bytes()
            for p in sorted(pasta.iterdir()) if p.is_file() and p.suffix in (".py", ".sql")}


def politica_rede(database_url: str):
    from vercel.sandbox.sync import NetworkPolicy

    dominios = DOMINIOS_INTRANET + [urlparse(database_url).hostname]
    return NetworkPolicy.custom({d: [] for d in dominios})


def alcanca_intranet(sb, url: str) -> bool:
    r = sb.run_process("sh", ["-c", TESTE_INTRANET, "teste", url], capture_output=True)
    return (r.stdout or "").strip() == "ok"


def criar_alcancando_intranet(criar: Callable[[], Any], url: str, tentativas: int = TENTATIVAS_IP):
    for _ in range(tentativas):
        sb = criar()
        try:
            if alcanca_intranet(sb, url):
                return sb
        except Exception:
            _parar(sb)
            raise
        _parar(sb)
    raise IntranetInacessivel(f"nenhuma de {tentativas} Sandboxes alcançou a intranet")


def _parar(sb) -> None:
    try:
        sb.stop()
    except Exception:  # noqa: BLE001
        pass  # sem o stop, ela acaba no limite de tempo


def comando_worker(args: list[str]) -> list[str]:
    script = f'cd {PASTA_APP} && {PYTHON} -m banco.worker "$@"; sudo kill -TERM 1'
    return ["-c", script, "worker", *args]


class DisparadorSandbox:
    def __init__(self, snapshot_id: str, env: dict[str, str]):
        self.snapshot_id = snapshot_id
        self.env = env

    @classmethod
    def do_ambiente(cls) -> "DisparadorSandbox":
        return cls(os.getenv("SNAPSHOT_ID", ""), {v: os.getenv(v, "") for v in VARIAVEIS_WORKER})

    def disparar(self, args: list[str], minutos: int) -> None:
        faltando = [v for v in OBRIGATORIAS
                    if not (self.snapshot_id if v == "SNAPSHOT_ID" else self.env.get(v))]
        if faltando:
            raise RuntimeError("Variáveis ausentes: " + ", ".join(faltando))
        from vercel.sandbox.sync import SnapshotSource, create_sandbox

        sb = criar_alcancando_intranet(lambda: create_sandbox(
            source=SnapshotSource(snapshot_id=self.snapshot_id),
            region=REGIAO,
            persistent=False,
            execution_time_limit=minutos * 60,
            network_policy=politica_rede(self.env["DATABASE_URL"]),
            tags={"uso": "coleta"},
        ), self.env["INTRANET_LOGIN_URL"])
        sb.run_process("mkdir", ["-p", f"{PASTA_APP}/banco"], check=True)
        for caminho, conteudo in arquivos_codigo().items():
            sb.fs.write_bytes(f"{PASTA_APP}/{caminho}", conteudo)
        sb.create_process("sh", comando_worker(args), env=self.env)


def criar_snapshot() -> str:
    from vercel.sandbox.sync import SandboxResources, create_sandbox

    # destroy=False: sem isso, sair do "with" apaga também o snapshot recém-criado
    with create_sandbox(region=REGIAO, persistent=False, execution_time_limit=1800,
                        resources=SandboxResources(vcpus=2, memory=4096), destroy=False,
                        tags={"uso": "snapshot"}) as sb:
        sb.run_process("mkdir", ["-p", "/tmp/req"], check=True)
        for nome in ("requirements.txt", "requirements-worker.txt"):
            sb.fs.write_bytes(f"/tmp/req/{nome}", (config.RAIZ / nome).read_bytes())
        for comando in PREPARO:
            sb.run_process("sh", ["-c", comando], check=True)
        for comando in PREPARO_SISTEMA:
            sb.run_process("sh", ["-c", comando], check=True)
        return sb.snapshot(expiration=0).id


if __name__ == "__main__":
    if sys.argv[1:] != ["criar-snapshot"]:
        sys.exit("Uso: python -m banco.sandbox criar-snapshot   (VERCEL_TOKEN, VERCEL_TEAM_ID, VERCEL_PROJECT_ID)")
    print(criar_snapshot())
