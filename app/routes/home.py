"""Accueil : actualités, liens rapides, état de la semaine, congés à valider (leaders)."""

from datetime import date

from fastapi import APIRouter, Depends, Form, Request, Response

from app import dates, db, leaves, news, people, planning
from app.auth import require_user
from app.web import render, screen

router = APIRouter()


def _home_context(conn, user) -> dict:
    start = dates.monday(dates.today())
    team = [c for c in people.manageable(conn, user)[1:]]
    return {
        "news": news.latest(conn),
        "missing": planning.missing(conn, user["id"], start),
        "team_missing": [c for c in team if planning.missing(conn, c["id"], start)],
        "team_size": len(team),
        "week_number": start.isocalendar().week,
        "pending": leaves.pending(conn) if user["is_leader"] else [],
    }


@router.get("/")
def home(request: Request, conn=Depends(db.get_db), user=Depends(require_user)):
    return screen(request, conn, user, "accueil.html", "accueil", **_home_context(conn, user))


@router.post("/actualites")
def add_news(request: Request, text: str = Form(""), conn=Depends(db.get_db), user=Depends(require_user)):
    news.add(conn, user, text)
    return render(request, "partials/_news.html", user=user, news=news.latest(conn), headers={"HX-Trigger": "saved"})


@router.post("/actualites/{news_id}/supprimer")
def delete_news(request: Request, news_id: int, conn=Depends(db.get_db), user=Depends(require_user)):
    news.delete(conn, user, news_id)
    return render(request, "partials/_news.html", user=user, news=news.latest(conn), headers={"HX-Trigger": "saved"})


@router.post("/conges/decision")
def decide_leave(
    request: Request,
    consultant_id: int = Form(...),
    start: date = Form(...),
    end: date = Form(...),
    approve: int = Form(1),
    leave_type: str | None = Form(None),
    conn=Depends(db.get_db),
    user=Depends(require_user),
):
    leaves.decide(conn, user, consultant_id, start, end, bool(approve), leave_type)
    return render(request, "partials/_pending.html", pending=leaves.pending(conn), headers={"HX-Trigger": "saved"})


@router.post("/aide/{tab}")
def help_seen(tab: str, conn=Depends(db.get_db), user=Depends(require_user)):
    conn.execute("INSERT OR IGNORE INTO help_seen(consultant_id, tab) VALUES (?, ?)", (user["id"], tab[:20]))
    return Response(status_code=204)
