"""API de Leia (JSON, appelée par le composant Alpine de la barre latérale)."""

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from app import db, leia
from app.auth import require_user

router = APIRouter()


def _step(conn, user, payload: dict, decision: bool | None):
    messages = leia.clean(payload.get("messages"))
    if decision is None:
        leia.close_stale(messages)
    try:
        return leia.step(conn, user, messages, decision)
    except leia.Unavailable as e:
        return JSONResponse({"detail": str(e)}, status_code=503)


@router.post("/api/leia")
def chat(payload: dict = Body(...), conn=Depends(db.get_db), user=Depends(require_user)):
    return _step(conn, user, payload, None)


@router.post("/api/leia/confirmer")
def confirm(payload: dict = Body(...), conn=Depends(db.get_db), user=Depends(require_user)):
    return _step(conn, user, payload, True)


@router.post("/api/leia/refuser")
def refuse(payload: dict = Body(...), conn=Depends(db.get_db), user=Depends(require_user)):
    return _step(conn, user, payload, False)
