"""Teste manual: Chromium e login real na intranet a partir de uma Sandbox em gru1.

Uso (PowerShell, na raiz do repositório):
  $env:VERCEL_TOKEN = "<token pessoal da Vercel>"
  $env:VERCEL_TEAM_ID = "<id do time na Vercel (team_...)>"
  $env:VERCEL_PROJECT_ID = "<id do projeto na Vercel (prj_...)>"
  .venv/Scripts/python scripts/teste_intranet_sandbox.py

As três variáveis também podem ficar no .env. Alternativa sem token pessoal:
"vercel link" e "vercel env pull" gravam VERCEL_OIDC_TOKEN em .env.local (vale 12 horas). Num terminal, pede usuário e senha; sem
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
load_dotenv(RAIZ / ".env.local")
APP = "/vercel/app"
# A imagem é Ubuntu; o pip instala o Playwright no site do usuário, que o root não enxerga
INSTALAR_DEPS = ('PW=$(python3 -c "import os, playwright; print(os.path.dirname(os.path.dirname(playwright.__file__)))")'
                 ' && sudo env PYTHONPATH="$PW" python3 -m playwright install-deps chromium')
DEPENDENCIAS_APT = ("libglib2.0-0t64 libnss3 libnspr4 libatk1.0-0t64 libatk-bridge2.0-0t64 libcups2t64 "
                    "libdrm2 libdbus-1-3 libxkbcommon0 libxcomposite1 libxdamage1 libxfixes3 libxrandr2 "
                    "libgbm1 libpango-1.0-0 libcairo2 libasound2t64 libatspi2.0-0t64 libx11-6 libxcb1 libxext6")


def rodar(sb, rotulo: str, comando: str, sudo: bool = False, env: dict | None = None) -> int:
    print(f"\n== {rotulo}\n$ {comando}", flush=True)
    r = sb.run_process("sh", ["-c", comando], sudo=sudo, env=env, capture_output=True)
    print((r.stdout or "")[-4000:])
    print((r.stderr or "")[-4000:], file=sys.stderr)
    print(f"(código {r.returncode})", flush=True)
    return r.returncode


def main() -> None:
    try:
        usuario = input("Usuário da intranet: ").strip()
        senha = getpass.getpass("Senha (não aparece): ")
    except EOFError:  # sem terminal (no Windows, NUL passa por terminal no isatty)
        from banco import config
        usuario, senha = config.credenciais()
        print(f"\nUsando as credenciais do cofre ({usuario}).")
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
        if rodar(sb, "deps (playwright)", INSTALAR_DEPS) != 0:
            rodar(sb, "deps (apt)", f"apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -y -q {DEPENDENCIAS_APT}",
                  sudo=True)
        if rodar(sb, "chromium abre", "python3 -c \"from playwright.sync_api import sync_playwright as s; "
                 "p = s().start(); b = p.chromium.launch(); print(b.version); b.close(); p.stop()\"") != 0:
            sys.exit("O Chromium não abriu; a coleta não foi tentada.")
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
    if not (os.getenv("VERCEL_TOKEN") or os.getenv("VERCEL_OIDC_TOKEN")):
        sys.exit("Defina VERCEL_TOKEN, VERCEL_TEAM_ID e VERCEL_PROJECT_ID, ou rode vercel env pull (veja o topo do arquivo).")
    main()
