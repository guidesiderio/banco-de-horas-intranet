"""Data e hora no fuso do Piauí. Na Vercel e na Sandbox o relógio do sistema está em UTC."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Fortaleza")


def agora() -> datetime:
    return datetime.now(FUSO)


def hoje(momento: datetime | None = None) -> date:
    return (momento or agora()).astimezone(FUSO).date()
