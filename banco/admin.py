"""Painel de controle do administrador: senha própria, cookie separado e ações registradas.

A senha fica só como hash (scrypt) em ADMIN_SENHA_HASH; sem a variável, o painel não existe
(todas as rotas respondem 404). O cookie "admin" vale 12 horas e só vai junto em /api/admin.
"""
from __future__ import annotations

import base64
import binascii
import getpass
import hashlib
import hmac
import os
import secrets
import sys
from collections import Counter
from dataclasses import asdict
from datetime import timedelta

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel

from . import alerta, web
from .armazenamento import Armazenamento

COOKIE = "admin"
CAMINHO = "/api/admin"
VALIDADE = 12 * 3600
# Logins da intranet não começam por "#", então a chave não colide com nenhum
CHAVE_TENTATIVAS = "#admin"
MAX_TENTATIVAS = 5
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1


def gerar_hash(senha: str) -> str:
    sal = secrets.token_bytes(16)
    h = hashlib.scrypt(senha.encode(), salt=sal, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    b64 = lambda x: base64.b64encode(x).decode()  # noqa: E731
    return f"scrypt:{SCRYPT_N}:{SCRYPT_R}:{SCRYPT_P}:{b64(sal)}:{b64(h)}"


def senha_confere(senha: str, guardado: str) -> bool:
    try:
        nome, n, r, p, sal, h = guardado.split(":")
        if nome != "scrypt":
            return False
        esperado = base64.b64decode(h, validate=True)
        calculado = hashlib.scrypt(senha.encode(), salt=base64.b64decode(sal, validate=True),
                                   n=int(n), r=int(r), p=int(p), dklen=len(esperado))
    except (ValueError, binascii.Error):
        # Valor colado pela metade na Vercel: trata como senha errada, nunca como erro 500
        return False
    return hmac.compare_digest(calculado, esperado)


class Recusa(Exception):
    def __init__(self, status: int, mensagem: str):
        super().__init__(mensagem)
        self.status, self.mensagem = status, mensagem


def tratar_recusa(req: Request, e: Recusa) -> JSONResponse:
    return JSONResponse({"erro": e.mensagem}, status_code=e.status)


def _erro(status: int, mensagem: str) -> JSONResponse:
    return JSONResponse({"erro": mensagem}, status_code=status)


def _assinador() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(os.environ["CHAVE_SESSAO"], salt="admin")


def ligado() -> None:
    if not os.getenv("ADMIN_SENHA_HASH"):
        raise Recusa(404, "Not Found")


def admin_logado(req: Request, _: None = Depends(ligado)) -> None:
    try:
        _assinador().loads(req.cookies.get(COOKIE) or "", max_age=VALIDADE)
    except BadSignature:
        raise Recusa(401, "Entre com a senha do administrador.") from None


publicas = APIRouter(prefix=CAMINHO, dependencies=[Depends(ligado)])
rotas = APIRouter(prefix=CAMINHO, dependencies=[Depends(admin_logado)])


class Senha(BaseModel):
    senha: str


@publicas.post("/entrar")
def entrar(dados: Senha, arm: Armazenamento = Depends(web.armazenamento)):
    if arm.tentativas_desde(CHAVE_TENTATIVAS, web._agora() - web.JANELA_TENTATIVAS) >= MAX_TENTATIVAS:
        return _erro(429, "Muitas tentativas. Espere uma hora e tente de novo.")
    if not senha_confere(dados.senha, os.environ["ADMIN_SENHA_HASH"]):
        arm.registrar_tentativa(CHAVE_TENTATIVAS)
        return _erro(401, "Senha incorreta.")
    arm.registrar_acao("entrar")
    resp = JSONResponse({"ok": True})
    resp.set_cookie(COOKIE, _assinador().dumps("admin"), max_age=VALIDADE, path=CAMINHO,
                    httponly=True, secure=True, samesite="strict")
    return resp


@rotas.post("/sair")
def sair(arm: Armazenamento = Depends(web.armazenamento)):
    arm.registrar_acao("sair")
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE, path=CAMINHO, httponly=True, secure=True, samesite="strict")
    return resp


def _usuario_ou_404(arm: Armazenamento, id: int):
    u = arm.usuario(id)
    if u is None:
        raise Recusa(404, "Usuário não encontrado.")
    return u


@rotas.get("/resumo")
def resumo(arm: Armazenamento = Depends(web.armazenamento)):
    agora = web._agora()
    usuarios = arm.usuarios_resumo(agora - web.JANELA_TENTATIVAS)
    # A linha do disparo do lote é a coleta "cron" sem usuário
    disparos = [c for c in arm.coletas_desde("cron", agora - timedelta(days=7)) if c.usuario_id is None]
    return {
        "usuarios": len(usuarios),
        "por_situacao": dict(Counter(u.situacao for u in usuarios)),
        "ultimo_lote": asdict(disparos[-1]) if disparos else None,
        "problemas": alerta.problemas_do_lote(arm, agora),
    }


@rotas.get("/usuarios")
def usuarios(arm: Armazenamento = Depends(web.armazenamento)):
    return [asdict(u) for u in arm.usuarios_resumo(web._agora() - web.JANELA_TENTATIVAS)]


@rotas.get("/coletas")
def coletas(tipo: str | None = None, usuario_id: int | None = None,
            limite: int = Query(50, ge=1, le=200), arm: Armazenamento = Depends(web.armazenamento)):
    return [asdict(c) for c in arm.coletas_recentes(tipo, usuario_id, limite)]


@rotas.get("/coletas/{coleta_id}")
def coleta(coleta_id: str, arm: Armazenamento = Depends(web.armazenamento)):
    c = arm.coleta(coleta_id)
    if c is None:
        return _erro(404, "Coleta não encontrada.")
    return asdict(c)


@rotas.get("/usuarios/{id}/dados")
def dados_do_usuario(id: int, arm: Armazenamento = Depends(web.armazenamento)):
    return web.corpo_dados(arm, _usuario_ou_404(arm, id))


@rotas.get("/acoes")
def acoes(arm: Armazenamento = Depends(web.armazenamento)):
    return [asdict(a) for a in arm.acoes(100)]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv != ["gerar-hash"]:
        print("Uso: python -m banco.admin gerar-hash", file=sys.stderr)
        return 2
    senha = getpass.getpass("Senha do administrador: ")
    if len(senha) < 12:
        print("Use pelo menos 12 caracteres.", file=sys.stderr)
        return 1
    if getpass.getpass("Repita a senha: ") != senha:
        print("As senhas não conferem.", file=sys.stderr)
        return 1
    print("Cadastre na Vercel (produção) a variável ADMIN_SENHA_HASH com o valor:")
    print(gerar_hash(senha))
    return 0


if __name__ != "__main__":  # rodando como script, banco.admin já foi ligado pelo import de web
    web.ligar_admin(sys.modules[__name__])


if __name__ == "__main__":
    sys.exit(main())
