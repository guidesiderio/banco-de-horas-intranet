"""Teste manual: Chromium e login real na intranet a partir de uma Sandbox em gru1.

Uso (PowerShell, na raiz do repositório):
  $env:VERCEL_TOKEN = "<token pessoal da Vercel>"
  $env:VERCEL_TEAM_ID = "<id do time na Vercel (team_...)>"
  $env:VERCEL_PROJECT_ID = "<id do projeto na Vercel (prj_...)>"
  .venv/Scripts/python scripts/teste_intranet_sandbox.py

As três variáveis também podem ficar no .env. Num terminal, pede usuário e senha; sem
terminal, usa as credenciais do cofre do sistema (python -m banco configurar). A senha vai
só para o processo da coleta e não é gravada.
"""
from __future__ import annotations

import getpass
import os
import sys
from pathlib import Path

from dotenv import dotenv_values, load_dotenv
from vercel.sandbox.sync import SandboxResources, create_sandbox

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
load_dotenv(RAIZ / ".env")
APP = "/vercel/app"
DEPENDENCIAS_DNF = ("nss atk at-spi2-atk cups-libs libdrm libxkbcommon libXcomposite libXdamage "
                    "libXrandr libXfixes mesa-libgbm pango cairo alsa-lib libXScrnSaver gtk3")


def rodar(sb, rotulo: str, comando: str, sudo: bool = False, env: dict | None = None) -> int:
    print(f"\n== {rotulo}\n$ {comando}", flush=True)
    r = sb.run_process("sh", ["-c", comando], sudo=sudo, env=env, capture_output=True)
    print((r.stdout or "")[-4000:])
    print((r.stderr or "")[-4000:], file=sys.stderr)
    print(f"(código {r.returncode})", flush=True)
    return r.returncode


def main() -> None:
    if sys.stdin.isatty():
        usuario = input("Usuário da intranet: ").strip()
        senha = getpass.getpass("Senha (não aparece): ")
    else:
        from banco import config
        usuario, senha = config.credenciais()
    local = dotenv_values(RAIZ / ".env")
    from datetime import date
    hoje = date.today()
    with create_sandbox(region="gru1", persistent=False, execution_time_limit=1800,
                        resources=SandboxResources(vcpus=2, memory=4096),
                        tags={"uso": "teste-intranet-real"}) as sb:
        rodar(sb, "imagem", "head -3 /etc/os-release; uname -m; command -v python3 python pip3; python3 --version")
        sb.run_process("mkdir", ["-p", f"{APP}/banco"], check=True)
        for p in sorted((RAIZ / "banco").glob("*.py")):
            sb.fs.write_bytes(f"{APP}/banco/{p.name}", p.read_bytes())
        for nome in ("requirements.txt", "requirements-worker.txt"):
            sb.fs.write_bytes(f"{APP}/{nome}", (RAIZ / nome).read_bytes())
        rodar(sb, "pip", f"cd {APP} && python3 -m pip install -q -r requirements-worker.txt")
        rodar(sb, "chromium", "python3 -m playwright install chromium")
        if rodar(sb, "deps (playwright)", "python3 -m playwright install-deps chromium", sudo=True) != 0:
            rodar(sb, "deps (dnf)", f"dnf install -y {DEPENDENCIAS_DNF}", sudo=True)
        base = {
            "INTRANET_LOGIN_URL": local.get("INTRANET_LOGIN_URL", ""),
            "INTRANET_USUARIO": usuario,
            "INTRANET_SENHA": senha,
            "INICIO_ESTAGIO": f"{hoje.year}-{hoje.month:02d}",
            "PYTHONIOENCODING": "utf-8",
        }
        sem_url = rodar(sb, "coleta pelo link do menu (sem INTRANET_FREQUENCIA_URL)",
                        f"cd {APP} && python3 -m banco coletar", env=base)
        if sem_url != 0:
            rodar(sb, "coleta com INTRANET_FREQUENCIA_URL do .env",
                  f"cd {APP} && python3 -m banco coletar",
                  env={**base, "INTRANET_FREQUENCIA_URL": local.get("INTRANET_FREQUENCIA_URL", "")})
        rodar(sb, "links de frequência após login", f"cd {APP} && ls debug 2>/dev/null; true")


if __name__ == "__main__":
    if not os.getenv("VERCEL_TOKEN"):
        sys.exit("Defina VERCEL_TOKEN, VERCEL_TEAM_ID e VERCEL_PROJECT_ID (veja o topo do arquivo).")
    main()
