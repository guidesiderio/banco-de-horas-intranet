"""SaaS local com banco em memória e a intranet simulada (login fulano / segredo).
Painel de controle em http://localhost:8000/admin (senha admin).

Uso: .venv/Scripts/python scripts/dev_web.py  e abra http://localhost:8000
(use "localhost", não 127.0.0.1: o navegador só aceita o cookie Secure em http no localhost)
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import uvicorn  # noqa: E402

from banco import admin, cifra, config, web  # noqa: E402
from banco.worker import executar_admin, executar_entrada, executar_lote  # noqa: E402
from tests.intranet_simulada import iniciar  # noqa: E402
from tests.memoria import Memoria  # noqa: E402


def main() -> None:
    srv = iniciar()
    base = f"http://127.0.0.1:{srv.server_port}"
    os.environ.update(INTRANET_LOGIN_URL=base + "/", INTRANET_FREQUENCIA_URL=base + "/frequencia",
                      CHAVE_CIFRA=cifra.gerar_chave(), CHAVE_SESSAO="dev", CRON_SECRET="dev",
                      CADASTRO_ABERTO="1", ADMIN_SENHA_HASH=admin.gerar_hash("admin"))
    arm = Memoria()

    class DisparadorLocal:
        def disparar(self, args: list[str], minutos: int) -> None:
            cfg = config.carregar()
            if args[0] == "--coleta":
                alvo = lambda: executar_entrada(arm, args[1], cfg)  # noqa: E731
            elif args[0] == "--admin":
                alvo = lambda: executar_admin(arm, args[1], args[3], cfg)  # noqa: E731
            else:
                alvo = lambda: executar_lote(arm, cfg)  # noqa: E731
            threading.Thread(target=alvo, daemon=True).start()

    web.app.dependency_overrides[web.armazenamento] = lambda: arm
    web.app.dependency_overrides[web.disparador] = DisparadorLocal
    print("Abra http://localhost:8000  (login: fulano / segredo)")
    print("Painel de controle: http://localhost:8000/admin  (senha: admin)")
    uvicorn.run(web.app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
