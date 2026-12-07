"""Factures (leaders) : jours staffés d'une mission sur un mois × TJM. Format provisoire, à ajuster."""

import json
import sqlite3
from datetime import date

from app import dates, people, planning

VAT = 0.20


def all_invoices(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT i.*, m.name AS mission_name, cl.trigram AS client_trigram FROM invoice i "
        "JOIN mission m ON m.id = i.mission_id JOIN client cl ON cl.id = m.client_id ORDER BY i.id DESC"
    ).fetchall()


def get(conn: sqlite3.Connection, invoice_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT i.*, m.name AS mission_name, m.daily_rate_cents, cl.name AS client_name, cl.trigram AS client_trigram, "
        "cl.address AS client_address FROM invoice i JOIN mission m ON m.id = i.mission_id "
        "JOIN client cl ON cl.id = m.client_id WHERE i.id = ?",
        (invoice_id,),
    ).fetchone()


def create(conn: sqlite3.Connection, user, mission_id: int, month: str) -> int:
    """month = « AAAA-MM ». Une facture par mission et par mois ; la période facturée est ensuite verrouillée."""
    people.require_leader(user)
    mission = planning.get_mission(conn, mission_id)
    if mission is None or not planning.is_staffed(mission):
        raise people.Forbidden("Choisis une mission staffée.")
    try:
        start, end = dates.month_bounds(date.fromisoformat(month + "-01"))
    except ValueError:
        raise people.Forbidden("Mois invalide (AAAA-MM).") from None
    if conn.execute(
        "SELECT 1 FROM invoice WHERE mission_id = ? AND period_start <= ? AND period_end >= ?",
        (mission_id, end.isoformat(), start.isoformat()),
    ).fetchone():
        raise people.Forbidden("Ce mois est déjà facturé pour cette mission.")
    lines = [
        dict(r)
        for r in conn.execute(
            "SELECT c.trigram, c.first_name || ' ' || c.last_name AS name, COUNT(*) / 2.0 AS days FROM halfday h "
            "JOIN consultant c ON c.id = h.consultant_id WHERE h.staffing_mission_id = ? AND h.day BETWEEN ? AND ? "
            "GROUP BY c.id ORDER BY c.last_name",
            (mission_id, start.isoformat(), end.isoformat()),
        )
    ]
    if not lines:
        raise people.Forbidden("Aucun jour staffé sur ce mois.")
    days = sum(line["days"] for line in lines)
    count = conn.execute("SELECT COUNT(*) FROM invoice WHERE number LIKE ?", (f"FA-{start.year}-%",)).fetchone()[0]
    return conn.execute(
        "INSERT INTO invoice(number, mission_id, period_start, period_end, lines, days, amount_cents, created_by) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (f"FA-{start.year}-{count + 1:03d}", mission_id, start.isoformat(), end.isoformat(), json.dumps(lines),
         days, round(days * mission["daily_rate_cents"]), user["id"]),
    ).lastrowid  # fmt: skip
