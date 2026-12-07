"""Planning par demi-journée : travail (indicatif), staffing (sous contraintes), présence.

Le staffing se déduit du travail quand la mission est staffée et que les contraintes le permettent :
jours affectés au consultant, max par semaine et par mois, budget de la mission sur sa période.
"""

import sqlite3
from datetime import date, timedelta

from app import dates, db, leaves, people

MAX_CELLS = 120  # une sélection ne dépasse pas quelques semaines
PRESENCES = {"remote": "Télétravail", "office": "Bureau", "client": "Client"}
STAFFED_KINDS = ("F", "R")

MISSION_SQL = """
    SELECT m.*, cl.trigram AS client_trigram, cl.name AS client_name
    FROM mission m JOIN client cl ON cl.id = m.client_id
"""


def is_staffed(mission) -> bool:
    return mission["kind"] in STAFFED_KINDS


def active_on(mission, day: date) -> bool:
    return mission["start_date"] <= day.isoformat() and (
        not mission["end_date"] or day.isoformat() <= mission["end_date"]
    )


def assigned_missions(conn: sqlite3.Connection, consultant_id: int, start: date, end: date) -> list[sqlite3.Row]:
    """Missions du consultant dont la période croise [start, end]."""
    return conn.execute(
        MISSION_SQL + "JOIN assignment a ON a.mission_id = m.id WHERE a.consultant_id = ? "
        "AND m.start_date <= ? AND (m.end_date IS NULL OR m.end_date >= ?) ORDER BY cl.trigram, m.name",
        (consultant_id, end.isoformat(), start.isoformat()),
    ).fetchall()


def week(conn: sqlite3.Connection, consultant_id: int, start: date) -> dict[tuple[str, str], sqlite3.Row]:
    end = start + timedelta(days=4)
    rows = conn.execute(
        "SELECT * FROM halfday WHERE consultant_id = ? AND day BETWEEN ? AND ?",
        (consultant_id, start.isoformat(), end.isoformat()),
    )
    return {(r["day"], r["period"]): r for r in rows}


def _count(conn, mission_id: int, consultant_id: int | None = None, span: tuple[date, date] | None = None) -> int:
    """Nombre de demi-journées staffées sur une mission (un consultant, une période)."""
    sql, args = "SELECT COUNT(*) FROM halfday WHERE staffing_mission_id = ?", [mission_id]
    if consultant_id is not None:
        sql, args = sql + " AND consultant_id = ?", [*args, consultant_id]
    if span:
        sql, args = sql + " AND day BETWEEN ? AND ?", [*args, span[0].isoformat(), span[1].isoformat()]
    return conn.execute(sql, args).fetchone()[0]


def _week_span(day: date) -> tuple[date, date]:
    return dates.monday(day), dates.monday(day) + timedelta(days=6)


def mission_span(mission, day: date) -> tuple[date, date] | None:
    """Période sur laquelle s'applique le budget de la mission (None : toute la mission)."""
    return {"week": _week_span(day), "month": dates.month_bounds(day)}.get(mission["budget_mode"])


def staffing_error(conn, consultant_id: int, mission, day: date) -> str | None:
    """Pourquoi une demi-journée de plus ne peut pas être staffée, ou None. La case visée doit être vide."""
    if not is_staffed(mission):
        return "Cette mission n'est pas staffée."
    if not active_on(mission, day):
        return "La mission n'est pas active à cette date."
    a = conn.execute(
        "SELECT * FROM assignment WHERE mission_id = ? AND consultant_id = ?", (mission["id"], consultant_id)
    ).fetchone()
    if a is None:
        return "Ce consultant n'est pas affecté à la mission."
    if _invoiced(conn, mission["id"], day):
        return "Cette période est déjà facturée."
    # On compte en demi-journées (entiers) pour éviter les arrondis sur les flottants.
    limits = [
        (a["days_total"], None, "jours affectés"),
        (a["max_per_week"], _week_span(day), "max par semaine"),
        (a["max_per_month"], dates.month_bounds(day), "max par mois"),
    ]
    for limit, span, label in limits:
        if limit is not None and _count(conn, mission["id"], consultant_id, span) + 1 > round(limit * 2):
            return f"Limite atteinte ({label} : {limit:g} j)."
    budget = mission["budget_days"]
    if budget is not None and _count(conn, mission["id"], None, mission_span(mission, day)) + 1 > round(budget * 2):
        return f"Budget de la mission atteint ({budget:g} j)."
    return None


def _invoiced(conn, mission_id: int, day: date) -> bool:
    sql = "SELECT 1 FROM invoice WHERE mission_id = ? AND ? BETWEEN period_start AND period_end"
    return conn.execute(sql, (mission_id, day.isoformat())).fetchone() is not None


def get_mission(conn, mission_id: int) -> sqlite3.Row | None:
    return conn.execute(MISSION_SQL + "WHERE m.id = ?", (mission_id,)).fetchone()


def parse_cells(cells: str) -> list[tuple[date, str]]:
    """« 2026-12-07:AM,2026-12-07:PM » → [(date, 'AM'), …], jours ouvrés seulement, triés."""
    out = set()
    for item in cells.split(","):
        day, _, period = item.strip().partition(":")
        try:
            d = date.fromisoformat(day)
        except ValueError:
            raise people.Forbidden("Sélection invalide.") from None
        if period not in dates.PERIODS:
            raise people.Forbidden("Sélection invalide.")
        if dates.is_workday(d):
            out.add((d, period))
    if not out or len(out) > MAX_CELLS:
        raise people.Forbidden("Sélectionne entre 1 et 120 demi-journées ouvrées.")
    return sorted(out)


def apply(conn, user, consultant_id: int, row: str, cells: str, value: str) -> dict:
    """Écrit une valeur sur une sélection de cases d'une ligne (work | staffing | presence).

    Tout ou rien : une erreur annule toute la sélection. Retourne le nombre de cases dont le staffing
    n'a pas pu suivre le travail (contrainte atteinte), pour l'afficher hachuré.
    """
    people.require_manage(conn, user, consultant_id)
    targets = parse_cells(cells)
    unstaffed = 0
    with db.transaction(conn):
        for day, period in targets:
            conn.execute(
                "INSERT OR IGNORE INTO halfday(consultant_id, day, period) VALUES (?, ?, ?)",
                (consultant_id, day.isoformat(), period),
            )
            cell = conn.execute(
                "SELECT * FROM halfday WHERE consultant_id = ? AND day = ? AND period = ?",
                (consultant_id, day.isoformat(), period),
            ).fetchone()
            if row == "work":
                unstaffed += _set_work(conn, consultant_id, cell, day, value)
            elif row == "staffing":
                _set_staffing(conn, consultant_id, cell, day, value)
            elif row == "presence":
                if cell["leave_type"]:
                    raise people.Forbidden("Pas de présence sur un congé.")
                if value and value not in PRESENCES:
                    raise people.Forbidden("Présence inconnue.")
                _update(conn, cell, presence=value or None)
            else:
                raise people.Forbidden("Ligne inconnue.")
    return {"cells": len(targets), "unstaffed": unstaffed}


def _update(conn, cell, **values) -> None:
    sets = ", ".join(f"{k} = ?" for k in values)  # clés écrites dans ce module, jamais venues de l'utilisateur
    conn.execute(
        f"UPDATE halfday SET {sets}, updated_at = datetime('now') WHERE consultant_id = ? AND day = ? AND period = ?",
        (*values.values(), cell["consultant_id"], cell["day"], cell["period"]),
    )


def _free_staffing(conn, cell, day: date) -> None:
    """Retire le staffing d'une case, sauf s'il est déjà facturé."""
    if cell["staffing_mission_id"] and _invoiced(conn, cell["staffing_mission_id"], day):
        raise people.Forbidden(f"Le {day:%d/%m} est déjà facturé : impossible de le modifier.")
    _update(conn, cell, staffing_mission_id=None)


def _set_work(conn, consultant_id: int, cell, day: date, value: str) -> int:
    kind, _, ref = value.partition(":")
    _free_staffing(conn, cell, day)
    if not value:
        _update(conn, cell, work_mission_id=None, leave_type=None, leave_status=None)
        return 0
    if kind == "l":
        if ref not in leaves.LEAVES:
            raise people.Forbidden("Type de congé inconnu.")
        _update(conn, cell, work_mission_id=None, leave_type=None, leave_status=None)
        if ref in leaves.COUNTED and leaves.available(conn, consultant_id, ref) < 0.5:
            raise people.Forbidden(f"Solde insuffisant ({leaves.LEAVES[ref][0]}).")
        status = "validated" if ref == "MAL" else "requested"  # la maladie ne se valide pas
        _update(conn, cell, leave_type=ref, leave_status=status, presence=None)
        return 0
    mission = get_mission(conn, int(ref)) if kind == "m" and ref.isdigit() else None
    assigned = (
        mission
        and conn.execute(
            "SELECT 1 FROM assignment WHERE mission_id = ? AND consultant_id = ?", (mission["id"], consultant_id)
        ).fetchone()
    )
    if not assigned or not active_on(mission, day):
        raise people.Forbidden("Mission non disponible pour ce consultant à cette date.")
    _update(conn, cell, work_mission_id=mission["id"], leave_type=None, leave_status=None)
    if not is_staffed(mission):
        return 0
    if staffing_error(conn, consultant_id, mission, day):
        return 1
    _update(conn, cell, staffing_mission_id=mission["id"])
    return 0


def _set_staffing(conn, consultant_id: int, cell, day: date, value: str) -> None:
    if cell["leave_type"]:
        raise people.Forbidden("Pas de staffing sur un congé.")
    _free_staffing(conn, cell, day)
    if not value:
        return
    mission = get_mission(conn, int(value[2:])) if value.startswith("m:") and value[2:].isdigit() else None
    if mission is None:
        raise people.Forbidden("Mission inconnue.")
    if error := staffing_error(conn, consultant_id, mission, day):
        raise people.Forbidden(error)
    _update(conn, cell, staffing_mission_id=mission["id"])


def missing(conn, consultant_id: int, start: date) -> int:
    """Demi-journées ouvrées de la semaine sans travail ni congé."""
    cells = week(conn, consultant_id, start)
    return sum(
        1
        for d in dates.week_days(start)
        if dates.is_workday(d)
        for p in dates.PERIODS
        if not ((c := cells.get((d.isoformat(), p))) and (c["work_mission_id"] or c["leave_type"]))
    )


def budgets(conn, consultant_id: int, start: date) -> list[dict]:
    """Jauges par mission staffée : jours affectés consommés, semaine affichée, mois du lundi affiché."""
    out = []
    for m in assigned_missions(conn, consultant_id, start, start + timedelta(days=4)):
        if not is_staffed(m):
            continue
        a = conn.execute(
            "SELECT * FROM assignment WHERE mission_id = ? AND consultant_id = ?", (m["id"], consultant_id)
        ).fetchone()
        gauges = [
            ("Total", _count(conn, m["id"], consultant_id) / 2, a["days_total"]),
            ("Semaine", _count(conn, m["id"], consultant_id, _week_span(start)) / 2, a["max_per_week"]),
            ("Mois", _count(conn, m["id"], consultant_id, dates.month_bounds(start)) / 2, a["max_per_month"]),
        ]
        out.append({"mission": m, "gauges": [{"label": g[0], "used": g[1], "max": g[2]} for g in gauges]})
    return out
