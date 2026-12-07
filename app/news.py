"""Actualités de l'accueil : lues par tous, ajoutées et supprimées par les leaders."""

import sqlite3

from app import people

MAX_LENGTH = 600


def latest(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT n.*, c.trigram, c.first_name, c.last_name FROM news n LEFT JOIN consultant c ON c.id = n.author_id "
        "ORDER BY n.created_at DESC, n.id DESC LIMIT ?",
        (limit,),
    ).fetchall()


def add(conn: sqlite3.Connection, user, text: str) -> int:
    people.require_leader(user)
    text = text.strip()
    if not text or len(text) > MAX_LENGTH:
        raise people.Forbidden(f"Une actualité fait entre 1 et {MAX_LENGTH} caractères.")
    return conn.execute("INSERT INTO news(text, author_id) VALUES (?, ?)", (text, user["id"])).lastrowid


def delete(conn: sqlite3.Connection, user, news_id: int) -> None:
    people.require_leader(user)
    conn.execute("DELETE FROM news WHERE id = ?", (news_id,))
