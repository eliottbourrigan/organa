"""SQLite sans ORM : une connexion par requête, requêtes paramétrées, migrations additives."""

import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Un consultant = un compte. password_hash NULL : la première connexion choisit le mot de passe.
CREATE TABLE IF NOT EXISTS consultant (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name    TEXT NOT NULL,
    last_name     TEXT NOT NULL,
    trigram       TEXT NOT NULL UNIQUE,
    manager_id    INTEGER REFERENCES consultant(id) ON DELETE SET NULL,
    is_leader     INTEGER NOT NULL DEFAULT 0,
    password_hash TEXT,
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS consultant_manager ON consultant(manager_id);

CREATE TABLE IF NOT EXISTS client (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    trigram    TEXT NOT NULL UNIQUE,
    address    TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- kind : F forfait, R régie (staffées) ; I interne, AV avant-vente, FO formation (non staffées).
-- budget_mode : total | week | month ; budget_days par période (NULL pour une mission non staffée).
CREATE TABLE IF NOT EXISTS mission (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id        INTEGER NOT NULL REFERENCES client(id),
    name             TEXT NOT NULL,
    kind             TEXT NOT NULL CHECK (kind IN ('F', 'R', 'I', 'AV', 'FO')),
    budget_mode      TEXT NOT NULL DEFAULT 'total' CHECK (budget_mode IN ('total', 'week', 'month')),
    budget_days      REAL,
    start_date       TEXT NOT NULL,
    end_date         TEXT,
    daily_rate_cents INTEGER NOT NULL DEFAULT 0,
    tone             INTEGER NOT NULL DEFAULT 1,
    created_by       INTEGER REFERENCES consultant(id) ON DELETE SET NULL,
    created_at       TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Affectation d'un consultant à une mission, avec ses limites (NULL = pas de limite propre).
CREATE TABLE IF NOT EXISTS assignment (
    mission_id    INTEGER NOT NULL REFERENCES mission(id) ON DELETE CASCADE,
    consultant_id INTEGER NOT NULL REFERENCES consultant(id) ON DELETE CASCADE,
    days_total    REAL,
    max_per_week  REAL,
    max_per_month REAL,
    PRIMARY KEY (mission_id, consultant_id)
);
CREATE INDEX IF NOT EXISTS assignment_consultant ON assignment(consultant_id);

-- Une demi-journée d'un consultant : travail (mission OU congé), staffing, présence.
CREATE TABLE IF NOT EXISTS halfday (
    consultant_id       INTEGER NOT NULL REFERENCES consultant(id) ON DELETE CASCADE,
    day                 TEXT NOT NULL,
    period              TEXT NOT NULL CHECK (period IN ('AM', 'PM')),
    work_mission_id     INTEGER REFERENCES mission(id) ON DELETE SET NULL,
    leave_type          TEXT CHECK (leave_type IN ('CP_N', 'CP_N1', 'RTT', 'MAL', 'SS')),
    leave_status        TEXT CHECK (leave_status IN ('requested', 'validated')),
    staffing_mission_id INTEGER REFERENCES mission(id) ON DELETE SET NULL,
    presence            TEXT CHECK (presence IN ('remote', 'office', 'client')),
    updated_at          TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (consultant_id, day, period)
);
CREATE INDEX IF NOT EXISTS halfday_staffing ON halfday(staffing_mission_id, day);

CREATE TABLE IF NOT EXISTS leave_balance (
    consultant_id INTEGER NOT NULL REFERENCES consultant(id) ON DELETE CASCADE,
    leave_type    TEXT NOT NULL CHECK (leave_type IN ('CP_N', 'CP_N1', 'RTT')),
    days          REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (consultant_id, leave_type)
);

CREATE TABLE IF NOT EXISTS news (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    text       TEXT NOT NULL,
    author_id  INTEGER REFERENCES consultant(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- lines : JSON [{"trigram", "name", "days"}], figé à la création de la facture.
CREATE TABLE IF NOT EXISTS invoice (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    number       TEXT NOT NULL UNIQUE,
    mission_id   INTEGER NOT NULL REFERENCES mission(id),
    period_start TEXT NOT NULL,
    period_end   TEXT NOT NULL,
    lines        TEXT NOT NULL,
    days         REAL NOT NULL,
    amount_cents INTEGER NOT NULL,
    created_by   INTEGER REFERENCES consultant(id) ON DELETE SET NULL,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Les popups d'aide du premier lancement, vues une fois par compte et par onglet.
CREATE TABLE IF NOT EXISTS help_seen (
    consultant_id INTEGER NOT NULL REFERENCES consultant(id) ON DELETE CASCADE,
    tab           TEXT NOT NULL,
    PRIMARY KEY (consultant_id, tab)
);

-- Essais de connexion ratés, pour bloquer une IP après 5 échecs en 15 min.
CREATE TABLE IF NOT EXISTS attempt (
    ip TEXT NOT NULL,
    at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False : FastAPI peut ouvrir la connexion (dépendance) et l'utiliser (route) dans deux
    # threads différents ; une connexion ne sert qu'à une requête à la fois.
    conn = sqlite3.connect(config.DB_PATH, timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def get_db() -> Iterator[sqlite3.Connection]:
    """Dépendance FastAPI : conn=Depends(db.get_db)."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Plusieurs écritures liées : with db.transaction(conn): ...

    Imbriquée dans une transaction déjà ouverte (Leia, données de démo), elle s'y fond : une erreur annule tout.
    """
    if conn.in_transaction:
        yield conn
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _migrate(conn: sqlite3.Connection) -> None:
    """Évolutions du schéma : uniquement ajouter (colonne absente, ligne absente). Jamais DROP ni RENAME.

    Exemple :
        if "photo" not in columns(conn, "item"):
            conn.execute("ALTER TABLE item ADD COLUMN photo TEXT")
    Chaque migration a son test dans tests/test_migration.py.
    """


def init() -> None:
    """Crée ou met à jour la base. Idempotent : lancé à chaque déploiement."""
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        if not setting(conn, "secret_key"):  # signe les cookies de session
            set_setting(conn, "secret_key", secrets.token_hex(32))
    finally:
        conn.close()


def setting(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
