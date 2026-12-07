"""Connexion par trigramme et mot de passe (choisi à la première connexion), session signée par cookie.

Écart à STACK.md (noté dans COLLABORATION.md) : mot de passe maison plutôt que lien magique, et pas de code
d'accès partagé, le mot de passe individuel le remplace. Limite : 5 essais ratés par IP en 15 min.
"""

import hashlib
import hmac
import secrets
import sqlite3

from fastapi import Depends, Request

from app import config, db, people

COOKIE = "session"
MAX_FAILS = 5
MIN_PASSWORD = 8


class LoginRequired(Exception):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    _, salt, digest = stored.split("$")
    candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(candidate.hex(), digest)


def _sign(conn: sqlite3.Connection, value: str) -> str:
    return hmac.new(db.setting(conn, "secret_key").encode(), value.encode(), hashlib.sha256).hexdigest()


def session_value(conn: sqlite3.Connection, consultant_id: int) -> str:
    return f"{consultant_id}.{_sign(conn, str(consultant_id))}"


def set_session(response, conn: sqlite3.Connection, consultant_id: int) -> None:
    response.set_cookie(
        COOKIE, session_value(conn, consultant_id), max_age=365 * 86400, httponly=True, samesite="lax",
        secure=config.SECURE,
    )  # fmt: skip


def current_user(request: Request, conn=Depends(db.get_db)) -> sqlite3.Row | None:
    raw = request.cookies.get(COOKIE, "")
    cid, _, sig = raw.partition(".")
    if not cid.isdigit() or not hmac.compare_digest(sig, _sign(conn, cid)):
        return None
    return people.get(conn, int(cid))


def require_user(user=Depends(current_user)) -> sqlite3.Row:
    if user is None:
        raise LoginRequired
    return user


def blocked_minutes(conn: sqlite3.Connection, ip: str) -> int:
    """Minutes de blocage restantes pour cette IP (0 : peut essayer). Purge les essais de plus de 15 min."""
    conn.execute("DELETE FROM attempt WHERE at < datetime('now', '-15 minutes')")
    rows = conn.execute("SELECT at FROM attempt WHERE ip = ? ORDER BY at", (ip,)).fetchall()
    if len(rows) < MAX_FAILS:
        return 0
    left = conn.execute("SELECT (julianday(?, '+15 minutes') - julianday('now')) * 1440", (rows[0]["at"],))
    return max(1, round(left.fetchone()[0]))


def record_failure(conn: sqlite3.Connection, ip: str) -> None:
    conn.execute("INSERT INTO attempt(ip) VALUES (?)", (ip,))


def clear_failures(conn: sqlite3.Connection, ip: str) -> None:
    conn.execute("DELETE FROM attempt WHERE ip = ?", (ip,))
