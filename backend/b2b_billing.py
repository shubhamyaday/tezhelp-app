"""Monthly GST invoices for office clients.

An invoice is built from three things: the client's monthly fee, a credit for days nobody verified was at the site, and repair jobs
marked billable and closed that month. A draft can be rebuilt as often as needed; issuing it gives it a number and locks the repairs onto it.
GST is 18%. CGST + SGST when the client is in the same state as us (first two digits of the GSTIN), IGST otherwise.
"""
import re
from datetime import date, datetime, timedelta
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    from backend.b2b_attendance import ensure_day, ist_now, _at
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    from b2b_attendance import ensure_day, ist_now, _at

billing_router = APIRouter(prefix="/api")

GST_RATE = 18.0
SAC = "9985"                  # support services; confirm with your accountant
DUE_DAYS = 7
VERIFIED = ("checked_in", "checked_out", "present")


class ExtraLine(BaseModel):
    description: str = Field(min_length=2, max_length=120)
    amount: float = Field(ge=-1_000_000, le=1_000_000)         # before GST; negative for a discount


class DraftPatch(BaseModel):
    extra_lines: Optional[List[ExtraLine]] = None
    waive_credit: Optional[bool] = None
    note: Optional[str] = Field(default=None, max_length=300)


class GenerateIn(BaseModel):
    client_id: str
    month: str = Field(pattern=r"^\d{4}-\d{2}$")


class PayIn(BaseModel):
    amount: float = Field(gt=0, le=100_000_000)               # money received
    tds: float = Field(default=0, ge=0, le=10_000_000)        # tax the client deducted and will deposit for us
    method: Literal["bank", "upi", "cheque", "cash", "other"] = "bank"
    reference: str = Field(default="", max_length=60)
    date: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class VoidIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


# ---------------------------------------------------------------- helpers
def month_range(m: str) -> tuple:
    try:
        first = date.fromisoformat(m + "-01")
    except ValueError:
        raise HTTPException(400, "Month must look like 2026-12")
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return first, last


def fy_of(d: date) -> str:
    y = d.year if d.month >= 4 else d.year - 1
    return f"{y % 100:02d}-{(y + 1) % 100:02d}"


async def service_days(month: str, client_id: Optional[str] = None) -> dict:
    """Per client: site-days that have ended, and how many of them nobody was verified at. Leave and no-shows both count as missed."""
    first, last = month_range(month)
    top = min(last, today_ist())
    out: dict = {}
    if first > top:
        return out
    d = first
    while d <= top:
        await ensure_day(d.isoformat(), client_id=client_id)
        d += timedelta(days=1)
    now = ist_now()
    q = {"date": {"$gte": first.isoformat(), "$lte": top.isoformat()}, **({"client_id": client_id} if client_id else {})}
    groups: dict = {}
    async for r in db.b2b_attendance.find(q, {"_id": 0}):
        if _at(r["date"], r["end"]) > now:
            continue                                                       # the shift has not finished yet
        g = groups.setdefault((r["client_id"], r["site_id"], r["date"]), {"ok": False})
        if r["status"] in VERIFIED:
            g["ok"] = True
    for (cid, _sid, dt), g in groups.items():
        o = out.setdefault(cid, {"days": 0, "missed": 0, "missed_dates": []})
        o["days"] += 1
        if not g["ok"]:
            o["missed"] += 1
            o["missed_dates"].append(dt)
    return out


def money_split(subtotal: float, same_state: bool) -> dict:
    sub = r2(subtotal)
    if same_state:
        half = r2(sub * GST_RATE / 200)
        cgst, sgst, igst = half, half, 0.0
    else:
        cgst, sgst, igst = 0.0, 0.0, r2(sub * GST_RATE / 100)
    gross = r2(sub + cgst + sgst + igst)
    total = float(round(gross))
    return {"subtotal": sub, "cgst": cgst, "sgst": sgst, "igst": igst, "round_off": r2(total - gross), "total": total}


def _state(gstin: str) -> str:
    g = (gstin or "").strip()
    return g[:2] if len(g) >= 2 and g[:2].isdigit() else ""


async def _build(client: dict, month: str, keep: Optional[dict] = None) -> dict:
    keep = keep or {}
    cfg = await get_settings()
    first, last = month_range(month)
    fee = r2(client.get("monthly_fee") or 0)
    lines = []
    if fee > 0:
        lines.append({"kind": "service", "description": f"Office facility care, {client.get('plan', '')} plan, {first.strftime('%B %Y')}".replace(" ,", ""), "qty": 1, "rate": fee, "amount": fee})
    sd = (await service_days(month, client["id"])).get(client["id"], {"days": 0, "missed": 0, "missed_dates": []})
    credit = 0.0
    if fee > 0 and sd["days"] and sd["missed"] and not keep.get("waive_credit"):
        credit = -r2(fee * sd["missed"] / sd["days"])
        lines.append({"kind": "credit", "description": f"Credit for {sd['missed']} of {sd['days']} service days with no verified staff on site", "qty": 1, "rate": credit, "amount": credit})
    tq = {"client_id": client["id"], "status": "closed", "billable": True, "cost": {"$gt": 0}, "closed_at": {"$regex": f"^{month}"}, "$or": [{"invoice_id": {"$exists": False}}, {"invoice_id": None}, {"invoice_id": keep.get("id", "-")}]}
    ticket_ids = []
    async for t in db.b2b_tickets.find(tq, {"_id": 0}).sort("closed_at", 1):
        ticket_ids.append(t["id"])
        lines.append({"kind": "repair", "description": f"Repair {t['ticket_no']}: {t['title']}", "qty": 1, "rate": r2(t["cost"]), "amount": r2(t["cost"]), "ticket_id": t["id"]})
    replacement_ids = []
    async for rp in db.b2b_replacements.find({"client_id": client["id"], "status": "assigned", "price": {"$gt": 0}, "date": {"$regex": f"^{month}"}, "$or": [{"invoice_id": {"$exists": False}}, {"invoice_id": None}, {"invoice_id": keep.get("id", "-")}]}, {"_id": 0}).sort("date", 1):
        replacement_ids.append(rp["id"])
        lines.append({"kind": "replacement", "description": f"Replacement {rp['role']} for {rp['date']} at {rp.get('site_name', '')}", "qty": 1, "rate": r2(rp["price"]), "amount": r2(rp["price"]), "replacement_id": rp["id"]})
    for e in keep.get("extra_lines") or []:
        lines.append({"kind": "extra", "description": e["description"], "qty": 1, "rate": r2(e["amount"]), "amount": r2(e["amount"])})
    if not lines:
        raise HTTPException(400, "Nothing to bill for this month. Set a monthly fee on the client first.")
    sub = r2(sum(l["amount"] for l in lines))
    if sub < 0:
        raise HTTPException(400, "The credits are larger than the charges")
    seller = _state(cfg.get("business_gstin", ""))
    buyer = _state(client.get("gst_no", "")) or seller
    same = (seller == buyer)
    return {"lines": lines, "service_days": sd, "ticket_ids": ticket_ids, "replacement_ids": replacement_ids, "place_of_supply": buyer, "intra_state": same, **money_split(sub, same)}


def _public(inv: dict) -> dict:
    out = {k: v for k, v in inv.items() if k != "_id"}
    paid = r2((inv.get("paid_amount") or 0) + (inv.get("tds_amount") or 0))
    out["balance"] = r2(max(0, inv["total"] - paid)) if inv["status"] in ("issued", "paid") else 0
    out["overdue"] = inv["status"] == "issued" and out["balance"] > 0 and (inv.get("due_date") or "9999") < today_ist().isoformat()
    return out


async def _get(iid: str) -> dict:
    inv = await db.b2b_invoices.find_one({"id": iid}, {"_id": 0})
    if not inv:
        raise HTTPException(404, "Invoice not found")
    return inv


# ---------------------------------------------------------------- endpoints
@billing_router.get("/admin/b2b/invoices")
async def list_invoices(month: Optional[str] = None, status: Optional[str] = None, client_id: Optional[str] = None, admin: dict = Depends(admin_only)):
    q: dict = {}
    if month:
        q["month"] = month
    if status:
        q["status"] = status
    if client_id:
        q["client_id"] = client_id
    rows = [_public(i) async for i in db.b2b_invoices.find(q, {"_id": 0}).sort([("month", -1), ("client_name", 1)])]
    live = [r for r in rows if r["status"] in ("issued", "paid")]
    totals = {"billed": r2(sum(r["total"] for r in live)), "collected": r2(sum((r.get("paid_amount") or 0) + (r.get("tds_amount") or 0) for r in live)),
              "outstanding": r2(sum(r["balance"] for r in live)), "overdue": r2(sum(r["balance"] for r in live if r["overdue"])), "drafts": sum(1 for r in rows if r["status"] == "draft")}
    return {"invoices": rows, "totals": totals}


@billing_router.post("/admin/b2b/invoices/generate")
async def generate(body: GenerateIn, admin: dict = Depends(admin_only)):
    c = await db.b2b_clients.find_one({"id": body.client_id}, {"_id": 0})
    if not c:
        raise HTTPException(404, "Client not found")
    first, _ = month_range(body.month)
    if first > today_ist().replace(day=1):
        raise HTTPException(400, "You can't bill a month that hasn't started")
    existing = await db.b2b_invoices.find_one({"client_id": c["id"], "month": body.month, "status": {"$ne": "void"}}, {"_id": 0})
    if existing and existing["status"] != "draft":
        raise HTTPException(409, f"{existing['number']} is already {existing['status']} for this month")
    built = await _build(c, body.month, existing)
    head = {"client_name": c["name"], "client_gstin": c.get("gst_no", ""), "client_address": c.get("billing_address", ""), "sac": SAC, "gst_rate": GST_RATE}
    if existing:
        await db.b2b_invoices.update_one({"id": existing["id"]}, {"$set": {**head, **built, "updated_at": now_iso()}})
        iid = existing["id"]
    else:
        iid = uid()
        await db.b2b_invoices.insert_one({"id": iid, "client_id": c["id"], "month": body.month, "status": "draft", "number": None, "note": "", "waive_credit": False, "extra_lines": [],
                                          "paid_amount": 0, "tds_amount": 0, "payments": [], "created_at": now_iso(), **head, **built})
        await audit(admin, "b2b_invoice_drafted", "b2b_invoice", iid, {"client_id": c["id"], "month": body.month})
    return _public(await _get(iid))


@billing_router.get("/admin/b2b/invoices/{iid}")
async def get_invoice(iid: str, admin: dict = Depends(admin_only)):
    return _public(await _get(iid))


@billing_router.put("/admin/b2b/invoices/{iid}")
async def edit_draft(iid: str, body: DraftPatch, admin: dict = Depends(admin_only)):
    inv = await _get(iid)
    if inv["status"] != "draft":
        raise HTTPException(409, "Only a draft can be edited")
    keep = {"id": iid, "extra_lines": [e.model_dump() for e in body.extra_lines] if body.extra_lines is not None else inv.get("extra_lines", []),
            "waive_credit": inv.get("waive_credit") if body.waive_credit is None else body.waive_credit}
    c = await db.b2b_clients.find_one({"id": inv["client_id"]}, {"_id": 0}) or {}
    built = await _build({**c, "id": inv["client_id"]}, inv["month"], keep)
    sets = {**built, "extra_lines": keep["extra_lines"], "waive_credit": keep["waive_credit"], "updated_at": now_iso()}
    if body.note is not None:
        sets["note"] = body.note.strip()
    await db.b2b_invoices.update_one({"id": iid}, {"$set": sets})
    return _public(await _get(iid))


@billing_router.post("/admin/b2b/invoices/{iid}/issue")
async def issue(iid: str, admin: dict = Depends(admin_only)):
    inv = await _get(iid)
    if inv["status"] != "draft":
        raise HTTPException(409, "This invoice is already issued")
    fy = fy_of(today_ist())
    c = await db.counters.find_one_and_update({"id": f"b2b_inv_{fy}"}, {"$inc": {"n": 1}}, upsert=True, return_document=True)
    number = f"TH/{fy}/{c['n']:04d}"
    today = today_ist()
    await db.b2b_invoices.update_one({"id": iid, "status": "draft"}, {"$set": {"status": "issued", "number": number, "issued_on": today.isoformat(), "due_date": (today + timedelta(days=DUE_DAYS)).isoformat(), "issued_at": now_iso()}})
    if inv.get("ticket_ids"):
        await db.b2b_tickets.update_many({"id": {"$in": inv["ticket_ids"]}}, {"$set": {"invoice_id": iid}})
    if inv.get("replacement_ids"):
        await db.b2b_replacements.update_many({"id": {"$in": inv["replacement_ids"]}}, {"$set": {"invoice_id": iid}})
    await audit(admin, "b2b_invoice_issued", "b2b_invoice", iid, {"number": number, "total": inv["total"]})
    return _public(await _get(iid))


@billing_router.post("/admin/b2b/invoices/{iid}/pay")
async def pay(iid: str, body: PayIn, admin: dict = Depends(admin_only)):
    inv = await _get(iid)
    if inv["status"] not in ("issued", "paid"):
        raise HTTPException(409, "Issue the invoice before recording a payment")
    due = r2(inv["total"] - (inv.get("paid_amount") or 0) - (inv.get("tds_amount") or 0))
    if r2(body.amount + body.tds) > due + 0.01:
        raise HTTPException(400, f"That is more than the balance of {due:.2f}")
    when = body.date or today_ist().isoformat()
    if when > today_ist().isoformat():
        raise HTTPException(400, "The payment date can't be in the future")
    paid = r2((inv.get("paid_amount") or 0) + body.amount)
    tds = r2((inv.get("tds_amount") or 0) + body.tds)
    done = r2(paid + tds) >= inv["total"] - 0.01
    await db.b2b_invoices.update_one({"id": iid}, {"$set": {"paid_amount": paid, "tds_amount": tds, "status": "paid" if done else "issued", **({"paid_on": when} if done else {})},
                                                    "$push": {"payments": {"amount": body.amount, "tds": body.tds, "method": body.method, "reference": body.reference.strip(), "date": when, "by": admin.get("name"), "at": now_iso()}}})
    await audit(admin, "b2b_invoice_payment", "b2b_invoice", iid, {"amount": body.amount, "tds": body.tds})
    return _public(await _get(iid))


@billing_router.post("/admin/b2b/invoices/{iid}/void")
async def void(iid: str, body: VoidIn, admin: dict = Depends(admin_only)):
    inv = await _get(iid)
    if inv["status"] == "void":
        raise HTTPException(409, "Already void")
    if inv["status"] == "paid" or (inv.get("paid_amount") or 0) > 0:
        raise HTTPException(409, "A payment is recorded against this invoice. Refund it outside the app first.")
    await db.b2b_invoices.update_one({"id": iid}, {"$set": {"status": "void", "void_reason": body.reason.strip(), "voided_at": now_iso()}})
    await db.b2b_tickets.update_many({"invoice_id": iid}, {"$unset": {"invoice_id": ""}})
    await audit(admin, "b2b_invoice_void", "b2b_invoice", iid, {"reason": body.reason})
    return _public(await _get(iid))


@billing_router.get("/admin/b2b/invoices/{iid}/pdf")
async def pdf(iid: str, admin: dict = Depends(admin_only)):
    from fpdf import FPDF
    inv = _public(await _get(iid))
    cfg = await get_settings()
    p = FPDF()
    p.add_page()
    p.set_auto_page_break(True, 15)
    p.set_font("Helvetica", "B", 18)
    p.cell(0, 10, "TAX INVOICE" if inv["status"] != "draft" else "DRAFT INVOICE (not valid)", new_x="LMARGIN", new_y="NEXT")
    p.set_font("Helvetica", "", 10)
    p.multi_cell(0, 5, f"{cfg.get('business_name', '')}\n{cfg.get('business_address', '')}\nGSTIN: {cfg.get('business_gstin', '')}")
    p.ln(3)
    p.cell(95, 5, f"Invoice no: {inv.get('number') or '-'}")
    p.cell(0, 5, f"Month: {inv['month']}", new_x="LMARGIN", new_y="NEXT")
    p.cell(95, 5, f"Date: {inv.get('issued_on') or '-'}")
    p.cell(0, 5, f"Due: {inv.get('due_date') or '-'}", new_x="LMARGIN", new_y="NEXT")
    p.ln(3)
    p.set_font("Helvetica", "B", 10)
    p.cell(0, 5, "Bill to", new_x="LMARGIN", new_y="NEXT")
    p.set_font("Helvetica", "", 10)
    p.multi_cell(0, 5, f"{inv['client_name']}\n{inv.get('client_address') or ''}\nGSTIN: {inv.get('client_gstin') or 'Unregistered'}   Place of supply: {inv.get('place_of_supply') or '-'}")
    p.ln(4)
    p.set_font("Helvetica", "B", 10)
    p.cell(140, 7, "Description", border=1)
    p.cell(0, 7, "Amount (Rs.)", border=1, align="R", new_x="LMARGIN", new_y="NEXT")
    p.set_font("Helvetica", "", 10)
    for l in inv["lines"]:
        text = l["description"] if l["kind"] == "credit" else f"{l['description']}  (SAC {inv['sac']})"
        h = 6 * len(p.multi_cell(140, 6, text, dry_run=True, output="LINES"))
        x, y = p.get_x(), p.get_y()
        p.multi_cell(140, 6, text, border=1, new_x="RIGHT", new_y="TOP")
        p.set_xy(x + 140, y)
        p.cell(0, h, f"{l['amount']:,.2f}", border=1, align="R")
        p.set_xy(x, y + h)
    rows = [("Subtotal", inv["subtotal"])]
    if inv["intra_state"]:
        rows += [(f"CGST @ {GST_RATE / 2:g}%", inv["cgst"]), (f"SGST @ {GST_RATE / 2:g}%", inv["sgst"])]
    else:
        rows += [(f"IGST @ {GST_RATE:g}%", inv["igst"])]
    if inv["round_off"]:
        rows.append(("Round off", inv["round_off"]))
    rows.append(("Total", inv["total"]))
    p.ln(2)
    for k, v in rows:
        p.set_font("Helvetica", "B" if k == "Total" else "", 10)
        p.cell(140, 6, k, align="R")
        p.cell(0, 6, f"{v:,.2f}", align="R", new_x="LMARGIN", new_y="NEXT")
    if inv.get("note"):
        p.ln(4)
        p.set_font("Helvetica", "", 9)
        p.multi_cell(0, 5, inv["note"])
    p.ln(6)
    p.set_font("Helvetica", "", 8)
    p.multi_cell(0, 4, "This is a computer-generated invoice. Please pay within the due date. Late payments may pause service.")
    data = bytes(p.output())
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{(inv.get("number") or "draft").replace("/", "-")}.pdf"'})


class BusinessIn(BaseModel):
    business_name: str = Field(min_length=2, max_length=100)
    business_gstin: str = Field(default="", max_length=20)
    business_address: str = Field(default="", max_length=300)

    @field_validator("business_gstin")
    @classmethod
    def _gstin(cls, v):
        v = v.strip().upper()
        if v and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", v):
            raise ValueError("That GSTIN doesn't look right. It has 15 characters, like 06ABCDE1234F1Z5.")
        return v


@billing_router.get("/admin/b2b/business")
async def get_business(admin: dict = Depends(admin_only)):
    s = await get_settings()
    return {k: s.get(k, "") for k in ("business_name", "business_gstin", "business_address")}


@billing_router.put("/admin/b2b/business")
async def set_business(body: BusinessIn, admin: dict = Depends(admin_only)):
    await get_settings()
    await db.settings.update_one({"id": "global"}, {"$set": body.model_dump()})
    await audit(admin, "b2b_business_updated", "settings", "global")
    return body.model_dump()
