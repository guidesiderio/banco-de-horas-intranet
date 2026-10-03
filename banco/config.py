from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
DEBUG = RAIZ / "debug"
SERVICO_COFRE = "banco-de-horas-intranet"

load_dotenv(RAIZ / ".env")

DEBUG_ATIVO = os.getenv("DEBUG") == "1"


@dataclass
class Config:
    login_url: str
    frequencia_url: str
    inicio: tuple[int, int]
    mostrar_navegador: bool
    porta: int


def carregar() -> Config:
    ano, mes = os.getenv("INICIO_ESTAGIO", "2026-01").split("-")
    return Config(
        login_url=os.getenv("INTRANET_LOGIN_URL", "").strip(),
        frequencia_url=os.getenv("INTRANET_FREQUENCIA_URL", "").strip(),
        inicio=(int(ano), int(mes)),
        mostrar_navegador=os.getenv("MOSTRAR_NAVEGADOR", "0") == "1",
        porta=int(os.getenv("PORTA", "8765")),
    )


def salvar_credenciais(usuario: str, senha: str) -> None:
    import keyring

    keyring.set_password(SERVICO_COFRE, "usuario", usuario)
    keyring.set_password(SERVICO_COFRE, "senha", senha)


def credenciais() -> tuple[str, str]:
    usuario = os.getenv("INTRANET_USUARIO")
    senha = os.getenv("INTRANET_SENHA")
    if usuario and senha:
        return usuario, senha
    try:
        import keyring

        usuario = keyring.get_password(SERVICO_COFRE, "usuario")
        senha = keyring.get_password(SERVICO_COFRE, "senha")
    except Exception:
        usuario = senha = None
    if not (usuario and senha):
        raise SystemExit("Credenciais não encontradas. Rode: python -m banco configurar")
    return usuario, senha
