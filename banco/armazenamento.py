"""Modelos e interfaces de armazenamento.

Produção usa banco/armazenamento_pg.py (Neon). O modo local (python -m banco) é de um
usuário só e guarda os meses em dados/, como sempre fez (ArquivosMeses).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

FINAIS = {"concluida", "senha_invalida", "erro"}


@dataclass
class Usuario:
    id: int
    usuario_intranet: str
    senha_cifrada: bytes
    senha_pendente: bytes | None
    situacao: str
    historico_completo: bool = False
    criado_em: datetime | None = None


@dataclass
class Coleta:
    id: str
    usuario_id: int | None
    tipo: str
    estado: str
    progresso: str | None
    erro: str | None
    inicio: datetime
    fim: datetime | None


@dataclass
class ResumoUsuario:
    id: int
    usuario_intranet: str
    situacao: str
    historico_completo: bool
    criado_em: datetime
    meses: int
    atualizado_em: datetime | None
    ultima_coleta: Coleta | None
    tentativas: int


@dataclass
class Acao:
    id: int
    em: datetime
    acao: str
    usuario_id: int | None
    detalhe: str | None


class UsuarioJaExiste(Exception):
    pass


class RepositorioMeses(Protocol):
    def salvar_mes(self, usuario_id: int, pagina: dict, html: str) -> None: ...
    def meses(self, usuario_id: int) -> list[dict]: ...
    def tem_mes(self, usuario_id: int, ano: int, mes: int) -> bool: ...


class Armazenamento(RepositorioMeses, Protocol):
    def buscar_usuario(self, usuario_intranet: str) -> Usuario | None: ...
    def usuario(self, id: int) -> Usuario | None: ...
    def criar_usuario(self, usuario_intranet: str, senha_cifrada: bytes) -> Usuario: ...
    def definir_senha_pendente(self, id: int, senha_cifrada: bytes | None) -> None: ...
    def confirmar_senha(self, id: int, usada: bytes) -> None: ...
    def definir_situacao(self, id: int, situacao: str) -> None: ...
    def marcar_historico_completo(self, id: int) -> None: ...
    def apagar_usuario(self, id: int) -> None: ...
    def usuarios_ativos(self) -> list[Usuario]: ...
    def criar_coleta(self, usuario_id: int | None, tipo: str) -> Coleta: ...
    def atualizar_coleta(self, id: str, estado: str, progresso: str | None = None,
                         erro: str | None = None) -> None: ...
    def coleta(self, id: str) -> Coleta | None: ...
    def coleta_aberta(self, usuario_id: int, tipo: str, desde: datetime) -> Coleta | None: ...
    def coletas_abertas_antes(self, tipo: str, antes: datetime) -> list[Coleta]: ...
    def coletas_desde(self, tipo: str, desde: datetime) -> list[Coleta]: ...
    def registrar_tentativa(self, usuario_intranet: str) -> None: ...
    def tentativas_desde(self, usuario_intranet: str, desde: datetime) -> int: ...
    def apagar_tentativas(self, usuario_intranet: str) -> None: ...
    def apagar_tentativas_antes(self, antes: datetime) -> None: ...
    def ultima_atualizacao(self, usuario_id: int) -> datetime | None: ...
    def usuarios_resumo(self, desde_tentativas: datetime) -> list[ResumoUsuario]: ...
    def coletas_recentes(self, tipo: str | None = None, usuario_id: int | None = None,
                         limite: int = 50) -> list[Coleta]: ...
    def registrar_acao(self, acao: str, usuario_id: int | None = None, detalhe: str | None = None) -> None: ...
    def acoes(self, limite: int = 100) -> list[Acao]: ...
    def fechar(self) -> None: ...


class ArquivosMeses:
    """Modo local, um usuário: o usuario_id é ignorado."""

    def __init__(self, pasta: Path):
        self.pasta = pasta

    def _json(self, ano: int, mes: int) -> Path:
        return self.pasta / "meses" / f"{ano}-{mes:02d}.json"

    def salvar_mes(self, usuario_id: int, pagina: dict, html: str) -> None:
        ano, mes = pagina["ano"], pagina["mes"]
        (self.pasta / "meses").mkdir(parents=True, exist_ok=True)
        (self.pasta / "html").mkdir(parents=True, exist_ok=True)
        self._json(ano, mes).write_text(json.dumps(pagina, ensure_ascii=False, indent=1), "utf-8")
        (self.pasta / "html" / f"{ano}-{mes:02d}.html").write_text(html, "utf-8")

    def meses(self, usuario_id: int) -> list[dict]:
        pasta = self.pasta / "meses"
        if not pasta.exists():
            return []
        return [json.loads(f.read_text("utf-8")) for f in sorted(pasta.glob("*.json"))]

    def tem_mes(self, usuario_id: int, ano: int, mes: int) -> bool:
        return self._json(ano, mes).exists()
