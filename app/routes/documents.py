"""Documents (leaders) : factures créées à partir des jours staffés d'une mission sur un mois."""

import json
from datetime import timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import Response

from app import dates, db, invoices, missions, people, planning
from app.auth import require_user
from app.web import render, screen

router = APIRouter()


def _leader(user=Depends(require_user)):
    people.require_leader(user)
    return user


@router.get("/documents")
def documents_page(request: Request, conn=Depends(db.get_db), user=Depends(_leader)):
    staffed = [m for m in missions.all_missions(conn, include_ended=True) if planning.is_staffed(m)]
    last_month = dates.today().replace(day=1) - timedelta(days=1)
    return screen(
        request, conn, user, "documents.html", "documents",
        missions=staffed, invoices=invoices.all_invoices(conn), default_month=last_month.strftime("%Y-%m"),
    )  # fmt: skip


@router.post("/documents/factures")
def create_invoice(mission_id: int = Form(0), month: str = Form(""), conn=Depends(db.get_db), user=Depends(_leader)):
    invoice_id = invoices.create(conn, user, mission_id, month)
    return Response(headers={"HX-Redirect": f"/documents/factures/{invoice_id}"})


@router.get("/documents/factures/{invoice_id}")
def invoice_page(request: Request, invoice_id: int, conn=Depends(db.get_db), user=Depends(_leader)):
    invoice = invoices.get(conn, invoice_id)
    if invoice is None:
        raise HTTPException(404)
    vat = round(invoice["amount_cents"] * invoices.VAT)
    return render(
        request, "facture.html", invoice=invoice, lines=json.loads(invoice["lines"]), vat=vat,
        total=invoice["amount_cents"] + vat, company=db.setting(conn, "company_address", "") or "",
    )  # fmt: skip
