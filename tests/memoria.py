"""Armazenamento em memória (testes e scripts/dev_web.py) e disparador falso."""
from __future__ import annotations

import copy
import uuid
from dataclasses import replace
from datetime import datetime, timezone

from banco.armazenamento import FINAIS, Acao, Coleta, ResumoUsuario, Usuario, UsuarioJaExiste


def _agora() -> datetime:
    return datetime.now(timezone.utc)


class Memoria:
    def __init__(self):
        self.usuarios: dict[int, Usuario] = {}
        self.coletas: dict[str, Coleta] = {}
        self.tentativas: list[tuple[str, datetime]] = []
        self._meses: dict[tuple[int, str], tuple[dict, str, datetime]] = {}
        self._proximo = 1
        self.acoes_admin: list[Acao] = []
        self.fechamentos = 0

    # meses
    def salvar_mes(self, usuario_id, pagina, html):
        chave = (usuario_id, f"{pagina['ano']}-{pagina['mes']:02d}")
        self._meses[chave] = (copy.deepcopy(pagina), html, _agora())

    def meses(self, usuario_id):
        return [copy.deepcopy(p) for (u, _), (p, _, _) in sorted(self._meses.items()) if u == usuario_id]

    def tem_mes(self, usuario_id, ano, mes):
        return (usuario_id, f"{ano}-{mes:02d}") in self._meses

    def ultima_atualizacao(self, usuario_id):
        datas = [quando for (u, _), (_, _, quando) in self._meses.items() if u == usuario_id]
        return max(datas) if datas else None

    # usuários
    def buscar_usuario(self, usuario_intranet):
        return next((replace(u) for u in self.usuarios.values() if u.usuario_intranet == usuario_intranet), None)

    def usuario(self, id):
        return replace(self.usuarios[id]) if id in self.usuarios else None

    def criar_usuario(self, usuario_intranet, senha_cifrada):
        if self.buscar_usuario(usuario_intranet):
            raise UsuarioJaExiste(usuario_intranet)
        u = Usuario(self._proximo, usuario_intranet, bytes(senha_cifrada), None, "validando",
                    criado_em=_agora())
        self.usuarios[u.id] = u
        self._proximo += 1
        return replace(u)

    def definir_senha_pendente(self, id, senha_cifrada):
        self.usuarios[id].senha_pendente = senha_cifrada

    def confirmar_senha(self, id, usada):
        u = self.usuarios[id]
        u.senha_cifrada = usada
        if u.senha_pendente == usada:
            u.senha_pendente = None
        u.situacao = "ativo"

    def definir_situacao(self, id, situacao):
        self.usuarios[id].situacao = situacao

    def marcar_historico_completo(self, id):
        self.usuarios[id].historico_completo = True

    def apagar_usuario(self, id):
        self.usuarios.pop(id, None)
        for chave in [k for k in self._meses if k[0] == id]:
            del self._meses[chave]
        for c in self.coletas.values():
            if c.usuario_id == id:
                c.usuario_id = None

    def usuarios_ativos(self):
        return [replace(u) for u in sorted(self.usuarios.values(), key=lambda u: u.id) if u.situacao == "ativo"]

    # coletas
    def criar_coleta(self, usuario_id, tipo):
        c = Coleta(str(uuid.uuid4()), usuario_id, tipo, "pendente", None, None, _agora(), None)
        self.coletas[c.id] = c
        return replace(c)

    def atualizar_coleta(self, id, estado, progresso=None, erro=None):
        c = self.coletas[id]
        c.estado = estado
        if progresso is not None:
            c.progresso = progresso
        if erro is not None:
            c.erro = erro
        if estado in FINAIS:
            c.fim = _agora()

    def coleta(self, id):
        return replace(self.coletas[id]) if id in self.coletas else None

    def coleta_aberta(self, usuario_id, tipo, desde):
        abertas = [c for c in self.coletas.values()
                   if c.usuario_id == usuario_id and c.tipo == tipo
                   and c.estado not in FINAIS and c.inicio >= desde]
        return replace(max(abertas, key=lambda c: c.inicio)) if abertas else None

    def coletas_abertas_antes(self, tipo, antes):
        return [replace(c) for c in sorted(self.coletas.values(), key=lambda c: c.inicio)
                if c.tipo == tipo and c.estado not in FINAIS and c.inicio < antes]

    def coletas_desde(self, tipo, desde):
        return [replace(c) for c in sorted(self.coletas.values(), key=lambda c: c.inicio)
                if c.tipo == tipo and c.inicio >= desde]

    def coletas_recentes(self, tipo=None, usuario_id=None, limite=50):
        # sorted é estável: com o mesmo início, a criada depois vem primeiro depois do reversed
        todas = reversed(sorted(self.coletas.values(), key=lambda c: c.inicio))
        filtradas = [replace(c) for c in todas
                     if (tipo is None or c.tipo == tipo) and (usuario_id is None or c.usuario_id == usuario_id)]
        return filtradas[:limite]

    def usuarios_resumo(self, desde_tentativas):
        saida = []
        for u in sorted(self.usuarios.values(), key=lambda u: u.id):
            datas = [quando for (dono, _), (_, _, quando) in self._meses.items() if dono == u.id]
            recentes = self.coletas_recentes(usuario_id=u.id, limite=1)
            saida.append(ResumoUsuario(
                u.id, u.usuario_intranet, u.situacao, u.historico_completo, u.criado_em,
                len(datas), max(datas) if datas else None, recentes[0] if recentes else None,
                self.tentativas_desde(u.usuario_intranet, desde_tentativas)))
        return saida

    # ações do administrador
    def registrar_acao(self, acao, usuario_id=None, detalhe=None):
        self.acoes_admin.append(Acao(len(self.acoes_admin) + 1, _agora(), acao, usuario_id, detalhe))

    def acoes(self, limite=100):
        return [replace(a) for a in reversed(self.acoes_admin)][:limite]

    def fechar(self):
        self.fechamentos += 1

    # tentativas
    def registrar_tentativa(self, usuario_intranet):
        self.tentativas.append((usuario_intranet, _agora()))

    def tentativas_desde(self, usuario_intranet, desde):
        return sum(1 for nome, em in self.tentativas if nome == usuario_intranet and em >= desde)

    def apagar_tentativas(self, usuario_intranet):
        self.tentativas = [(nome, em) for nome, em in self.tentativas if nome != usuario_intranet]

    def apagar_tentativas_antes(self, antes):
        self.tentativas = [(nome, em) for nome, em in self.tentativas if em >= antes]


class DisparadorFalso:
    def __init__(self):
        self.chamadas: list[tuple[list[str], int]] = []
        self.falhar = False

    def disparar(self, args: list[str], minutos: int) -> None:
        if self.falhar:
            raise RuntimeError("sandbox indisponível")
        self.chamadas.append((list(args), minutos))
