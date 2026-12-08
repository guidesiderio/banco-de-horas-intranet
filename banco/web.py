"""API do SaaS: entrada, sessão, dados, estado da coleta e cron. Serve também o dashboard."""
from __future__ import annotations

import contextvars
import hmac
import math
import os
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel

from . import alerta, cifra, config
from .armazenamento import FINAIS, Armazenamento, Coleta, UsuarioJaExiste
from .calculo import consolidar
from .sandbox import MINUTOS_MAXIMOS, Disparador

COOKIE = "sessao"
VALIDADE = 30 * 24 * 3600
MAX_TENTATIVAS = 3
JANELA_TENTATIVAS = timedelta(hours=1)
COLETA_REAPROVEITADA = timedelta(minutes=10)
REENVIO_S = 15
COLETA_ABANDONADA = timedelta(minutes=15)
MINUTOS_ENTRADA = 15
BLOQUEADA = "Conta bloqueada. Fale com o responsável pelo serviço."
CADASTRO_FECHADO = "Cadastro fechado para novos usuários."
# O lote coleta um usuário por vez, 17 a 25 s cada (produção, 2026-10-03). Com 60 usuários
# por Sandbox, uma parte leva até 25 minutos, abaixo do teto de 45 do Hobby, que também
# limita a 10 Sandboxes simultâneas
USUARIOS_POR_PARTE = 60
PARTES_MAXIMAS = 10

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def armazenamento() -> Iterator[Armazenamento]:
    from .armazenamento_pg import Postgres

    arm = Postgres(os.environ["DATABASE_URL"])
    try:
        yield arm
    finally:
        arm.fechar()


def disparador() -> Disparador:
    from .sandbox import DisparadorSandbox

    return DisparadorSandbox.do_ambiente()


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _assinador() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(os.environ["CHAVE_SESSAO"], salt="sessao")


def _abrir_sessao(resp: Response, usuario_id: int) -> None:
    resp.set_cookie(COOKIE, _assinador().dumps(usuario_id), max_age=VALIDADE,
                    httponly=True, secure=True, samesite="lax")


def _fechar_sessao(resp: Response) -> None:
    resp.delete_cookie(COOKIE, httponly=True, secure=True, samesite="lax")


def _usuario_da_sessao(req: Request, arm: Armazenamento):
    token = req.cookies.get(COOKIE)
    if not token:
        return None
    try:
        usuario_id = _assinador().loads(token, max_age=VALIDADE)
    except BadSignature:
        return None
    return arm.usuario(usuario_id)


def cadastro_aberto() -> bool:
    """Contas novas só com CADASTRO_ABERTO=1. Fechado, o serviço não guarda senha de quem
    ainda não tem conta; quem já tem continua entrando e trocando a senha."""
    return os.getenv("CADASTRO_ABERTO", "") == "1"


def _erro(status: int, mensagem: str, fechar: bool = False) -> JSONResponse:
    resp = JSONResponse({"erro": mensagem}, status_code=status)
    if fechar:
        _fechar_sessao(resp)
    return resp


class Entrada(BaseModel):
    usuario: str
    senha: str


@app.post("/api/entrar")
def entrar(dados: Entrada, arm: Armazenamento = Depends(armazenamento),
           disp: Disparador = Depends(disparador)):
    nome, senha = dados.usuario.strip(), dados.senha
    if not nome or not senha:
        return _erro(400, "Informe usuário e senha da intranet.")
    u = arm.buscar_usuario(nome)
    # Antes de tudo: bloqueio não gasta tentativa nem abre Sandbox, com qualquer senha
    if u and u.situacao == "bloqueado":
        return _erro(403, BLOQUEADA)
    # Antes de registrar a tentativa: com o cadastro fechado, nenhum login novo fica guardado
    if u is None and not cadastro_aberto():
        return _erro(403, CADASTRO_FECHADO)
    if u and u.situacao == "ativo" and cifra.senha_confere(senha, u.senha_cifrada):
        resp = JSONResponse({"ok": True})
        _abrir_sessao(resp, u.id)
        return resp
    if u:
        aberta = arm.coleta_aberta(u.id, "entrada", _agora() - COLETA_REAPROVEITADA)
        if aberta:
            # Só quem digitou a mesma senha recebe o id: ele dá acesso à sessão da conta
            if cifra.senha_confere(senha, u.senha_pendente or u.senha_cifrada):
                return JSONResponse({"coleta_id": aberta.id}, status_code=202)
            # A tela reenvia sozinha; o 409 sai antes de registrar a tentativa, então
            # esperar não gasta o limite. aguardar_s é o pior caso (worker morto)
            limite = aberta.inicio + COLETA_REAPROVEITADA - _agora()
            return JSONResponse(
                {"erro": "Já existe uma conferência em andamento para este usuário.",
                 "aguardar_s": max(REENVIO_S, int(limite.total_seconds()))},
                status_code=409, headers={"Retry-After": str(REENVIO_S)})
    if arm.tentativas_desde(nome, _agora() - JANELA_TENTATIVAS) >= MAX_TENTATIVAS:
        return _erro(429, "Muitas tentativas para este usuário. Espere uma hora e tente de novo.")
    arm.registrar_tentativa(nome)
    token = cifra.cifrar(senha)
    novo = u is None
    if novo:
        try:
            u = arm.criar_usuario(nome, token)
        except UsuarioJaExiste:
            novo = False
            u = arm.buscar_usuario(nome)
            arm.definir_senha_pendente(u.id, token)
    else:
        arm.definir_senha_pendente(u.id, token)
    coleta = arm.criar_coleta(u.id, "entrada")
    try:
        disp.disparar(["--coleta", coleta.id], MINUTOS_ENTRADA)
    except Exception:  # noqa: BLE001
        arm.atualizar_coleta(coleta.id, "erro", erro="o coletor não iniciou")
        if novo:
            arm.apagar_usuario(u.id)
        else:
            arm.definir_senha_pendente(u.id, None)
        return _erro(503, "Não consegui iniciar a coleta agora. Tente de novo em alguns minutos.")
    return JSONResponse({"coleta_id": coleta.id}, status_code=202)


def _encerrar_abandonada(arm: Armazenamento, c: Coleta) -> None:
    """Faz o que o worker faria ao falhar, para a entrada cujo worker morreu."""
    arm.atualizar_coleta(c.id, "erro", erro="a coleta parou de responder")
    u = arm.usuario(c.usuario_id) if c.usuario_id is not None else None
    # Uma entrada mais nova do mesmo usuário ainda usa o cadastro e a senha pendente
    if u is None or arm.coleta_aberta(u.id, "entrada", _agora() - COLETA_ABANDONADA):
        return
    if u.situacao == "validando":
        arm.apagar_usuario(u.id)
    elif c.estado in ("pendente", "validando"):
        # Troca de senha que não chegou ao login: a senha nova nunca foi conferida
        arm.definir_senha_pendente(u.id, None)


def encerrar_abandonadas(arm: Armazenamento) -> int:
    abandonadas = arm.coletas_abertas_antes("entrada", _agora() - COLETA_ABANDONADA)
    for c in abandonadas:
        _encerrar_abandonada(arm, c)
    return len(abandonadas)


@app.get("/api/coleta/{coleta_id}")
def estado_coleta(coleta_id: str, arm: Armazenamento = Depends(armazenamento)):
    c = arm.coleta(coleta_id)
    if c is None or c.tipo != "entrada":
        return _erro(404, "Coleta não encontrada.")
    if c.estado not in FINAIS and c.inicio < _agora() - COLETA_ABANDONADA:
        _encerrar_abandonada(arm, c)
        c = arm.coleta(c.id)
    resp = JSONResponse({"estado": c.estado, "progresso": c.progresso, "erro": c.erro})
    if c.estado in ("coletando", "concluida") and c.usuario_id is not None:
        _abrir_sessao(resp, c.usuario_id)
    return resp


def corpo_dados(arm: Armazenamento, u) -> dict:
    corpo = consolidar(arm.meses(u.id))
    quando = arm.ultima_atualizacao(u.id)
    corpo["atualizado_em"] = quando.isoformat() if quando else None
    corpo["situacao"] = u.situacao
    corpo["usuario"] = u.usuario_intranet
    return corpo


@app.get("/api/dados")
def dados(req: Request, arm: Armazenamento = Depends(armazenamento)):
    u = _usuario_da_sessao(req, arm)
    if u is None:
        return _erro(401, "Entre com sua conta da intranet.", fechar=True)
    if u.situacao == "bloqueado":
        return _erro(403, BLOQUEADA, fechar=True)
    return corpo_dados(arm, u)


@app.post("/api/sair")
def sair():
    resp = JSONResponse({"ok": True})
    _fechar_sessao(resp)
    return resp


@app.delete("/api/conta")
def excluir_conta(req: Request, arm: Armazenamento = Depends(armazenamento)):
    u = _usuario_da_sessao(req, arm)
    if u is None:
        return _erro(401, "Entre com sua conta da intranet.", fechar=True)
    arm.apagar_usuario(u.id)
    # Só aqui, e não em apagar_usuario: o cadastro desfeito por senha errada mantém o limite
    arm.apagar_tentativas(u.usuario_intranet)
    resp = JSONResponse({"ok": True})
    _fechar_sessao(resp)
    return resp


def _cron_autorizado(req: Request) -> bool:
    segredo = os.getenv("CRON_SECRET", "")
    recebido = req.headers.get("authorization", "")
    return bool(segredo) and hmac.compare_digest(recebido.encode(), f"Bearer {segredo}".encode())


def disparar_lote(arm: Armazenamento, disp: Disparador) -> dict:
    """O lote de todos os usuários; disparado pelo painel de controle ou por /api/cron."""
    # Fora da janela, a tentativa já não conta para o limite; guardá-la só reteria o login
    arm.apagar_tentativas_antes(_agora() - JANELA_TENTATIVAS)
    # Sem isso, quem fechou a aba na primeira entrada ficaria como "validando" até alguém
    # consultar aquela coleta, o que pode não acontecer nunca
    encerrar_abandonadas(arm)
    ativos = len(arm.usuarios_ativos())
    registro = arm.criar_coleta(None, "cron")
    if ativos == 0:
        arm.atualizar_coleta(registro.id, "concluida", progresso="nenhum usuário ativo")
        return {"ok": True, "usuarios": 0, "partes": 0}
    partes = min(PARTES_MAXIMAS, math.ceil(ativos / USUARIOS_POR_PARTE))
    # Sempre o teto: a repescagem do worker (1, 5 e 10 minutos) conta com até 35 minutos.
    # Com 10 + 3 por usuário, a Sandbox de 1 usuário durava 13 minutos e morria antes da
    # terceira rodada (alerta de 2026-12-06). O teto não custa mais: o worker desliga a
    # Sandbox ao terminar
    minutos = MINUTOS_MAXIMOS
    args = [["--todos"] if partes == 1 else ["--todos", "--parte", f"{i}/{partes}"] for i in range(partes)]

    def disparar(a: list[str]) -> str | None:
        try:
            disp.disparar(a, minutos)
        except Exception as e:  # noqa: BLE001
            return type(e).__name__
        return None

    # Em paralelo: cada disparo leva alguns segundos e a função tem 60 s (vercel.json).
    # As threads do pool não herdam as ContextVar da requisição, e é numa delas que o SDK
    # da Vercel guarda o cabeçalho x-vercel-oidc-token; sem copiar o contexto, todo disparo
    # do lote falhava com SandboxCredentialsError (alertas de 2026-10-05 e 2026-10-06)
    with ThreadPoolExecutor(max_workers=partes) as ex:
        futuros = [ex.submit(contextvars.copy_context().run, disparar, a) for a in args]
        falhas = [(i, nome) for i, f in enumerate(futuros) if (nome := f.result())]
    enviados = f"{ativos} usuários enviados ao coletor" + (f" em {partes} partes" if partes > 1 else "")
    if falhas:
        quais = ", ".join(f"parte {i + 1}: {nome}" for i, nome in falhas)
        erro = f"o coletor não iniciou em {len(falhas)} de {partes} partes ({quais})"
        arm.atualizar_coleta(registro.id, "erro", erro=erro)
        return {"ok": False, "erro": erro}
    arm.atualizar_coleta(registro.id, "concluida", progresso=enviados)
    return {"ok": True, "usuarios": ativos, "partes": partes}


@app.get("/api/cron")
def cron(req: Request, arm: Armazenamento = Depends(armazenamento),
         disp: Disparador = Depends(disparador)):
    if not _cron_autorizado(req):
        return _erro(401, "não autorizado")
    r = disparar_lote(arm, disp)
    return r if r["ok"] else _erro(503, "o coletor não iniciou")


def avisar_por_email(problemas: list[str]) -> str:
    """Manda os problemas para ALERTA_EMAIL. Levanta a exceção do envio se o Resend falhar."""
    chave, destino = os.getenv("RESEND_API_KEY", ""), os.getenv("ALERTA_EMAIL", "")
    if not problemas:
        return "não precisou"
    if not (chave and destino):
        return "sem configuração"
    alerta.enviar(problemas, chave, destino)
    return "enviado"


@app.get("/api/conferir-lote")
def conferir_lote(req: Request, teste: bool = False, arm: Armazenamento = Depends(armazenamento)):
    if not _cron_autorizado(req):
        return _erro(401, "não autorizado")
    # ?teste=1 manda um e-mail mesmo sem falha, para conferir RESEND_API_KEY e ALERTA_EMAIL
    problemas = [alerta.TESTE] if teste else alerta.problemas_do_lote(arm, _agora())
    try:
        email = avisar_por_email(problemas)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"ok": False, "problemas": problemas, "email": f"falhou: {type(e).__name__}"},
                            status_code=502)
    return {"ok": True, "problemas": problemas, "email": email}


@app.get("/admin", include_in_schema=False)
# O mount estático também serviria o arquivo por este caminho, sem a variável e com cache
@app.get("/admin.html", include_in_schema=False)
def pagina_admin():
    if not os.getenv("ADMIN_SENHA_HASH"):
        return _erro(404, "Not Found")
    return FileResponse(config.RAIZ / "dashboard" / "admin.html", headers={"Cache-Control": "no-store"})


def ligar_admin(admin) -> None:
    """Chamada no fim de admin.py. O mount do dashboard vem por último: ele responde a qualquer
    caminho, e uma rota incluída depois dele nunca seria alcançada."""
    app.add_exception_handler(admin.Recusa, admin.tratar_recusa)
    app.include_router(admin.publicas)
    app.include_router(admin.rotas)
    app.mount("/", StaticFiles(directory=str(config.RAIZ / "dashboard"), html=True), name="dashboard")


# Importado aqui, depois de todas as definições: admin.py usa as dependências deste módulo e,
# ao terminar de carregar, chama ligar_admin. Se admin.py for importado primeiro, este import
# devolve o módulo pela metade e a ligação acontece quando ele terminar
from . import admin  # noqa: E402, F401
