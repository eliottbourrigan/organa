"""Planning d'un consultant : semaine par demi-journée (travail, staffing, présence), budgets, congés."""

import json
from datetime import timedelta

from fastapi import APIRouter, Depends, Form, Request

from app import dates, db, leaves, people, planning
from app.auth import require_user
from app.web import render, screen

router = APIRouter()
ROWS = [("work", "Travail"), ("staffing", "Staffing"), ("presence", "Présence")]
PERIOD_LABELS = {"AM": "matin", "PM": "après-midi"}


def _cell(row: str, c, missions: dict, day, holiday: bool) -> dict:
    """Ce qu'affiche une case : texte court, teinte, hachures (non acquis), info-bulle."""
    out = {"text": "", "tone": None, "hatched": False, "title": "", "icon": None}
    if holiday:
        return {**out, "hatched": True, "title": "Férié", "text": "Férié" if row == "work" else ""}
    if c is None:
        return out
    work = missions.get(c["work_mission_id"])
    if row == "work" and work:
        return {
            **out,
            "text": work["client_trigram"],
            "tone": work["tone"],
            "title": f"{work['client_name']} — {work['name']}",
        }
    if row == "work" and c["leave_type"]:
        label, code, _ = leaves.LEAVES[c["leave_type"]]
        requested = c["leave_status"] == "requested"
        return {
            **out,
            "text": code,
            "tone": 0,
            "hatched": requested,
            "title": label + (" (demandé)" if requested else ""),
        }
    if row == "staffing":
        staffed = missions.get(c["staffing_mission_id"])
        if staffed:
            return {
                **out,
                "text": staffed["client_trigram"],
                "tone": staffed["tone"],
                "title": f"Staffé : {staffed['name']}",
            }
        if work and planning.is_staffed(work):
            return {**out, "tone": work["tone"], "hatched": True, "title": "Non staffé"}
    if row == "presence" and c["presence"]:
        return {**out, "icon": c["presence"], "title": planning.PRESENCES[c["presence"]]}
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
    grid = [
        {
            "key": key,
            "label": label,
            "cells": [
                {
                    "id": f"{d['date'].isoformat()}:{p}",
                    "aria": f"{d['label']} {d['date'].day} {PERIOD_LABELS[p]}, {label}",
                    "disabled": d["holiday"],
                    "period": p,
                    **_cell(key, cells.get((d["date"].isoformat(), p)), missions, d["date"], d["holiday"]),
                }
                for d in days
                for p in dates.PERIODS
            ],
        }
        for key, label in ROWS
    ]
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
        "grid": grid,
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
