"""Congés : types, soldes, demandes en attente, validation par un leader."""

import sqlite3
from datetime import date, timedelta

from app import dates, people

LEAVES = {  # type → (libellé, code court affiché dans la case, décompté d'un solde)
    "CP_N": ("Congés N", "CP", True),
    "CP_N1": ("Congés N-1", "CP-1", True),
    "RTT": ("RTT", "RTT", True),
    "MAL": ("Maladie", "MAL", False),
    "SS": ("Sans solde", "SS", False),
}
COUNTED = [k for k, v in LEAVES.items() if v[2]]


def balances(conn: sqlite3.Connection, consultant_id: int) -> list[dict]:
    """Par type décompté : solde saisi, demandés, validés, disponible (= solde − demandés − validés)."""
    totals = {
        r["leave_type"]: r["days"]
        for r in conn.execute("SELECT * FROM leave_balance WHERE consultant_id = ?", (consultant_id,))
    }
    used = {
        (r["leave_type"], r["leave_status"]): r["n"] / 2
        for r in conn.execute(
            "SELECT leave_type, leave_status, COUNT(*) AS n FROM halfday WHERE consultant_id = ? AND leave_type "
            "IS NOT NULL GROUP BY leave_type, leave_status",
            (consultant_id,),
        )
    }
    out = []
    for t in COUNTED:
        total, req, val = totals.get(t, 0), used.get((t, "requested"), 0), used.get((t, "validated"), 0)
        out.append(
            {"type": t, "label": LEAVES[t][0], "total": total, "requested": req, "validated": val,
             "available": total - req - val}
        )  # fmt: skip
    return out


def available(conn: sqlite3.Connection, consultant_id: int, leave_type: str) -> float:
    return next(b["available"] for b in balances(conn, consultant_id) if b["type"] == leave_type)


def set_balances(conn: sqlite3.Connection, user, consultant_id: int, values: dict[str, float]) -> None:
    people.require_leader(user)
    if people.get(conn, consultant_id) is None:
        raise people.Forbidden("Ce consultant n'existe pas.")
    for t, days in values.items():
        if t not in COUNTED or not 0 <= days <= 100:
            raise people.Forbidden("Solde invalide : entre 0 et 100 jours.")
        conn.execute(
            "INSERT INTO leave_balance(consultant_id, leave_type, days) VALUES (?, ?, ?) "
            "ON CONFLICT(consultant_id, leave_type) DO UPDATE SET days = excluded.days",
            (consultant_id, t, days),
        )


def pending(conn: sqlite3.Connection) -> list[dict]:
    """Demandes à valider, regroupées par consultant, type et jours consécutifs (week-ends et fériés sautés)."""
    rows = conn.execute(
        """
        SELECT h.consultant_id, h.leave_type, h.day, COUNT(*) AS n, c.trigram, c.first_name, c.last_name
        FROM halfday h JOIN consultant c ON c.id = h.consultant_id
        WHERE h.leave_status = 'requested'
        GROUP BY h.consultant_id, h.leave_type, h.day
        ORDER BY c.last_name, h.consultant_id, h.leave_type, h.day
        """
    ).fetchall()
    groups: list[dict] = []
    for r in rows:
        d = date.fromisoformat(r["day"])
        g = groups[-1] if groups else None
        same = g and g["consultant_id"] == r["consultant_id"] and g["type"] == r["leave_type"]
        gap = (d - g["end"]).days if same else 0
        if same and all(not dates.is_workday(g["end"] + timedelta(days=i)) for i in range(1, gap)):
            g["end"], g["days"] = d, g["days"] + r["n"] / 2
        else:
            groups.append(
                {"consultant_id": r["consultant_id"], "trigram": r["trigram"],
                 "name": f"{r['first_name']} {r['last_name']}", "type": r["leave_type"],
                 "label": LEAVES[r["leave_type"]][0], "start": d, "end": d, "days": r["n"] / 2}
            )  # fmt: skip
    return groups


def decide(conn, user, consultant_id: int, start: date, end: date, approve: bool, leave_type: str | None = None) -> int:
    """Valide (ou refuse : la demande est effacée) les congés demandés d'un consultant entre deux dates."""
    people.require_leader(user)
    args = (consultant_id, start.isoformat(), end.isoformat(), leave_type, leave_type)
    where = "consultant_id = ? AND day BETWEEN ? AND ? AND leave_status = 'requested' AND (? IS NULL OR leave_type = ?)"
    if approve:
        cur = conn.execute(
            f"UPDATE halfday SET leave_status = 'validated', updated_at = datetime('now') WHERE {where}", args
        )
    else:
        cur = conn.execute(
            f"UPDATE halfday SET leave_type = NULL, leave_status = NULL, updated_at = datetime('now') WHERE {where}",
            args,
        )
    return cur.rowcount
