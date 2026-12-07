"""Ponto de entrada da Sandbox: python -m banco.worker --coleta <id> | --todos | --admin <id> --modo <m>"""
from __future__ import annotations

import argparse
import os
import sys
import time

from . import cifra, config
from .armazenamento import Armazenamento
from .coleta import ErroColeta, SenhaInvalida, coletar_intranet


def resumo_erro(e: BaseException, senha: str | None) -> str:
    texto = str(e) if isinstance(e, ErroColeta) else f"{type(e).__name__}: {e}"
    if senha:
        texto = texto.replace(senha, "***")
    return texto[:300]


def executar_entrada(arm: Armazenamento, coleta_id: str, cfg: config.Config, coletor=coletar_intranet) -> None:
    c = arm.coleta(coleta_id)
    u = arm.usuario(c.usuario_id) if c and c.usuario_id is not None else None
    if u is None:
        if c:
            arm.atualizar_coleta(coleta_id, "erro", erro="usuário não encontrado")
        return
    novo = u.situacao == "validando"
    # A senha desta entrada; outra entrada pode trocar a pendente enquanto esta roda
    usada = u.senha_pendente or u.senha_cifrada
    senha = None
    logado = False

    def desfazer() -> None:
        atual = arm.usuario(u.id)
        if atual is None:
            return
        # Cadastro ativado por outra entrada (com a senha certa) não é desta para desfazer
        if novo and (atual.situacao == "validando" or logado):
            arm.apagar_usuario(u.id)
        elif atual.senha_pendente == usada:
            arm.definir_senha_pendente(u.id, None)

    def ao_logar() -> None:
        nonlocal logado
        logado = True
        arm.confirmar_senha(u.id, usada)
        arm.atualizar_coleta(coleta_id, "coletando")

    def ao_progredir(i: int, n: int, ano: int, mes: int) -> None:
        arm.atualizar_coleta(coleta_id, "coletando", progresso=f"mês {i} de {n}")

    try:
        senha = cifra.decifrar(usada)
        arm.atualizar_coleta(coleta_id, "validando")
        coletor(u.usuario_intranet, senha, arm, u.id, "historico" if novo else "recentes", cfg,
                ao_progredir=ao_progredir, ao_logar=ao_logar)
    except SenhaInvalida:
        desfazer()
        arm.atualizar_coleta(coleta_id, "senha_invalida")
    except Exception as e:  # noqa: BLE001
        # Cadastro que falha, mesmo depois do login, é desfeito: um usuário ativo sem histórico
        # nunca o receberia, porque o lote noturno só coleta os dois últimos meses
        if novo or not logado:
            desfazer()
        arm.atualizar_coleta(coleta_id, "erro", erro=resumo_erro(e, senha))
    else:
        if novo:
            arm.marcar_historico_completo(u.id)
        arm.atualizar_coleta(coleta_id, "concluida")


# Falhas passageiras da intranet (menu ausente, ERR_SOCKET_NOT_CONNECTED) costumam sumir
# em minutos, mas em 19/11 e 05/12/2026 duraram mais que 60 s: quem falhou é coletado de
# novo em até três rodadas, cada uma depois da sua espera
ESPERAS_REPESCAGEM_S = (60, 5 * 60, 10 * 60)
# A Sandbox do lote tem no máximo 45 minutos; a primeira volta de 60 usuários leva até 25.
# Rodada ou usuário que começaria depois deste ponto fica para o lote seguinte
LIMITE_REPESCAGEM_S = 35 * 60


def executar_lote(arm: Armazenamento, cfg: config.Config, coletor=coletar_intranet,
                  parte: int = 0, partes: int = 1, dormir=time.sleep, relogio=time.monotonic) -> None:
    inicio = relogio()

    def coletar(u, coleta_id: str, ultima: bool) -> bool:
        """Coleta um usuário; devolve False se vale tentar de novo."""
        arm.atualizar_coleta(coleta_id, "coletando")
        senha = None
        try:
            senha = cifra.decifrar(u.senha_cifrada)
            # Primeira entrada que morreu depois do login (Sandbox sem tempo, por exemplo):
            # o usuário ficou ativo sem todos os meses, e o lote termina o histórico
            modo = "recentes" if u.historico_completo else "historico"
            coletor(u.usuario_intranet, senha, arm, u.id, modo, cfg)
        except SenhaInvalida:
            arm.definir_situacao(u.id, "senha_desatualizada")
            arm.atualizar_coleta(coleta_id, "senha_invalida")
        except Exception as e:  # noqa: BLE001
            arm.atualizar_coleta(coleta_id, "erro", erro=resumo_erro(e, senha))
            return ultima
        else:
            if not u.historico_completo:
                arm.marcar_historico_completo(u.id)
            arm.atualizar_coleta(coleta_id, "concluida")
        return True

    # A divisão pelo id não muda se alguém for ativado entre o cron e o início do worker
    falhas = []
    for u in [u for u in arm.usuarios_ativos() if u.id % partes == parte]:
        c = arm.criar_coleta(u.id, "cron")
        if not coletar(u, c.id, ultima=False):
            falhas.append((u, c.id))
    for rodada, espera in enumerate(ESPERAS_REPESCAGEM_S):
        if not falhas or relogio() - inicio + espera > LIMITE_REPESCAGEM_S:
            return
        ultima = rodada == len(ESPERAS_REPESCAGEM_S) - 1
        # O Neon derruba a conexão parada, e o worker só descobria na consulta seguinte, que
        # falhava e encerrava o lote: foi assim que a rodada de 10 min de 07/12 não aconteceu
        arm.fechar()
        dormir(espera)
        pendentes, falhas = falhas, []
        for u, coleta_id in pendentes:
            if relogio() - inicio > LIMITE_REPESCAGEM_S:
                return
            # Relê o usuário: pode ter sido bloqueado ou apagado durante a rodada anterior
            atual = arm.usuario(u.id)
            if atual is None or atual.situacao != "ativo":
                continue
            if not coletar(atual, coleta_id, ultima=ultima):
                falhas.append((atual, coleta_id))


def executar_admin(arm: Armazenamento, coleta_id: str, modo: str, cfg: config.Config,
                   coletor=coletar_intranet) -> None:
    """Recoleta pedida pelo painel de controle, com a senha guardada (sem senha pendente)."""
    c = arm.coleta(coleta_id)
    u = arm.usuario(c.usuario_id) if c and c.usuario_id is not None else None
    if u is None:
        if c:
            arm.atualizar_coleta(coleta_id, "erro", erro="usuário não encontrado")
        return
    # Bloqueada entre o disparo e o início da Sandbox: a conta não deve mais ser coletada
    if u.situacao == "bloqueado":
        arm.atualizar_coleta(coleta_id, "erro", erro="conta bloqueada")
        return
    arm.atualizar_coleta(coleta_id, "coletando")
    senha = None

    def ao_progredir(i: int, n: int, ano: int, mes: int) -> None:
        arm.atualizar_coleta(coleta_id, "coletando", progresso=f"mês {i} de {n}")

    try:
        senha = cifra.decifrar(u.senha_cifrada)
        coletor(u.usuario_intranet, senha, arm, u.id, modo, cfg, ao_progredir=ao_progredir)
    except SenhaInvalida:
        arm.definir_situacao(u.id, "senha_desatualizada")
        arm.atualizar_coleta(coleta_id, "erro", erro="a intranet recusou a senha guardada")
    except Exception as e:  # noqa: BLE001
        arm.atualizar_coleta(coleta_id, "erro", erro=resumo_erro(e, senha))
    else:
        if modo == "historico":
            arm.marcar_historico_completo(u.id)
        # A senha guardada voltou a funcionar; relê para não desfazer um bloqueio feito no meio
        atual = arm.usuario(u.id)
        if atual and atual.situacao == "senha_desatualizada":
            arm.definir_situacao(u.id, "ativo")
        arm.atualizar_coleta(coleta_id, "concluida")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m banco.worker")
    grupo = ap.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--coleta", help="id da coleta de entrada")
    grupo.add_argument("--todos", action="store_true", help="lote noturno")
    grupo.add_argument("--admin", help="id da coleta pedida pelo painel de controle")
    ap.add_argument("--modo", choices=["recentes", "historico"], help="modo da coleta do --admin")
    ap.add_argument("--parte", default="0/1", help="i/n: esta Sandbox coleta os usuários com id %% n == i")
    args = ap.parse_args(argv)
    if bool(args.admin) != bool(args.modo):
        ap.error("--modo acompanha --admin, e só ele")
    try:
        parte, partes = (int(x) for x in args.parte.split("/"))
    except ValueError:
        parte, partes = -1, 0
    if not 0 <= parte < partes:
        ap.error(f"--parte inválida: {args.parte}")
    try:
        cifra.verificar_chave()
    except cifra.ChaveAusente as e:
        print(e, file=sys.stderr)
        return 2
    from .armazenamento_pg import Postgres

    arm = Postgres(os.environ["DATABASE_URL"])
    cfg = config.carregar()
    try:
        if args.coleta:
            executar_entrada(arm, args.coleta, cfg)
        elif args.admin:
            executar_admin(arm, args.admin, args.modo, cfg)
        else:
            executar_lote(arm, cfg, parte=parte, partes=partes)
    finally:
        arm.fechar()
    return 0


if __name__ == "__main__":
    sys.exit(main())
