"""Connexion : trigramme + mot de passe ; la première fois, le consultant choisit son mot de passe."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from app import auth, db, people
from app.web import render

router = APIRouter()


def _safe_next(value: str) -> str:
    return value if value.startswith("/") and not value.startswith("//") else "/"


@router.get("/connexion")
def login_page(request: Request, next: str = "/"):
    return render(request, "connexion.html", next=_safe_next(next), trigram="", first=None, error=None)


@router.post("/connexion")
def login(
    request: Request,
    trigram: str = Form(""),
    password: str = Form(""),
    confirm: str | None = Form(None),
    next: str = Form("/"),
    conn=Depends(db.get_db),
):
    ip = request.client.host if request.client else "?"
    ctx = {"next": _safe_next(next), "trigram": trigram.strip().upper(), "first": None}
    if minutes := auth.blocked_minutes(conn, ip):
        return render(request, "connexion.html", 429, error=f"Trop d'essais. Réessaie dans {minutes} min.", **ctx)
    person = people.by_trigram(conn, trigram)
    if person and person["password_hash"] is None:  # première connexion
        if confirm is None:
            return render(request, "connexion.html", **{**ctx, "first": person}, error=None)
        error = None
        if len(password) < auth.MIN_PASSWORD:
            error = f"Le mot de passe fait au moins {auth.MIN_PASSWORD} caractères."
        elif password != confirm:
            error = "Les deux mots de passe sont différents."
        if error:
            return render(request, "connexion.html", 400, **{**ctx, "first": person}, error=error)
        conn.execute(
            "UPDATE consultant SET password_hash = ? WHERE id = ?", (auth.hash_password(password), person["id"])
        )
    elif not person or not auth.check_password(password, person["password_hash"]):
        auth.record_failure(conn, ip)
        return render(request, "connexion.html", 400, error="Trigramme ou mot de passe incorrect.", **ctx)
    auth.clear_failures(conn, ip)
    response = RedirectResponse(ctx["next"], status_code=303)
    auth.set_session(response, conn, person["id"])
    return response


@router.post("/deconnexion")
def logout():
    response = RedirectResponse("/connexion", status_code=303)
    response.delete_cookie(auth.COOKIE)
    return response
