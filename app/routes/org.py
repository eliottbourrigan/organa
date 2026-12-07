"""Organigramme : l'entreprise, puis les consultants sans manager, puis leurs équipes."""

from fastapi import APIRouter, Depends, Request

from app import db, people
from app.auth import require_user
from app.web import screen

router = APIRouter()


@router.get("/organigramme")
def org_chart(request: Request, conn=Depends(db.get_db), user=Depends(require_user)):
    managed = {c["id"] for c in people.manageable(conn, user)}
    return screen(request, conn, user, "organigramme.html", "organigramme", tree=people.org_tree(conn), managed=managed)
