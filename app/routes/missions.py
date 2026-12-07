"""Missions (leaders) : liste, création, affectations, répartition des jours."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response

from app import db, missions, people, planning
from app.auth import require_user
from app.web import render, screen

router = APIRouter()


def _leader(user=Depends(require_user)):
    people.require_leader(user)
    return user


@router.get("/missions")
def missions_page(request: Request, conn=Depends(db.get_db), user=Depends(_leader)):
    return screen(
        request, conn, user, "missions.html", "missions",
        missions=missions.all_missions(conn, include_ended=True), clients=missions.clients(conn),
        kinds=missions.KINDS, modes=missions.MODES,
    )  # fmt: skip


@router.post("/missions")
def create_mission(
    client_id: int = Form(0),
    name: str = Form(""),
    kind: str = Form("F"),
    start_date: str = Form(""),
    end_date: str = Form(""),
    budget_mode: str = Form("total"),
    budget_days: str = Form(""),
    daily_rate: str = Form(""),
    conn=Depends(db.get_db),
    user=Depends(_leader),
):
    mission_id = missions.create(
        conn, user, client_id=client_id, name=name, kind=kind, start_date=start_date, end_date=end_date,
        budget_mode=budget_mode, budget_days=budget_days, daily_rate=daily_rate,
    )  # fmt: skip
    return Response(headers={"HX-Redirect": f"/missions/{mission_id}"})


@router.post("/clients")
def create_client(name: str = Form(""), trigram: str = Form(""), conn=Depends(db.get_db), user=Depends(_leader)):
    missions.create_client(conn, user, name, trigram)
    return Response(headers={"HX-Redirect": "/missions"})


def _detail(conn, mission_id: int) -> dict:
    mission = planning.get_mission(conn, mission_id)
    if mission is None:
        raise HTTPException(404)
    return {
        "mission": mission,
        "b": missions.breakdown(conn, mission),
        "staffed": planning.is_staffed(mission),
        "candidates": people.all_active(conn),  # un consultant déjà affecté : ses limites sont mises à jour
        "kinds": missions.KINDS,
        "modes": missions.MODES,
    }


@router.get("/missions/{mission_id}")
def mission_page(request: Request, mission_id: int, conn=Depends(db.get_db), user=Depends(_leader)):
    return screen(request, conn, user, "mission.html", "missions", **_detail(conn, mission_id))


@router.post("/missions/{mission_id}/affectations")
def assign(
    request: Request,
    mission_id: int,
    consultant_id: int = Form(0),
    days_total: str = Form(""),
    max_per_week: str = Form(""),
    max_per_month: str = Form(""),
    conn=Depends(db.get_db),
    user=Depends(_leader),
):
    missions.assign(conn, user, mission_id, consultant_id, days_total, max_per_week, max_per_month)
    return render(request, "partials/_repartition.html", headers={"HX-Trigger": "saved"}, **_detail(conn, mission_id))


@router.post("/missions/{mission_id}/affectations/{consultant_id}/retirer")
def unassign(request: Request, mission_id: int, consultant_id: int, conn=Depends(db.get_db), user=Depends(_leader)):
    missions.unassign(conn, user, mission_id, consultant_id)
    return render(request, "partials/_repartition.html", headers={"HX-Trigger": "saved"}, **_detail(conn, mission_id))
