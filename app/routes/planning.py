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
EMPTY = {"key": None, "client": "", "text": "", "tone": None, "hatched": False, "title": ""}
OUTLINED = ("m", "l")  # missions et congés ont un contour ; non staffé et férié restent de simples hachures


def _work(c, missions: dict, holiday: bool) -> dict:
    """Ligne Réalisé : mission, congé (hachuré tant qu'il est demandé) ou férié."""
    if holiday:
        return {**EMPTY, "key": ("h",), "text": "Férié", "hatched": True, "title": "Férié"}
    work = c and missions.get(c["work_mission_id"])
    if work:
        return {**EMPTY, "key": ("m", work["id"]), "client": work["client_trigram"], "text": work["name"],
                "tone": work["tone"],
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
        return {**EMPTY, "key": ("m", staffed["id"]), "client": staffed["client_trigram"], "text": staffed["name"],
                "tone": staffed["tone"],
                "title": f"Staffé : {staffed['name']}"}  # fmt: skip
    work = c and missions.get(c["work_mission_id"])
    if work and planning.is_staffed(work):
        return {**EMPTY, "key": ("u", work["id"]), "tone": work["tone"], "hatched": True, "title": "Non staffé"}
    return EMPTY


def _regions(halfdays: list[tuple[dict, dict]]) -> dict[tuple[int, int], int]:
    """Zones d'un seul tenant : (ligne 0 réalisé | 1 staffé, demi-journée) → numéro de zone, cases à contour seules.

    Une mission réalisée et staffée sur des cases qui se touchent forme une seule zone, donc un seul contour.
    """
    keys = {(r, i): halfdays[i][r]["key"] for i in range(len(halfdays)) for r in (0, 1)}
    zone, n = {}, 0
    for start, key in keys.items():
        if start in zone or not key or key[0] not in OUTLINED:
            continue
        n, todo = n + 1, [start]
        while todo:
            r, i = todo.pop()
            if (r, i) in zone or keys.get((r, i)) != key:
                continue
            zone[(r, i)] = n
            todo += [(1 - r, i), (r, i - 1), (r, i + 1)]
    return zone


def _outlines(halfdays, zone) -> list[dict]:
    """Un trait sur chaque côté de case qui borde une autre zone : ensemble, ils dessinent le polygone."""
    out = []
    for (r, i), z in zone.items():
        sides = [
            ("t", r == 0 or zone.get((0, i)) != z),
            ("b", r == 1 or zone.get((1, i)) != z),
            ("l", zone.get((r, i - 1)) != z),
            ("r", zone.get((r, i + 1)) != z),
        ]
        row = "work" if r == 0 else "low" if halfdays[i][1]["key"][0] == "l" else "staffing"
        sides = " ".join(f"ol-{s}" for s, on in sides if on)
        out.append({"row": row, "col": i + 1, "tone": halfdays[i][r]["tone"], "sides": sides})
    return out


def _blocks(halfdays: list[tuple[dict, dict]], zone) -> list[dict]:
    """Blocs affichés des lignes Réalisé et Staffé.

    Des demi-journées successives au réalisé ET au staffé identiques forment un seul bloc ; quand réalisé et staffé
    sont la même mission (ou un férié), le bloc couvre les deux lignes ; un congé couvre aussi
    la présence. Les cases vides ne se fusionnent pas.
    Le libellé n'est écrit qu'une fois par zone, dans son plus grand bloc.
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
            rows = 3 if work["key"][0] == "l" else 2
            row = "all" if rows == 3 else "both"
            out.append({**work, **place, "row": row, "zone": zone.get((0, i)), "area": rows * (j - i)})
        else:
            out.append({**work, **place, "row": "work", "zone": zone.get((0, i)), "area": j - i})
            out.append({**staff, **place, "row": "staffing", "zone": zone.get((1, i)), "area": j - i})
        i = j
    best = {}
    for b in out:
        if b["zone"] and b["area"] > best.get(b["zone"], {"area": 0})["area"]:
            best[b["zone"]] = b
    for b in out:
        b["outlined"] = bool(b["zone"])
        if b["zone"] and best[b["zone"]] is not b:
            b["text"], b["client"] = "", ""
    return out


def _presence(items: list[tuple[str | None, bool]]) -> list[dict]:
    """Blocs de la ligne Présence : demi-journées successives au même lieu fusionnées ; libellé dès 2 cases."""
    out, i = [], 0
    while i < len(items):
        icon, off = items[i]
        j = i + 1
        while icon and j < len(items) and items[j] == (icon, off):
            j += 1
        label = planning.PRESENCES[icon] if icon and j - i > 1 else ""
        out.append({"col": i + 1, "span": j - i, "icon": icon, "label": label, "off": off,
                    "am_end": (j - 1) % 2 == 0, "last": j == len(items), "row": "presence"})  # fmt: skip
        i = j
    return out


def _mark_new(blocks: list[dict], row: str, indexes: set[int]) -> None:
    """Marque les blocs que l'utilisateur vient de remplir : ils apparaissent avec une courte animation."""
    rows = {row, "both", "all"} if row in ("work", "staffing") else {row}
    for b in blocks:
        b["new"] = b["row"] in rows and not indexes.isdisjoint(range(b["col"] - 1, b["col"] - 1 + b["span"]))


def _context(conn, user, consultant_id: int | None, semaine: str | None, changed=("", "")) -> dict:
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
    halfdays, buttons, presence, ids, leaves_at = [], [], [], [], set()
    for d in days:
        for p in dates.PERIODS:
            c = cells.get((d["date"].isoformat(), p))
            work, staff = _work(c, missions, d["holiday"]), _staffing(c, missions, d["holiday"])
            leave = work["key"] and work["key"][0] == "l"
            if leave:
                staff = {**work, "text": "", "client": ""}  # le congé couvre les trois lignes
            halfdays.append((work, staff))
            i = len(halfdays)
            when = f"{d['label']} {d['date'].day} {PERIOD_LABELS[p]}"
            cell_id = f"{d['date'].isoformat()}:{p}"
            ids.append(cell_id)
            pres = c["presence"] if c and not d["holiday"] else None
            presence.append((pres, d["holiday"]))
            if leave:
                leaves_at.add(len(ids) - 1)
            titles = (work["title"], staff["title"], planning.PRESENCES.get(pres, ""))
            for (key, label), title in zip(ROWS, titles, strict=True):
                aria = f"{when}, {label}" + (f" : {title}" if title else "")
                off = d["holiday"] or (leave and key != "work")  # sur un congé, seul le réalisé se modifie
                buttons.append({"row": key, "col": i, "index": i - 1, "id": cell_id, "disabled": off, "aria": aria})
    zone = _regions(halfdays)
    blocks = _blocks(halfdays, zone)
    presence = [b for b in _presence(presence) if b["col"] - 1 not in leaves_at]
    picked = set(changed[1].split(","))
    _mark_new(blocks + presence, changed[0], {k for k, cell_id in enumerate(ids) if cell_id in picked})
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
        "blocks": blocks,
        "outlines": _outlines(halfdays, zone),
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
    ctx = _context(conn, user, consultant_id, semaine, changed=(row, cells))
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
