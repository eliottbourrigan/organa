"""Consultants : trigrammes, hiérarchie, droits. Les droits sont vérifiés ici, pour les clics comme pour Leia."""

import sqlite3
import unicodedata

TONES = 8  # nombre de teintes pâles définies dans app.css (.tone-1 … .tone-8)


class Forbidden(Exception):
    """Action refusée : le message est montré tel quel à l'utilisateur (toast ou réponse de Leia)."""


def _ascii(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if c.isalpha() and c.isascii()).upper()


def trigram_for(first_name: str, last_name: str) -> str:
    """1re lettre du prénom + 2 premières du nom : John Doe → JDO."""
    return (_ascii(first_name)[:1] + _ascii(last_name)[:2]).ljust(3, "X")


def tone_for(trigram: str) -> int:
    """Teinte stable de l'avatar, déduite du trigramme."""
    return sum(map(ord, trigram)) % TONES + 1


def get(conn: sqlite3.Connection, consultant_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM consultant WHERE id = ? AND active = 1", (consultant_id,)).fetchone()


def by_trigram(conn: sqlite3.Connection, trigram: str) -> sqlite3.Row | None:
    row = conn.execute("SELECT * FROM consultant WHERE trigram = ? AND active = 1", (trigram.strip().upper(),))
    return row.fetchone()


def all_active(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM consultant WHERE active = 1 ORDER BY last_name, first_name").fetchall()


def subordinates(conn: sqlite3.Connection, manager_id: int) -> set[int]:
    """Toute l'équipe sous un manager : ses consultants, leurs consultants, etc."""
    rows = conn.execute(
        """
        WITH RECURSIVE team(id) AS (
            SELECT id FROM consultant WHERE manager_id = ? AND active = 1
            UNION SELECT c.id FROM consultant c JOIN team t ON c.manager_id = t.id WHERE c.active = 1
        )
        SELECT id FROM team
        """,
        (manager_id,),
    )
    return {r["id"] for r in rows}


def manageable(conn: sqlite3.Connection, user: sqlite3.Row) -> list[sqlite3.Row]:
    """Les consultants dont l'utilisateur gère le planning : lui-même puis son équipe."""
    ids = subordinates(conn, user["id"])
    others = [c for c in all_active(conn) if c["id"] in ids]
    return [user, *others]


def can_manage(conn: sqlite3.Connection, user: sqlite3.Row, consultant_id: int) -> bool:
    return consultant_id == user["id"] or consultant_id in subordinates(conn, user["id"])


def require_manage(conn: sqlite3.Connection, user: sqlite3.Row, consultant_id: int) -> sqlite3.Row:
    target = get(conn, consultant_id)
    if target is None:
        raise Forbidden("Ce consultant n'existe pas.")
    if not can_manage(conn, user, consultant_id):
        raise Forbidden("Tu ne gères pas le planning de ce consultant.")
    return target


def require_leader(user: sqlite3.Row) -> None:
    if not user["is_leader"]:
        raise Forbidden("Réservé aux leaders.")


def org_tree(conn: sqlite3.Connection) -> list[dict]:
    """Arbre de l'entreprise : les consultants sans manager à la racine, leurs équipes en dessous."""
    people = all_active(conn)
    children: dict[int | None, list] = {}
    for p in people:
        children.setdefault(p["manager_id"], []).append(p)

    def build(manager_id):
        return [{"person": p, "team": build(p["id"])} for p in children.get(manager_id, [])]

    return build(None)


def create(conn, first_name: str, last_name: str, manager_id: int | None = None, is_leader: bool = False) -> int:
    """Création à la main (CLI ou données de démo). Un trigramme déjà pris : la 3e lettre avance dans le nom."""
    base = trigram_for(first_name, last_name)
    letters = _ascii(last_name)[2:] + "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    trigram = base
    for letter in letters:
        if not conn.execute("SELECT 1 FROM consultant WHERE trigram = ?", (trigram,)).fetchone():
            break
        trigram = base[:2] + letter
    cur = conn.execute(
        "INSERT INTO consultant(first_name, last_name, trigram, manager_id, is_leader) VALUES (?, ?, ?, ?, ?)",
        (first_name.strip(), last_name.strip(), trigram, manager_id, int(is_leader)),
    )
    return cur.lastrowid
