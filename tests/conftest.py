import pytest
from fastapi.testclient import TestClient

from app import auth, config, db, missions, people
from app.main import app


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """Base temporaire : chaque test part d'un DATA_DIR vide."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.sqlite3")
    db.init()
    return tmp_path


@pytest.fixture
def client(data_dir):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def conn(data_dir):
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def org(conn):
    """Leader LEA > manager MAN > consultant CON ; OUT sans lien. Un client, une mission staffée, une interne."""
    ids = {}
    ids["LEA"] = people.create(conn, "Léa", "Ader", is_leader=True)
    ids["MAN"] = people.create(conn, "Marc", "Anis", ids["LEA"])
    ids["CON"] = people.create(conn, "Chloé", "Onet", ids["MAN"])
    ids["OUT"] = people.create(conn, "Omar", "Utin")
    leader = people.get(conn, ids["LEA"])
    cid = missions.create_client(conn, leader, "DipCompany", "DIP")
    ids["staffed"] = missions.create(
        conn, leader, client_id=cid, name="TMA", kind="R", start_date="2026-01-05", budget_mode="week",
        budget_days="3", daily_rate="700",
    )  # fmt: skip
    ids["internal"] = missions.create(conn, leader, client_id=cid, name="Interne", kind="I", start_date="2026-01-05")
    missions.assign(conn, leader, ids["staffed"], ids["CON"], days_total="", max_per_week="2")
    missions.assign(conn, leader, ids["internal"], ids["CON"])
    return ids


@pytest.fixture
def login(client, conn):
    """login(consultant_id) : pose le cookie de session de ce consultant."""

    def _login(consultant_id):
        client.cookies.set(auth.COOKIE, auth.session_value(conn, consultant_id))
        return people.get(conn, consultant_id)

    return _login
