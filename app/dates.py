"""Calendrier : semaines, jours ouvrés, jours fériés français."""

from datetime import date, datetime, timedelta
from functools import cache

from app import config

PERIODS = ("AM", "PM")
JOURS_COURTS = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
MOIS_LONGS = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]  # fmt: skip

MOIS_COURTS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def today() -> date:
    return datetime.now(config.TZ).date()


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def parse_monday(value: str | None) -> date:
    """Lundi de la semaine demandée (?semaine=AAAA-MM-JJ), ou de la semaine en cours si absente ou invalide."""
    try:
        return monday(date.fromisoformat(value or ""))
    except ValueError:
        return monday(today())


def week_days(start: date) -> list[date]:
    return [start + timedelta(days=i) for i in range(5)]


def month_bounds(d: date) -> tuple[date, date]:
    first = d.replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return first, nxt - timedelta(days=1)


def easter(year: int) -> date:
    """Dimanche de Pâques (algorithme grégorien anonyme)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return date(year, month, day + 1)


@cache
def holidays(year: int) -> frozenset[date]:
    e = easter(year)
    fixed = [(1, 1), (5, 1), (5, 8), (7, 14), (8, 15), (11, 1), (11, 11), (12, 25)]
    moving = [e + timedelta(days=1), e + timedelta(days=39), e + timedelta(days=50)]  # lundis de Pâques, Pentecôte
    return frozenset([date(year, m, d) for m, d in fixed] + moving)


def is_workday(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year)


def week_label(start: date) -> str:
    """« 7 – 11 décembre 2026 », ou « 28 déc. – 1 janvier 2027 » à cheval sur deux mois."""
    end = start + timedelta(days=4)
    if start.month == end.month:
        return f"{start.day} – {end.day} {MOIS_LONGS[end.month - 1]} {end.year}"
    return f"{start.day} {MOIS_COURTS[start.month - 1]} – {end.day} {MOIS_LONGS[end.month - 1]} {end.year}"
