"""Règles du planning : staffing déduit du travail sous contraintes, congés, droits, verrou de facturation."""

from datetime import date

import pytest

from app import dates, invoices, leaves, people, planning

WEEK = "2026-12-07:AM,2026-12-07:PM,2026-12-08:AM,2026-12-08:PM,2026-12-09:AM,2026-12-09:PM"
FOUR = ",".join(WEEK.split(",")[:4])


def cell(conn, cid, day, period="AM"):
    return conn.execute(
        "SELECT * FROM halfday WHERE consultant_id = ? AND day = ? AND period = ?", (cid, day, period)
    ).fetchone()


def test_paques_et_feries():
    assert dates.easter(2026) == date(2026, 4, 5)
    assert date(2026, 4, 6) in dates.holidays(2026)  # lundi de Pâques
    assert not dates.is_workday(date(2026, 12, 25))
    assert not dates.is_workday(date(2026, 12, 12))  # samedi
    assert dates.is_workday(date(2026, 12, 7))


def test_trigramme_et_doublon(conn):
    assert people.trigram_for("John", "Doe") == "JDO"
    assert people.trigram_for("Élise", "Ô") == "EOX"
    a = people.create(conn, "Jean", "Dupont")
    b = people.create(conn, "Julie", "Dupuis")
    assert people.get(conn, a)["trigram"] == "JDU" and people.get(conn, b)["trigram"] == "JDP"


def test_staffing_suit_le_travail_jusqu_a_la_limite(conn, org):
    con = people.get(conn, org["CON"])
    result = planning.apply(conn, con, con["id"], "work", WEEK, f"m:{org['staffed']}")
    # max 2 j par semaine pour CON : 4 demi-journées staffées, 2 hachurées
    assert result == {"cells": 6, "unstaffed": 2}
    assert cell(conn, con["id"], "2026-12-08", "PM")["staffing_mission_id"] == org["staffed"]
    assert cell(conn, con["id"], "2026-12-09", "AM")["staffing_mission_id"] is None
    assert cell(conn, con["id"], "2026-12-09", "AM")["work_mission_id"] == org["staffed"]


def test_budget_de_la_mission_par_semaine(conn, org):
    leader = people.get(conn, org["LEA"])
    people_ = [org["CON"], org["MAN"]]
    from app import missions

    missions.assign(conn, leader, org["staffed"], org["MAN"])  # sans limite propre
    for cid in people_:
        planning.apply(conn, leader, cid, "work", WEEK, f"m:{org['staffed']}")
    staffed = conn.execute("SELECT COUNT(*) FROM halfday WHERE staffing_mission_id = ?", (org["staffed"],)).fetchone()[
        0
    ]
    assert staffed == 6  # budget 3 j par semaine pour toute la mission


def test_staffing_explicite_refuse_au_dela(conn, org):
    con = people.get(conn, org["CON"])
    planning.apply(conn, con, con["id"], "work", WEEK, f"m:{org['internal']}")
    planning.apply(conn, con, con["id"], "staffing", FOUR, f"m:{org['staffed']}")  # 4 demi-journées : ok
    with pytest.raises(people.Forbidden, match="max par semaine"):
        planning.apply(conn, con, con["id"], "staffing", "2026-12-09:AM", f"m:{org['staffed']}")


def test_mission_non_affectee_refusee(conn, org):
    out = people.get(conn, org["OUT"])
    with pytest.raises(people.Forbidden):
        planning.apply(conn, out, out["id"], "work", "2026-12-07:AM", f"m:{org['staffed']}")


def test_droits_du_manager(conn, org):
    leader, man, con, out = (people.get(conn, org[k]) for k in ("LEA", "MAN", "CON", "OUT"))
    assert people.can_manage(conn, leader, con["id"])  # les consultants de ses consultants
    assert people.can_manage(conn, man, con["id"])
    assert not people.can_manage(conn, con, man["id"])
    with pytest.raises(people.Forbidden):
        planning.apply(conn, out, con["id"], "presence", "2026-12-07:AM", "remote")


def test_conges_demandes_puis_valides(conn, org):
    leader, con = people.get(conn, org["LEA"]), people.get(conn, org["CON"])
    leaves.set_balances(conn, leader, con["id"], {"CP_N": 1, "CP_N1": 0, "RTT": 0})
    planning.apply(conn, con, con["id"], "work", "2026-12-10:AM,2026-12-10:PM", "l:CP_N")
    assert leaves.available(conn, con["id"], "CP_N") == 0
    with pytest.raises(people.Forbidden, match="Solde insuffisant"):
        planning.apply(conn, con, con["id"], "work", "2026-12-11:AM", "l:CP_N")
    [p] = leaves.pending(conn)
    assert p["days"] == 1
    with pytest.raises(people.Forbidden):
        leaves.decide(conn, con, con["id"], p["start"], p["end"], True)  # seuls les leaders valident
    assert leaves.decide(conn, leader, con["id"], p["start"], p["end"], True) == 2
    assert cell(conn, con["id"], "2026-12-10")["leave_status"] == "validated"
    planning.apply(conn, con, con["id"], "work", "2026-12-11:AM", "l:MAL")  # maladie : sans solde ni validation
    assert cell(conn, con["id"], "2026-12-11")["leave_status"] == "validated"


def test_ferie_ignore_et_selection_vide_refusee(conn, org):
    con = people.get(conn, org["CON"])
    with pytest.raises(people.Forbidden):
        planning.apply(conn, con, con["id"], "presence", "2026-12-25:AM", "remote")


def test_facture_et_verrou(conn, org):
    leader, con = people.get(conn, org["LEA"]), people.get(conn, org["CON"])
    planning.apply(conn, con, con["id"], "work", FOUR, f"m:{org['staffed']}")
    invoice_id = invoices.create(conn, leader, org["staffed"], "2026-12")
    inv = invoices.get(conn, invoice_id)
    assert inv["number"] == "FA-2026-001" and inv["days"] == 2 and inv["amount_cents"] == 140000
    with pytest.raises(people.Forbidden, match="déjà facturé"):
        planning.apply(conn, con, con["id"], "work", "2026-12-07:AM", "")
    with pytest.raises(people.Forbidden, match="déjà facturé"):
        invoices.create(conn, leader, org["staffed"], "2026-12")


def test_fusion_des_cases():
    from app.routes.planning import EMPTY, _blocks, _regions

    m = {**EMPTY, "key": ("m", 1), "text": "TMA"}
    unstaffed = {**EMPTY, "key": ("u", 1), "hatched": True}
    days = [(m, m), (m, m), (m, unstaffed), (EMPTY, EMPTY), (EMPTY, EMPTY)]
    blocks = _blocks(days, _regions(days))
    # réalisé = staffé sur 2 demi-journées : un bloc sur les deux lignes ; puis non staffé : deux blocs ;
    # les cases vides restent séparées
    assert [(b["row"], b["col"], b["span"]) for b in blocks] == [
        ("both", 1, 2), ("work", 3, 1), ("staffing", 3, 1),
        ("work", 4, 1), ("staffing", 4, 1), ("work", 5, 1), ("staffing", 5, 1),
    ]  # fmt: skip
    assert blocks[0]["am_end"] is False and blocks[1]["am_end"] is True and blocks[-1]["last"]
    assert [b["text"] for b in blocks if b["text"]] == ["TMA"]  # libellé une seule fois par zone


def test_contour_d_un_seul_tenant():
    """Réalisé toute la semaine sur une mission, staffé sauf le mercredi : un polygone qui passe au-dessus."""
    from app.routes.planning import EMPTY, _outlines, _regions

    m = {**EMPTY, "key": ("m", 1), "tone": 2}
    hole = {**EMPTY, "key": ("u", 1), "tone": 2}
    days = [(m, m)] * 4 + [(m, hole)] * 2 + [(m, m)] * 4
    zone = _regions(days)
    assert set(zone.values()) == {1} and (1, 4) not in zone
    sides = {(o["row"], o["col"]): o["sides"] for o in _outlines(days, zone)}
    assert sides[("work", 5)] == "ol-t ol-b"  # mercredi matin : le contour passe sous le réalisé
    assert sides[("staffing", 4)] == "ol-b ol-r"  # mardi après-midi : il remonte
    assert sides[("work", 1)] == "ol-t ol-l"


def test_presence_fusionnee():
    from app.routes.planning import _mark_new, _presence

    items = [("office", False)] * 3 + [("remote", False)] * 2 + [(None, False)] * 3 + [(None, True)] * 2
    blocks = _presence(items)
    assert [(b["col"], b["span"], b["label"]) for b in blocks[:2]] == [(1, 3, "Bureau"), (4, 2, "Télétravail")]
    assert len(blocks) == 7  # les cases vides et fériées restent séparées
    _mark_new(blocks, "presence", {4})
    assert [b["new"] for b in blocks[:3]] == [False, True, False]


def test_conge_sur_trois_lignes(conn, org):
    from app.routes.planning import _context

    con = people.get(conn, org["CON"])
    planning.apply(conn, con, con["id"], "presence", "2026-12-08:AM", "office")
    planning.apply(conn, con, con["id"], "work", "2026-12-08:AM,2026-12-08:PM", "l:MAL")
    assert planning.week(conn, con["id"], date(2026, 12, 7))[("2026-12-08", "AM")]["presence"] is None
    with pytest.raises(people.Forbidden):
        planning.apply(conn, con, con["id"], "presence", "2026-12-08:PM", "remote")
    ctx = _context(conn, con, con["id"], "2026-12-07")
    leave = [b for b in ctx["blocks"] if b["row"] == "all"]
    assert [(b["col"], b["span"]) for b in leave] == [(3, 2)]
    assert not [b for b in ctx["presence"] if b["col"] in (3, 4)]
