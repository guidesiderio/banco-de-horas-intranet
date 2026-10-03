"""Leitura da página "Registro Frequência" da intranet.

O parser trabalha pelo texto visível da página (rótulos como "Saldo do Mês" e o
cabeçalho "Dia / Trabalhado / Registro"), sem depender de ids ou classes CSS,
que não são conhecidos de antemão.
"""
from __future__ import annotations

import re
import unicodedata

from bs4 import BeautifulSoup

RE_DURACAO = re.compile(r"^-?\d{1,3}:\d{2}:\d{2}$")
RE_INTEIRO = re.compile(r"^\d+$")
RE_HORA = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?\b")
RE_PERIODO = re.compile(r"Registro Mensal\s*-\s*(\d{1,2})\s*/\s*(\d{4})")

RESUMO = {
    "saldo_inicial": "saldo inicial",
    "saldo_mes": "saldo do mes",
    "saldo_acumulado": "saldo acumulado",
    "meta_mensal": "meta mensal",
    "a_cumprir": "a cumprir",
    "trabalhadas": "trabalhadas",
    "presencas": "presenca(s)",
    "ausencias": "ausencia(s)",
    "em_aberto": "em aberto",
}


def normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def duracao_para_seg(texto: str) -> int:
    texto = texto.strip()
    negativo = texto.startswith("-")
    h, m, s = (int(p) for p in texto.lstrip("-").split(":"))
    total = h * 3600 + m * 60 + s
    return -total if negativo else total


def _linhas(soup: BeautifulSoup) -> list[str]:
    return [l.strip() for l in soup.get_text("\n").splitlines() if l.strip()]


def ler_resumo(soup: BeautifulSoup) -> dict:
    linhas = _linhas(soup)
    norm = [normalizar(l) for l in linhas]
    resumo: dict = {}
    for chave, rotulo in RESUMO.items():
        for i, n in enumerate(norm):
            if n.rstrip(" ?") != rotulo:
                continue
            # O valor é a próxima linha com cara de duração ou número
            for valor in linhas[i + 1 : i + 4]:
                if RE_DURACAO.match(valor):
                    resumo[chave] = duracao_para_seg(valor)
                    break
                if RE_INTEIRO.match(valor):
                    resumo[chave] = int(valor)
                    break
            if chave in resumo:
                break
    return resumo


def _tabela_diaria(soup: BeautifulSoup):
    for tabela in soup.find_all("table"):
        primeira = tabela.find("tr")
        if not primeira:
            continue
        cab = normalizar(primeira.get_text(" "))
        if "dia" in cab and "trabalhado" in cab and "registro" in cab:
            return tabela
    return None


def _horarios(celula) -> list[int]:
    """Horários de batida da célula "Registro", em segundos desde 00:00."""
    vistos = []
    for m in RE_HORA.finditer(celula.get_text(" ")):
        h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
        vistos.append(h * 3600 + mi * 60 + s)
    return sorted(vistos)


def ler_dias(soup: BeautifulSoup) -> list[dict]:
    tabela = _tabela_diaria(soup)
    if tabela is None:
        return []
    dias = []
    for tr in tabela.find_all("tr"):
        tds = tr.find_all("td", recursive=False) or tr.find_all("td")
        if len(tds) < 3:
            continue
        cab = tds[0].get_text(" ", strip=True).split()
        if not cab or not cab[0].isdigit():
            continue
        dia = int(cab[0])
        semana = cab[1] if len(cab) > 1 else ""
        trab_txt = tds[1].get_text(" ", strip=True)
        m = re.search(r"-?\d{1,3}:\d{2}:\d{2}", trab_txt)
        em_aberto = "aberto" in normalizar(trab_txt)
        info = tds[3].get_text(" ", strip=True) if len(tds) > 3 else ""
        dias.append(
            {
                "dia": dia,
                "semana": semana,
                "trabalhado_sistema": duracao_para_seg(m.group(0)) if m else 0,
                "em_aberto": em_aberto,
                "batidas": _horarios(tds[2]),
                "info": info,
            }
        )
    dias.sort(key=lambda d: d["dia"])
    return dias


def ler_periodo(soup: BeautifulSoup) -> tuple[int, int] | None:
    m = RE_PERIODO.search(soup.get_text(" "))
    if not m:
        return None
    return int(m.group(2)), int(m.group(1))


def ler_pagina(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    periodo = ler_periodo(soup)
    return {
        "ano": periodo[0] if periodo else None,
        "mes": periodo[1] if periodo else None,
        "resumo": ler_resumo(soup),
        "dias": ler_dias(soup),
    }
