"""Senha da intranet cifrada com Fernet. A chave fica em CHAVE_CIFRA, nunca no banco."""
from __future__ import annotations

import hmac
import os

from cryptography.fernet import Fernet, InvalidToken


class ChaveAusente(RuntimeError):
    pass


def gerar_chave() -> str:
    return Fernet.generate_key().decode()


def _fernet(chave: str | None = None) -> Fernet:
    chave = chave or os.getenv("CHAVE_CIFRA")
    if not chave:
        raise ChaveAusente("Defina CHAVE_CIFRA (gere com: python -c \"from banco.cifra import gerar_chave; print(gerar_chave())\")")
    return Fernet(chave.encode())


def verificar_chave() -> None:
    _fernet()


def cifrar(senha: str, chave: str | None = None) -> bytes:
    return _fernet(chave).encrypt(senha.encode("utf-8"))


def decifrar(token: bytes, chave: str | None = None) -> str:
    return _fernet(chave).decrypt(bytes(token)).decode("utf-8")


def senha_confere(senha: str, token: bytes, chave: str | None = None) -> bool:
    # Senha cifrada com uma CHAVE_CIFRA anterior não confere: o login segue para a
    # validação na intranet, que grava a senha de novo com a chave atual
    try:
        guardada = decifrar(token, chave)
    except InvalidToken:
        return False
    return hmac.compare_digest(guardada.encode("utf-8"), senha.encode("utf-8"))
