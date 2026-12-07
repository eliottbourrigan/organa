"""Gabarits Jinja, assets versionnés, filtres d'affichage."""

import hashlib
from datetime import date, datetime
from functools import cache
from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates

from app import config, people

APP = Path(__file__).resolve().parent
STATIC = APP / "static"
templates = Jinja2Templates(directory=APP / "templates")

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


@cache
def _version(path: str) -> str:
    return hashlib.md5((STATIC / path).read_bytes()).hexdigest()[:10]


def static(path: str) -> str:
    """URL d'un fichier statique avec empreinte : servi avec Cache-Control immutable (1 an)."""
    return f"/static/{path}?v={_version(path)}"


def date_fr(value: date | datetime | str) -> str:
    """« Aujourd'hui », « Hier », « Demain », sinon « Lundi 24 nov. »."""
    d = date.fromisoformat(value[:10]) if isinstance(value, str) else value
    d = d.date() if isinstance(d, datetime) else d
    delta = (d - datetime.now(config.TZ).date()).days
    if delta in (-1, 0, 1):
        return {-1: "Hier", 0: "Aujourd'hui", 1: "Demain"}[delta]
    return f"{JOURS[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]}"


def days(value: float | None) -> str:
    """2.5 → « 2,5 », 3.0 → « 3 »."""
    return "–" if value is None else f"{value:g}".replace(".", ",")


def euros(cents: int) -> str:
    return f"{cents / 100:,.2f} €".replace(",", " ").replace(".", ",")


def short_date(value: date | str) -> str:
    d = date.fromisoformat(value[:10]) if isinstance(value, str) else value
    return f"{d.day} {MOIS[d.month - 1]}"


def segments(limit: float | None, *parts: tuple[float, str]) -> list[tuple[str, str]]:
    """Jauge en jours : un segment par jour, chaque moitié prend la classe de la part qui la remplit.

    parts = ((jours, classe), …) dans l'ordre ; au-delà de la limite, les moitiés passent en « is-over ».
    """
    halves = [cls for days, cls in parts for _ in range(round(days * 2))]
    total = max(round((limit or 0) * 2), len(halves))
    total += total % 2  # un jour entier par segment
    if limit:
        halves = [cls if i < limit * 2 else "is-over" for i, cls in enumerate(halves)]
    halves += [""] * (total - len(halves))
    return [(halves[i], halves[i + 1]) for i in range(0, total, 2)]


templates.env.globals.update(static=static, config=config, tone_for=people.tone_for, segments=segments)
templates.env.filters.update(date_fr=date_fr, days=days, euros=euros, short_date=short_date)


def is_htmx(request: Request) -> bool:
    return request.headers.get("HX-Request") == "true"


def render(request: Request, name: str, status_code: int = 200, headers: dict | None = None, **ctx):
    return templates.TemplateResponse(request, name, ctx, status_code=status_code, headers=headers)


def screen(request: Request, conn, user, name: str, tab: str, status_code: int = 200, **ctx):
    """Page d'un onglet : ajoute l'utilisateur, l'onglet actif et l'aide du premier lancement si pas encore vue."""
    seen = conn.execute("SELECT 1 FROM help_seen WHERE consultant_id = ? AND tab = ?", (user["id"], tab)).fetchone()
    return render(request, name, status_code, user=user, tab=tab, show_help=seen is None, **ctx)
