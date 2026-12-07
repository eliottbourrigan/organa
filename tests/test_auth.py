"""Connexion : première connexion, mot de passe, blocage après 5 échecs, redirections sans session."""

from app import auth, people

HTMX = {"HX-Request": "true"}


def test_sans_session(client):
    r = client.get("/planning?semaine=2026-12-07", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/connexion?next=/planning%3Fsemaine%3D2026-12-07"
    assert client.get("/", headers=HTMX).headers["hx-redirect"] == "/connexion"
    assert client.post("/api/leia", json={"messages": []}).status_code == 401
    assert client.get("/healthz").status_code == 200
    assert client.get("/static/css/app.css").status_code == 200


def test_premiere_connexion_puis_mot_de_passe(client, conn, org):
    tri = people.get(conn, org["CON"])["trigram"]
    r = client.post("/connexion", data={"trigram": tri.lower(), "password": ""})
    assert r.status_code == 200 and "choisis ton mot de passe" in r.text
    r = client.post("/connexion", data={"trigram": tri, "password": "court", "confirm": "court"})
    assert r.status_code == 400 and "8 caractères" in r.text
    r = client.post("/connexion", data={"trigram": tri, "password": "unmotdepasse", "confirm": "autre"})
    assert r.status_code == 400 and "différents" in r.text
    r = client.post(
        "/connexion", data={"trigram": tri, "password": "unmotdepasse", "confirm": "unmotdepasse", "next": "//x.fr"},
        follow_redirects=False,
    )  # fmt: skip
    assert r.status_code == 303 and r.headers["location"] == "/" and auth.COOKIE in r.cookies
    assert auth.check_password("unmotdepasse", people.get(conn, org["CON"])["password_hash"])
    assert client.get("/").status_code == 200
    client.post("/deconnexion")
    client.cookies.clear()
    r = client.post("/connexion", data={"trigram": tri, "password": "unmotdepasse"}, follow_redirects=False)
    assert r.status_code == 303


def test_blocage_apres_cinq_echecs(client, conn, org):
    conn.execute(
        "UPDATE consultant SET password_hash = ? WHERE id = ?", (auth.hash_password("bonmotdepasse"), org["CON"])
    )
    tri = people.get(conn, org["CON"])["trigram"]
    for _ in range(5):
        assert client.post("/connexion", data={"trigram": tri, "password": "faux"}).status_code == 400
    r = client.post("/connexion", data={"trigram": tri, "password": "bonmotdepasse"})
    assert r.status_code == 429 and "Trop d" in r.text


def test_cookie_falsifie(client, org):
    client.cookies.set(auth.COOKIE, f"{org['LEA']}.faux")
    assert client.get("/", follow_redirects=False).status_code == 303
