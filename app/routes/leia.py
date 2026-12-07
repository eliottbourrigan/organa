"""API de Leia (JSON, appelée par le composant Alpine de la barre latérale)."""

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse

from app import db, leia
from app.auth import require_user

router = APIRouter()


@router.post("/api/leia")
def chat(payload: dict = Body(...), conn=Depends(db.get_db), user=Depends(require_user)):
    try:
        return leia.step(conn, user, leia.clean(payload.get("messages")))
    except leia.Unavailable as e:
        return JSONResponse({"detail": str(e)}, status_code=503)
