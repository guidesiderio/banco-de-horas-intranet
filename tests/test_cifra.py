import pytest
from cryptography.fernet import InvalidToken

from banco import cifra


@pytest.fixture
def chave(monkeypatch):
    k = cifra.gerar_chave()
    monkeypatch.setenv("CHAVE_CIFRA", k)
    return k


def test_ida_e_volta(chave):
    token = cifra.cifrar("s3nh@ çã")
    assert b"s3nh@" not in token
    assert cifra.decifrar(token) == "s3nh@ çã"


def test_chave_errada_falha(chave):
    token = cifra.cifrar("x")
    with pytest.raises(InvalidToken):
        cifra.decifrar(token, chave=cifra.gerar_chave())


def test_senha_confere(chave):
    token = cifra.cifrar("certa")
    assert cifra.senha_confere("certa", token)
    assert not cifra.senha_confere("errada", token)


def test_senha_de_outra_chave_nao_confere(chave):
    token = cifra.cifrar("certa", chave=cifra.gerar_chave())
    assert not cifra.senha_confere("certa", token)


def test_chave_ausente_impede_inicio(monkeypatch):
    monkeypatch.delenv("CHAVE_CIFRA", raising=False)
    with pytest.raises(cifra.ChaveAusente):
        cifra.verificar_chave()
