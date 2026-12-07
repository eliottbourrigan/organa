"""Missions et clients (leaders) : création, affectations, répartition des jours."""

import sqlite3
from datetime import date

from app import dates, people, planning

KINDS = {  # lettre → (libellé, staffée)
    "F": ("Forfait", True),
    "R": ("Régie", True),
    "I": ("Interne", False),
    "AV": ("Avant-vente", False),
    "FO": ("Formation", False),
}
MODES = {"total": "au total", "week": "par semaine", "month": "par mois"}


def clients(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM client ORDER BY trigram").fetchall()


def all_missions(conn: sqlite3.Connection, include_ended: bool = False) -> list[sqlite3.Row]:
    where = "" if include_ended else "WHERE m.end_date IS NULL OR m.end_date >= ? "
    args = () if include_ended else (dates.today().isoformat(),)
    return conn.execute(planning.MISSION_SQL + where + "ORDER BY cl.trigram, m.name", args).fetchall()


def _number(raw, label: str, required: bool = False) -> float | None:
    """Nombre de jours saisi : vide → None, sinon multiple de 0,5 positif."""
    raw = str(raw if raw is not None else "").strip().replace(",", ".")
    if not raw:
        if required:
            raise people.Forbidden(f"{label} : obligatoire.")
        return None
    try:
        value = float(raw)
    except ValueError:
        raise people.Forbidden(f"{label} : un nombre de jours, par ex. 12 ou 2,5.") from None
    if value <= 0 or value * 2 != int(value * 2) or value > 10000:
        raise people.Forbidden(f"{label} : un nombre positif, par demi-journée (0,5).")
    return value


def create_client(conn, user, name: str, trigram: str) -> int:
    people.require_leader(user)
    name, trigram = name.strip(), trigram.strip().upper()
    if not name or len(trigram) != 3 or not trigram.isalpha():
        raise people.Forbidden("Un client a un nom et un trigramme de 3 lettres.")
    if conn.execute("SELECT 1 FROM client WHERE trigram = ?", (trigram,)).fetchone():
        raise people.Forbidden(f"Le trigramme {trigram} est déjà pris.")
    return conn.execute("INSERT INTO client(name, trigram) VALUES (?, ?)", (name, trigram)).lastrowid


def create(conn, user, *, client_id, name, kind, start_date, end_date="", budget_mode="total", budget_days="",
           daily_rate="") -> int:  # fmt: skip
    """Crée une mission. Staffée (F, R) : budget obligatoire ; forfait toujours au total."""
    people.require_leader(user)
    name = name.strip()
    if not name:
        raise people.Forbidden("Le nom de la mission est obligatoire.")
    if kind not in KINDS:
        raise people.Forbidden("Type de mission inconnu.")
    if not conn.execute("SELECT 1 FROM client WHERE id = ?", (client_id,)).fetchone():
        raise people.Forbidden("Client inconnu.")
    try:
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date) if end_date else None
    except ValueError:
        raise people.Forbidden("Dates invalides (AAAA-MM-JJ).") from None
    if end and end < start:
        raise people.Forbidden("La fin est avant le début.")
    staffed = KINDS[kind][1]
    mode = "total" if kind == "F" or not staffed else budget_mode
    if mode not in MODES:
        raise people.Forbidden("Mode de budget inconnu.")
    days = _number(budget_days, "Budget", required=staffed) if staffed else None
    rate = _number(daily_rate, "TJM") or 0
    tone = conn.execute("SELECT COUNT(*) FROM mission").fetchone()[0] % people.TONES + 1
    cur = conn.execute(
        "INSERT INTO mission(client_id, name, kind, budget_mode, budget_days, start_date, end_date, "
        "daily_rate_cents, tone, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (client_id, name, kind, mode, days, start.isoformat(), end.isoformat() if end else None,
         round(rate * 100), tone, user["id"]),
    )  # fmt: skip
    return cur.lastrowid


def assign(conn, user, mission_id: int, consultant_id: int, days_total="", max_per_week="", max_per_month="") -> None:
    """Affecte (ou met à jour l'affectation d') un consultant, avec ses limites optionnelles."""
    people.require_leader(user)
    if planning.get_mission(conn, mission_id) is None or people.get(conn, consultant_id) is None:
        raise people.Forbidden("Mission ou consultant introuvable.")
    values = (
        _number(days_total, "Jours affectés"),
        _number(max_per_week, "Max par semaine"),
        _number(max_per_month, "Max par mois"),
    )
    conn.execute(
        "INSERT INTO assignment(mission_id, consultant_id, days_total, max_per_week, max_per_month) "
        "VALUES (?, ?, ?, ?, ?) ON CONFLICT(mission_id, consultant_id) DO UPDATE SET days_total = excluded.days_total, "
        "max_per_week = excluded.max_per_week, max_per_month = excluded.max_per_month",
        (mission_id, consultant_id, *values),
    )


def unassign(conn, user, mission_id: int, consultant_id: int) -> None:
    """Retire un consultant ; ses demi-journées déjà saisies restent (l'historique ne bouge pas)."""
    people.require_leader(user)
    conn.execute("DELETE FROM assignment WHERE mission_id = ? AND consultant_id = ?", (mission_id, consultant_id))


def breakdown(conn, mission) -> dict:
    """Répartition : par consultant, jours alloués, consommés (jusqu'à aujourd'hui) et prévus (après)."""
    today = dates.today().isoformat()
    span = planning.mission_span(mission, dates.today())
    rows = conn.execute(
        """
        SELECT c.id, c.trigram, c.first_name, c.last_name, a.days_total, a.max_per_week, a.max_per_month,
               (SELECT COUNT(*) FROM halfday h WHERE h.staffing_mission_id = a.mission_id
                  AND h.consultant_id = c.id AND h.day <= ?) / 2.0 AS consumed,
               (SELECT COUNT(*) FROM halfday h WHERE h.staffing_mission_id = a.mission_id
                  AND h.consultant_id = c.id AND h.day > ?) / 2.0 AS planned,
               (SELECT COUNT(*) FROM halfday h WHERE h.staffing_mission_id = a.mission_id
                  AND h.consultant_id = c.id AND h.day BETWEEN ? AND ?) / 2.0 AS in_period
        FROM assignment a JOIN consultant c ON c.id = a.consultant_id
        WHERE a.mission_id = ? ORDER BY c.last_name
        """,
        (today, today, *(d.isoformat() for d in (span or (date.min, date.max))), mission["id"]),
    ).fetchall()
    budget = mission["budget_days"] or 0
    allocated = sum(r["days_total"] or 0 for r in rows)
    used = sum(r["in_period"] if span else r["consumed"] + r["planned"] for r in rows)
    return {
        "rows": rows,
        "budget": budget,
        "allocated": allocated,
        "unallocated": max(budget - allocated, 0) if mission["budget_mode"] == "total" else None,
        "consumed": sum(r["consumed"] for r in rows),
        "planned": sum(r["planned"] for r in rows),
        "used": used,
        "span": span,
    }
