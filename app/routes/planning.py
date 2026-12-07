"""Planning d'un consultant : semaine par demi-journée (travail, staffing, présence), budgets, congés."""

import json
from datetime import timedelta

from fastapi import APIRouter, Depends, Form, Request

from app import dates, db, leaves, people, planning
from app.auth import require_user
from app.web import render, screen

router = APIRouter()
ROWS = [("work", "Réalisé"), ("staffing", "Staffé"), ("presence", "Présence")]
PERIOD_LABELS = {"AM": "matin", "PM": "après-midi"}
EMPTY = {"key": None, "text": "", "tone": None, "hatched": False, "title": ""}


def _work(c, missions: dict, holiday: bool) -> dict:
    """Ligne Réalisé : mission, congé (hachuré tant qu'il est demandé) ou férié."""
    if holiday:
        return {**EMPTY, "key": ("h",), "text": "Férié", "hatched": True, "title": "Férié"}
    work = c and missions.get(c["work_mission_id"])
    if work:
        return {**EMPTY, "key": ("m", work["id"]), "text": work["name"], "tone": work["tone"],
                "title": f"{work['client_name']} — {work['name']}"}  # fmt: skip
    if c and c["leave_type"]:
        label = leaves.LEAVES[c["leave_type"]][0]
        requested = c["leave_status"] == "requested"
        return {**EMPTY, "key": ("l", c["leave_type"], c["leave_status"]), "text": label, "tone": 0,
                "hatched": requested, "title": label + (" (demandé)" if requested else "")}  # fmt: skip
    return EMPTY


def _staffing(c, missions: dict, holiday: bool) -> dict:
    """Ligne Staffé : mission staffée, ou hachures quand le réalisé est staffable mais pas staffé."""
    if holiday:
        return {**EMPTY, "key": ("h",), "hatched": True, "title": "Férié"}
    staffed = c and missions.get(c["staffing_mission_id"])
    if staffed:
        return {**EMPTY, "key": ("m", staffed["id"]), "text": staffed["name"], "tone": staffed["tone"],
                "title": f"Staffé : {staffed['name']}"}  # fmt: skip
    work = c and missions.get(c["work_mission_id"])
    if work and planning.is_staffed(work):
        return {**EMPTY, "key": ("u", work["id"]), "tone": work["tone"], "hatched": True, "title": "Non staffé"}
    return EMPTY


def _blocks(halfdays: list[tuple[dict, dict]]) -> list[dict]:
    """Blocs affichés des lignes Réalisé et Staffé.

    Des demi-journées successives au réalisé ET au staffé identiques forment un seul bloc ; quand réalisé et staffé
    sont la même mission (ou un férié), le bloc couvre les deux lignes. Les cases vides ne se fusionnent pas.
    """
    out, i = [], 0
    while i < len(halfdays):
        work, staff = halfdays[i]
        j = i + 1
        if work["key"] or staff["key"]:
            while j < len(halfdays) and (halfdays[j][0]["key"], halfdays[j][1]["key"]) == (work["key"], staff["key"]):
                j += 1
        place = {"col": i + 1, "span": j - i, "am_end": (j - 1) % 2 == 0, "last": j == len(halfdays)}
        if work["key"] and work["key"] == staff["key"]:
            out.append({**work, **place, "row": "both"})
        else:
            out += [{**work, **place, "row": "work"}, {**staff, **place, "row": "staffing"}]
        i = j
    return out


def _context(conn, user, consultant_id: int | None, semaine: str | None) -> dict:
    target = people.require_manage(conn, user, consultant_id or user["id"])
    start = dates.parse_monday(semaine)
    end = start + timedelta(days=4)
    cells = planning.week(conn, target["id"], start)
    assigned = planning.assigned_missions(conn, target["id"], start, end)
    used_ids = {c[k] for c in cells.values() for k in ("work_mission_id", "staffing_mission_id") if c[k]}
    missions = {m["id"]: m for m in assigned}
    missions.update({i: planning.get_mission(conn, i) for i in used_ids - missions.keys()})
    today = dates.today()
    days = []
    for d in dates.week_days(start):
        holiday = not dates.is_workday(d)
        days.append({"date": d, "label": dates.JOURS_COURTS[d.weekday()], "today": d == today, "holiday": holiday})
    halfdays, buttons, presence = [], [], []
    for d in days:
        for p in dates.PERIODS:
            c = cells.get((d["date"].isoformat(), p))
            work, staff = _work(c, missions, d["holiday"]), _staffing(c, missions, d["holiday"])
            halfdays.append((work, staff))
            i = len(halfdays)
            when = f"{d['label']} {d['date'].day} {PERIOD_LABELS[p]}"
            pres = c["presence"] if c and not d["holiday"] else None
            presence.append({"col": i, "icon": pres, "am_end": p == "AM", "last": i == 10, "off": d["holiday"]})
            titles = (work["title"], staff["title"], planning.PRESENCES.get(pres, ""))
            for (key, label), title in zip(ROWS, titles, strict=True):
                aria = f"{when}, {label}" + (f" : {title}" if title else "")
                cell_id = f"{d['date'].isoformat()}:{p}"
                buttons.append(
                    {"row": key, "col": i, "index": i - 1, "id": cell_id, "disabled": d["holiday"], "aria": aria}
                )
    return {
        "target": target,
        "team": people.manageable(conn, user),
        "start": start,
        "week_number": start.isocalendar().week,
        "week_label": dates.week_label(start),
        "prev": start - timedelta(days=7),
        "next": start + timedelta(days=7),
        "is_current": start == dates.monday(today),
        "this_week": dates.monday(today),
        "days": days,
        "rows": ROWS,
        "blocks": _blocks(halfdays),
        "presence": presence,
        "buttons": buttons,
        "assigned": assigned,
        "staffed": [m for m in assigned if planning.is_staffed(m)],
        "leave_types": leaves.LEAVES,
        "presences": planning.PRESENCES,
        "budgets": planning.budgets(conn, target["id"], start),
        "balances": leaves.balances(conn, target["id"]),
        "month_label": dates.MOIS_LONGS[start.month - 1],
    }


@router.get("/planning")
def planning_page(
    request: Request,
    c: int | None = None,
    semaine: str | None = None,
    conn=Depends(db.get_db),
    user=Depends(require_user),
):
    return screen(request, conn, user, "planning.html", "planning", **_context(conn, user, c, semaine))


@router.get("/partials/planning")
def planning_partial(
    request: Request,
    c: int | None = None,
    semaine: str | None = None,
    conn=Depends(db.get_db),
    user=Depends(require_user),
):
    return render(request, "partials/_planning.html", user=user, **_context(conn, user, c, semaine))


@router.post("/planning/{consultant_id}/cases")
def set_cells(
    request: Request,
    consultant_id: int,
    row: str = Form(...),
    cells: str = Form(...),
    value: str = Form(""),
    semaine: str = Form(""),
    conn=Depends(db.get_db),
    user=Depends(require_user),
):
    result = planning.apply(conn, user, consultant_id, row, cells, value)
    trigger = {"saved": True}
    if n := result["unstaffed"]:
        s = "s" if n > 1 else ""
        trigger["toast"] = f"{n} demi-journée{s} non staffée{s} : limite atteinte."
    ctx = _context(conn, user, consultant_id, semaine)
    return render(request, "partials/_planning.html", headers={"HX-Trigger": json.dumps(trigger)}, user=user, **ctx)


@router.post("/planning/{consultant_id}/soldes")
def set_balances(
    request: Request,
    consultant_id: int,
    CP_N: float = Form(0),
    CP_N1: float = Form(0),
    RTT: float = Form(0),
    semaine: str = Form(""),
    conn=Depends(db.get_db),
    user=Depends(require_user),
):
    people.require_manage(conn, user, consultant_id)
    leaves.set_balances(conn, user, consultant_id, {"CP_N": CP_N, "CP_N1": CP_N1, "RTT": RTT})
    ctx = _context(conn, user, consultant_id, semaine)
    return render(request, "partials/_planning.html", headers={"HX-Trigger": "saved"}, user=user, **ctx)
