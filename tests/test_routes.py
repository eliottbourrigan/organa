"""Chaque écran : un test nominal et un test de refus (droits, données invalides)."""

from app import people, planning

HTMX = {"HX-Request": "true"}


def test_accueil(client, org, login):
    login(org["CON"])
    r = client.get("/")
    assert r.status_code == 200 and "Bonjour, Chloé" in r.text and "Congés à valider" not in r.text
    assert 'href="/missions"' not in r.text  # onglet réservé aux leaders
    assert "Bienvenue sur Organa" in r.text
    assert client.post("/aide/accueil").status_code == 204
    assert "Bienvenue sur Organa" not in client.get("/").text  # l'aide ne revient pas


def test_actualites(client, org, login):
    login(org["CON"])
    assert client.post("/actualites", data={"text": "Coucou"}, headers=HTMX).status_code == 403
    login(org["LEA"])
    r = client.post("/actualites", data={"text": "Séminaire vendredi"}, headers=HTMX)
    assert r.status_code == 200 and "Séminaire vendredi" in r.text and "<html" not in r.text
    assert r.headers["hx-trigger"] == "saved"
    assert client.post("/actualites", data={"text": "  "}, headers=HTMX).status_code == 403
    news_id = r.text.split("/actualites/")[1].split("/")[0]
    assert "Séminaire" not in client.post(f"/actualites/{news_id}/supprimer", headers=HTMX).text


def test_planning_page_et_droits(client, conn, org, login):
    login(org["MAN"])
    r = client.get(f"/planning?c={org['CON']}&semaine=2026-12-09")
    assert r.status_code == 200 and "7 – 11 décembre 2026" in r.text and "TMA" in r.text
    assert client.get(f"/partials/planning?c={org['CON']}", headers=HTMX).status_code == 200
    assert client.get(f"/planning?c={org['OUT']}").status_code == 403
    assert client.get(f"/planning?c={org['LEA']}").status_code == 403  # pas son manager


def test_planning_cases(client, conn, org, login):
    login(org["CON"])
    cells = "2026-12-07:AM,2026-12-07:PM,2026-12-08:AM,2026-12-08:PM,2026-12-09:AM"
    r = client.post(
        f"/planning/{org['CON']}/cases", data={"row": "work", "cells": cells, "value": f"m:{org['staffed']}"},
        headers=HTMX,
    )  # fmt: skip
    assert r.status_code == 200 and "is-hatched" in r.text
    assert '"saved": true' in r.headers["hx-trigger"] and "non staff" in r.headers["hx-trigger"]
    r = client.post(
        f"/planning/{org['CON']}/cases", data={"row": "presence", "cells": "x", "value": "remote"}, headers=HTMX
    )
    assert r.status_code == 403 and r.text == "Sélection invalide."
    r = client.post(
        f"/planning/{org['MAN']}/cases", data={"row": "presence", "cells": cells, "value": "remote"}, headers=HTMX
    )
    assert r.status_code == 403


def test_soldes(client, conn, org, login):
    login(org["MAN"])
    data = {"CP_N": 10, "CP_N1": 2, "RTT": 3}
    assert client.post(f"/planning/{org['CON']}/soldes", data=data, headers=HTMX).status_code == 403
    login(org["LEA"])
    assert client.post(f"/planning/{org['CON']}/soldes", data=data, headers=HTMX).status_code == 200
    assert conn.execute("SELECT SUM(days) FROM leave_balance").fetchone()[0] == 15


def test_conges_decision(client, conn, org, login):
    con = login(org["CON"])
    conn.execute("INSERT INTO leave_balance VALUES (?, 'RTT', 2)", (con["id"],))
    planning.apply(conn, con, con["id"], "work", "2026-12-10:AM", "l:RTT")
    form = {"consultant_id": con["id"], "start": "2026-12-10", "end": "2026-12-10", "approve": 1}
    assert client.post("/conges/decision", data=form, headers=HTMX).status_code == 403
    login(org["LEA"])
    assert "Valider" in client.get("/").text
    r = client.post("/conges/decision", data=form, headers=HTMX)
    assert r.status_code == 200 and "Aucune demande" in r.text


def test_organigramme(client, conn, org, login):
    login(org["MAN"])
    r = client.get("/organigramme")
    assert r.status_code == 200 and "MOI" in r.text
    assert f"/planning?c={org['CON']}" in r.text and f"/planning?c={org['LEA']}" not in r.text


def test_missions_reservees_aux_leaders(client, org, login):
    login(org["CON"])
    assert client.get("/missions").status_code == 403
    assert client.get("/documents").status_code == 403
    assert client.post("/missions", data={"name": "X"}, headers=HTMX).status_code == 403


def test_creer_mission_et_affecter(client, conn, org, login):
    login(org["LEA"])
    assert client.get("/missions").status_code == 200
    client_id = conn.execute("SELECT id FROM client").fetchone()[0]
    form = {"client_id": client_id, "name": "Audit", "kind": "F", "start_date": "2026-12-01", "budget_days": ""}
    r = client.post("/missions", data=form, headers=HTMX)
    assert r.status_code == 403 and "Budget" in r.text
    r = client.post("/missions", data={**form, "budget_days": "12,5", "daily_rate": "900"}, headers=HTMX)
    mission_id = int(r.headers["hx-redirect"].rsplit("/", 1)[1])
    m = planning.get_mission(conn, mission_id)
    assert m["budget_days"] == 12.5 and m["budget_mode"] == "total" and m["daily_rate_cents"] == 90000
    assert "Audit" in client.get(f"/missions/{mission_id}").text
    r = client.post(
        f"/missions/{mission_id}/affectations", data={"consultant_id": org["CON"], "days_total": "5"}, headers=HTMX
    )
    assert r.status_code == 200 and "Chloé Onet" in r.text
    r = client.post(
        f"/missions/{mission_id}/affectations", data={"consultant_id": org["CON"], "days_total": "-1"}, headers=HTMX
    )
    assert r.status_code == 403
    r = client.post(f"/missions/{mission_id}/affectations/{org['CON']}/retirer", headers=HTMX)
    assert "Personne n'est affecté" in r.text
    assert client.get("/missions/999").status_code == 404


def test_nouveau_client(client, conn, org, login):
    login(org["LEA"])
    assert client.post("/clients", data={"name": "Sof", "trigram": "SOF"}, headers=HTMX).headers["hx-redirect"]
    assert client.post("/clients", data={"name": "Autre", "trigram": "SOF"}, headers=HTMX).status_code == 403


def test_facture(client, conn, org, login):
    con = people.get(conn, org["CON"])
    planning.apply(conn, con, con["id"], "work", "2026-12-07:AM,2026-12-07:PM", f"m:{org['staffed']}")
    login(org["LEA"])
    assert client.get("/documents").status_code == 200
    r = client.post("/documents/factures", data={"mission_id": org["internal"], "month": "2026-12"}, headers=HTMX)
    assert r.status_code == 403
    r = client.post("/documents/factures", data={"mission_id": org["staffed"], "month": "2026-12"}, headers=HTMX)
    page = client.get(r.headers["hx-redirect"])
    assert page.status_code == 200 and "FA-2026-001" in page.text and "840,00 €" in page.text  # 700 € + TVA
    assert client.get("/documents/factures/999").status_code == 404
