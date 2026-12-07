"""Données de démo (`uv run organa seed`) : 30 consultants fictifs, 3 clients, 4 missions, deux semaines remplies."""

from datetime import timedelta

from app import dates, db, missions, people, planning

# (prénom, nom, trigramme du manager ou None, leader)
TEAM = [
    ("Claire", "Martin", None, True), ("Hugo", "Bernard", None, True),
    ("Sophie", "Laurent", "CMA", True), ("Thomas", "Petit", "CMA", False), ("Julie", "Durand", "CMA", False),
    ("Antoine", "Moreau", "SLA", False), ("Camille", "Simon", "SLA", False), ("Lucas", "Michel", "SLA", False),
    ("Léa", "Lefebvre", "SLA", False),
    ("Nicolas", "Leroy", "TPE", False), ("Emma", "Roux", "TPE", False), ("Maxime", "David", "TPE", False),
    ("Chloé", "Bertrand", "TPE", False), ("Louis", "Morel", "TPE", False),
    ("Inès", "Fournier", "HBE", False), ("Paul", "Girard", "HBE", False), ("Manon", "Bonnet", "HBE", False),
    ("Arthur", "Dupont", "IFO", False), ("Jeanne", "Lambert", "IFO", False), ("Victor", "Fontaine", "IFO", False),
    ("Alice", "Rousseau", "IFO", False),
    ("Gabriel", "Vincent", "PGI", False), ("Sarah", "Muller", "PGI", False), ("Raphaël", "Lefèvre", "PGI", False),
    ("Zoé", "Faure", "PGI", False), ("Hélène", "André", "PGI", False),
    ("Théo", "Mercier", "AMO", False), ("Lina", "Blanc", "AMO", False),
    ("Jules", "Guérin", "NLE", False), ("Margaux", "Boyer", "JDU", False),
]  # fmt: skip

CLIENTS = [("Interne", "INT"), ("SofCompany", "SOF"), ("DipCompany", "DIP")]

# (client, nom, type, mode, jours, début, fin, TJM, affectations : trigramme → (total, max/sem., max/mois))
MISSIONS = [
    ("INT", "Développement Organa", "I", "total", "", "2026-09-01", "", "",
     {t: (None, None, None) for t in ("CMA", "HBE", "SLA", "TPE", "JDU", "IFO", "PGI", "MBO", "CBE")}),
    ("SOF", "Power BI", "F", "total", "80", "2026-10-01", "2027-03-31", "850",
     {"AMO": (40, 4, None), "CSI": (30, None, None), "LMI": (10, None, None), "TME": (None, 3, None)}),
    ("DIP", "TMA", "R", "month", "20", "2026-01-05", "", "700",
     {"NLE": (None, None, 10), "ERO": (None, None, 10), "MDA": (None, None, 5), "JGU": (None, None, 5)}),
    ("DIP", "Taskforce Emails", "R", "week", "6", "2026-11-02", "2027-01-29", "750",
     {"ADU": (None, 3, None), "JLA": (None, 3, None), "VFO": (None, 2, None), "GVI": (None, 2, None)}),
]  # fmt: skip

NEWS = [
    "Bienvenue sur Organa : le planning, le staffing et les congés au même endroit.",
    "Séminaire d'équipe le vendredi 18 décembre : pensez à mettre votre présence au bureau.",
    "DipCompany renouvelle la TMA pour 2027.",
]


def run() -> str:
    conn = db.connect()
    try:
        if conn.execute("SELECT COUNT(*) FROM consultant").fetchone()[0]:
            return "La base contient déjà des consultants : rien n'est ajouté."
        with db.transaction(conn):
            _fill(conn)
        leaders = [r["trigram"] for r in conn.execute("SELECT trigram FROM consultant WHERE is_leader = 1")]
        return f"Démo prête. Leaders : {', '.join(leaders)}. Mot de passe choisi à la première connexion."
    finally:
        conn.close()


def _fill(conn) -> None:
    ids: dict[str, int] = {}
    for first, last, manager, leader in TEAM:
        cid = people.create(conn, first, last, ids.get(manager), leader)
        ids[conn.execute("SELECT trigram FROM consultant WHERE id = ?", (cid,)).fetchone()[0]] = cid
    boss = people.get(conn, ids["CMA"])
    for name, trigram in CLIENTS:
        conn.execute("INSERT INTO client(name, trigram) VALUES (?, ?)", (name, trigram))
    created = []
    for client, name, kind, mode, days, start, end, rate, team in MISSIONS:
        client_id = conn.execute("SELECT id FROM client WHERE trigram = ?", (client,)).fetchone()[0]
        mid = missions.create(
            conn, boss, client_id=client_id, name=name, kind=kind, start_date=start, end_date=end,
            budget_mode=mode, budget_days=days, daily_rate=rate,
        )  # fmt: skip
        for tri, (total, week, month) in team.items():
            missions.assign(conn, boss, mid, ids[tri], *(str(v) if v else "" for v in (total, week, month)))
        created.append((mid, kind, team))
    for cid in ids.values():
        for t, days in (("CP_N", 12.5), ("CP_N1", 5), ("RTT", 4)):
            conn.execute("INSERT INTO leave_balance(consultant_id, leave_type, days) VALUES (?, ?, ?)", (cid, t, days))
    for text in NEWS:
        conn.execute("INSERT INTO news(text, author_id) VALUES (?, ?)", (text, ids["CMA"]))
    _fill_weeks(conn, ids, created)


def _fill_weeks(conn, ids, created) -> None:
    """Deux semaines passées remplies, la semaine en cours jusqu'à hier, une demande de congés à valider."""
    monday = dates.monday(dates.today())
    days = [monday - timedelta(days=14) + timedelta(days=i) for i in range(14)]
    days += [d for d in dates.week_days(monday) if d < dates.today()]
    mission_of = {}
    for mid, kind, team in created:
        for tri in team:
            if kind != "I" or tri not in mission_of:
                mission_of[tri] = mid  # la mission staffée l'emporte sur l'interne
    for tri, mid in mission_of.items():
        user = people.get(conn, ids[tri])
        cells = [f"{d.isoformat()}:{p}" for d in days if dates.is_workday(d) for p in dates.PERIODS]
        if not cells:
            continue
        for i in range(0, len(cells), 10):  # par jour ouvré : contraintes appliquées dans l'ordre
            chunk = ",".join(cells[i : i + 10])
            planning.apply(conn, user, user["id"], "work", chunk, f"m:{mid}")
            planning.apply(conn, user, user["id"], "presence", chunk, "client" if i % 20 else "remote")
    camille = people.get(conn, ids["CSI"])
    next_week = monday + timedelta(days=7)
    leave = ",".join(f"{(next_week + timedelta(days=d)).isoformat()}:{p}" for d in (3, 4) for p in dates.PERIODS)
    planning.apply(conn, camille, camille["id"], "work", leave, "l:CP_N")
