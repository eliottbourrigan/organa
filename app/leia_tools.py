"""Outils de Leia : chaque outil appelle la même fonction métier que le clic, avec les mêmes droits.

Lecture : exécutée tout de suite. Écriture (WRITES) : proposée à l'utilisateur, exécutée après sa confirmation.
"""

import json
from datetime import date, timedelta

from app import dates, invoices, leaves, missions, news, people, planning

STR, NUM = {"type": "string"}, {"type": "number"}
DATE = {"type": "string", "description": "Date AAAA-MM-JJ"}
TRI = {"type": "string", "description": "Trigramme du consultant, ex. JDO (vide : l'utilisateur)"}


def _tool(name, description, props=None, required=()):
    params = {"type": "object", "properties": props or {}, "required": list(required)}
    return {"type": "function", "function": {"name": name, "description": description, "parameters": params}}


SPECS = [
    _tool("whoami", "L'utilisateur connecté et les consultants dont il gère le planning."),
    _tool("list_consultants", "Tous les consultants : trigramme, nom, manager, leader."),
    _tool("get_week", "Planning d'une semaine (travail, staffing, présence par demi-journée).",
          {"consultant": TRI, "week": DATE}),
    _tool("get_budgets", "Jauges de jours staffés par mission pour un consultant et une semaine.",
          {"consultant": TRI, "week": DATE}),
    _tool("get_leave_balances", "Soldes de congés disponibles d'un consultant.", {"consultant": TRI}),
    _tool("list_missions", "Missions visibles par l'utilisateur, avec leur id."),
    _tool("get_mission", "Répartition des jours d'une mission par consultant (leaders).", {"mission_id": NUM},
          ["mission_id"]),
    _tool("list_news", "Dernières actualités de l'accueil."),
    _tool("list_pending_leaves", "Congés demandés en attente de validation (leaders)."),
    _tool("set_halfdays",
          "Remplit des demi-journées ouvrées d'une ligne du planning. row=work : value 'm:<mission_id>' ou "
          "'l:<CP_N|CP_N1|RTT|MAL|SS>' ; row=staffing : 'm:<mission_id>' ; row=presence : remote|office|client. "
          "value vide : effacer.",
          {"consultant": TRI, "row": {"type": "string", "enum": ["work", "staffing", "presence"]},
           "start_date": DATE, "end_date": DATE, "periods": {"type": "string", "enum": ["AM", "PM", "both"]},
           "value": STR},
          ["row", "start_date", "end_date", "value"]),
    _tool("add_news", "Publie une actualité (leaders).", {"text": STR}, ["text"]),
    _tool("delete_news", "Supprime une actualité (leaders).", {"news_id": NUM}, ["news_id"]),
    _tool("decide_leave", "Valide ou refuse les congés demandés d'un consultant entre deux dates (leaders).",
          {"consultant": TRI, "start_date": DATE, "end_date": DATE, "approve": {"type": "boolean"}},
          ["consultant", "start_date", "end_date", "approve"]),
    _tool("create_mission",
          "Crée une mission (leaders). kind : F forfait, R régie, I interne, AV avant-vente, FO formation. "
          "budget_mode : total|week|month.",
          {"client_trigram": STR, "name": STR, "kind": STR, "start_date": DATE, "end_date": DATE,
           "budget_mode": STR, "budget_days": NUM, "daily_rate": NUM},
          ["client_trigram", "name", "kind", "start_date"]),
    _tool("assign_consultant", "Affecte un consultant à une mission, avec ses limites optionnelles (leaders).",
          {"mission_id": NUM, "consultant": TRI, "days_total": NUM, "max_per_week": NUM, "max_per_month": NUM},
          ["mission_id", "consultant"]),
    _tool("create_invoice", "Crée la facture d'une mission pour un mois AAAA-MM (leaders).",
          {"mission_id": NUM, "month": STR}, ["mission_id", "month"]),
    _tool("set_leave_balances", "Fixe les soldes de congés d'un consultant (leaders).",
          {"consultant": TRI, "CP_N": NUM, "CP_N1": NUM, "RTT": NUM}, ["consultant"]),
]  # fmt: skip

WRITES = {
    "set_halfdays": "Modifier le planning",
    "add_news": "Publier une actualité",
    "delete_news": "Supprimer une actualité",
    "decide_leave": "Décider d'un congé",
    "create_mission": "Créer une mission",
    "assign_consultant": "Affecter un consultant",
    "create_invoice": "Créer une facture",
    "set_leave_balances": "Modifier des soldes de congés",
}


def _who(conn, user, trigram: str | None):
    if not trigram:
        return user
    person = people.by_trigram(conn, trigram)
    if person is None:
        raise people.Forbidden(f"Aucun consultant avec le trigramme {trigram}.")
    return person


def _day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        raise people.Forbidden(f"Date invalide : {value}.") from None


def _week(conn, user, args):
    target = people.require_manage(conn, user, _who(conn, user, args.get("consultant"))["id"])
    start = dates.parse_monday(args.get("week"))
    cells = planning.week(conn, target["id"], start)
    out = []
    for d in dates.week_days(start):
        for p in dates.PERIODS:
            c = cells.get((d.isoformat(), p))
            out.append({
                "date": d.isoformat(), "period": p, "workday": dates.is_workday(d),
                "work_mission_id": c and c["work_mission_id"], "leave": c and c["leave_type"],
                "leave_status": c and c["leave_status"], "staffing_mission_id": c and c["staffing_mission_id"],
                "presence": c and c["presence"],
            })  # fmt: skip
    return {"consultant": target["trigram"], "week": start.isoformat(), "halfdays": out}


def _visible_missions(conn, user):
    if user["is_leader"]:
        rows = missions.all_missions(conn)
    else:
        today = dates.today()
        ids = {c["id"] for c in people.manageable(conn, user)}
        rows = {m["id"]: m for cid in ids for m in planning.assigned_missions(conn, cid, today, today)}.values()
    keys = ("id", "name", "kind", "client_trigram", "budget_mode", "budget_days", "start_date", "end_date")
    return [{k: m[k] for k in keys} for m in rows]


def _set_halfdays(conn, user, a):
    target = _who(conn, user, a.get("consultant"))
    start, end = _day(a["start_date"]), _day(a["end_date"])
    if (end - start).days > 60:
        raise people.Forbidden("Plage trop longue : 60 jours au plus.")
    periods = dates.PERIODS if a.get("periods", "both") == "both" else (a["periods"],)
    cells = [
        f"{(start + timedelta(days=i)).isoformat()}:{p}"
        for i in range((end - start).days + 1)
        if dates.is_workday(start + timedelta(days=i))
        for p in periods
    ]
    return planning.apply(conn, user, target["id"], a["row"], ",".join(cells), a.get("value") or "")


def _client_id(conn, trigram):
    row = conn.execute("SELECT id FROM client WHERE trigram = ?", ((trigram or "").upper(),)).fetchone()
    if row is None:
        raise people.Forbidden(f"Aucun client avec le trigramme {trigram}.")
    return row["id"]


def _mission(conn, user, mission_id):
    people.require_leader(user)
    m = planning.get_mission(conn, int(mission_id))
    if m is None:
        raise people.Forbidden("Mission introuvable.")
    b = missions.breakdown(conn, m)
    rows = [{k: r[k] for k in ("trigram", "days_total", "consumed", "planned", "in_period")} for r in b["rows"]]
    return {"mission": dict(m), **{k: b[k] for k in ("budget", "allocated", "unallocated", "consumed", "planned")},
            "consultants": rows}  # fmt: skip


def run(conn, user, name: str, a: dict):
    """Exécute un outil pour l'utilisateur ; les fonctions métier vérifient les droits."""
    tri = a.get("consultant")
    match name:
        case "whoami":
            return {"me": {"trigram": user["trigram"], "name": f"{user['first_name']} {user['last_name']}",
                           "leader": bool(user["is_leader"])},
                    "manages": [c["trigram"] for c in people.manageable(conn, user)],
                    "today": dates.today().isoformat()}  # fmt: skip
        case "list_consultants":
            ids = {c["id"]: c["trigram"] for c in people.all_active(conn)}
            return [{"trigram": c["trigram"], "name": f"{c['first_name']} {c['last_name']}",
                     "manager": ids.get(c["manager_id"]), "leader": bool(c["is_leader"])}
                    for c in people.all_active(conn)]  # fmt: skip
        case "get_week":
            return _week(conn, user, a)
        case "get_budgets":
            target = people.require_manage(conn, user, _who(conn, user, tri)["id"])
            out = planning.budgets(conn, target["id"], dates.parse_monday(a.get("week")))
            return [{"mission": b["mission"]["name"], "gauges": b["gauges"]} for b in out]
        case "get_leave_balances":
            return leaves.balances(conn, people.require_manage(conn, user, _who(conn, user, tri)["id"])["id"])
        case "list_missions":
            return _visible_missions(conn, user)
        case "get_mission":
            return _mission(conn, user, a["mission_id"])
        case "list_news":
            return [{"id": n["id"], "text": n["text"], "date": n["created_at"]} for n in news.latest(conn)]
        case "list_pending_leaves":
            people.require_leader(user)
            return [{**p, "start": p["start"].isoformat(), "end": p["end"].isoformat()} for p in leaves.pending(conn)]
        case "set_halfdays":
            return _set_halfdays(conn, user, a)
        case "add_news":
            return {"id": news.add(conn, user, a.get("text", ""))}
        case "delete_news":
            news.delete(conn, user, int(a["news_id"]))
            return {"ok": True}
        case "decide_leave":
            n = leaves.decide(conn, user, _who(conn, user, tri)["id"], _day(a["start_date"]), _day(a["end_date"]),
                              bool(a.get("approve")))  # fmt: skip
            return {"halfdays": n}
        case "create_mission":
            fields = ("name", "kind", "start_date", "end_date", "budget_mode", "budget_days", "daily_rate")
            values = {k: str(a.get(k) or "") for k in fields}
            return {"id": missions.create(conn, user, client_id=_client_id(conn, a.get("client_trigram")),
                                          **{**values, "budget_mode": values["budget_mode"] or "total"})}  # fmt: skip
        case "assign_consultant":
            limits = {k: str(a.get(k) or "") for k in ("days_total", "max_per_week", "max_per_month")}
            missions.assign(conn, user, int(a["mission_id"]), _who(conn, user, tri)["id"], **limits)
            return {"ok": True}
        case "create_invoice":
            return {"id": invoices.create(conn, user, int(a["mission_id"]), str(a.get("month", "")))}
        case "set_leave_balances":
            target = _who(conn, user, tri)
            current = {b["type"]: b["total"] for b in leaves.balances(conn, target["id"])}
            leaves.set_balances(conn, user, target["id"], {t: float(a.get(t, current[t])) for t in leaves.COUNTED})
            return {"ok": True}
    raise people.Forbidden(f"Outil inconnu : {name}.")


def summary(name: str, args: dict) -> str:
    """Phrase montrée avant confirmation d'une écriture."""
    details = ", ".join(f"{k} : {v}" for k, v in args.items() if v not in (None, ""))
    return f"{WRITES.get(name, name)} ({details})"


def result_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)
