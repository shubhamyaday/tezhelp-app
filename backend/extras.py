"""Service reviews (admin-moderated), payment history with GST invoices, and the admin revenue view."""
from collections import defaultdict
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from fpdf import FPDF
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

extras_router = APIRouter(prefix="/api")


async def admin_only(user: dict = Depends(current_user)) -> dict:
    if user.get("role") != "admin":
        raise HTTPException(403, "Admins only")
    return user


# ================================================================== REVIEWS
class ReviewIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=600)


@extras_router.get("/bookings/{bid}/review")
async def my_review(bid: str, user: dict = Depends(current_user)):
    return await db.reviews.find_one({"booking_id": bid, "user_id": user["id"]}, {"_id": 0})


@extras_router.post("/bookings/{bid}/review")
async def add_review(bid: str, body: ReviewIn, user: dict = Depends(current_user)):
    b = await db.bookings.find_one({"id": bid, "user_id": user["id"]}, {"_id": 0})
    if not b:
        raise HTTPException(404, "Booking not found")
    if b["status"] != "completed":
        raise HTTPException(400, "You can rate a visit once it is completed")
    if await db.reviews.find_one({"booking_id": bid}):
        raise HTTPException(409, "You have already rated this visit")
    r = {"id": uid(), "booking_id": bid, "user_id": user["id"], "customer_name": (user.get("name") or "Customer").split(" ")[0],
         "service_id": b["service_id"], "service_name": b.get("service_name"), "rating": body.rating, "comment": body.comment.strip(),
         "status": "pending", "created_at": now_iso()}
    try:
        await db.reviews.insert_one(dict(r))
    except DuplicateKeyError:
        raise HTTPException(409, "You have already rated this visit")
    return r


async def ratings_map() -> dict:
    out = {}
    async for x in db.reviews.aggregate([{"$match": {"status": "approved"}},
                                         {"$group": {"_id": "$service_id", "avg": {"$avg": "$rating"}, "n": {"$sum": 1}}}]):
        out[x["_id"]] = {"rating_avg": round(x["avg"], 1), "rating_count": x["n"]}
    return out


@extras_router.get("/catalog/services/{sid}/reviews")
async def service_reviews(sid: str):
    return await db.reviews.find({"service_id": sid, "status": "approved"},
                                 {"_id": 0, "id": 1, "customer_name": 1, "rating": 1, "comment": 1, "created_at": 1}).sort("created_at", -1).to_list(20)


@extras_router.get("/admin/reviews")
async def admin_reviews(admin: dict = Depends(admin_only)):
    return await db.reviews.find({}, {"_id": 0}).sort("created_at", -1).to_list(300)


class ModerateIn(BaseModel):
    status: Literal["approved", "hidden", "pending"]


@extras_router.put("/admin/reviews/{rid}")
async def moderate_review(rid: str, body: ModerateIn, admin: dict = Depends(admin_only)):
    res = await db.reviews.update_one({"id": rid}, {"$set": {"status": body.status, "moderated_by": admin["id"], "moderated_at": now_iso()}})
    if not res.matched_count:
        raise HTTPException(404, "Review not found")
    await audit(admin, f"review_{body.status}", "review", rid)
    return {"ok": True}


# ================================================================== PAYMENTS + INVOICES
def _split(amount: float, gst: float) -> tuple[float, float]:
    return r2(amount - gst), r2(gst)


async def user_payments(user_id: str) -> list[dict]:
    out = []
    async for o in db.orders.find({"user_id": user_id, "status": "PAID"}, {"_id": 0}):
        gst, rate = 0.0, 18.0
        if o["kind"] == "booking":
            b = await db.bookings.find_one({"id": o["ref_id"]}, {"_id": 0, "gst": 1, "code": 1, "service_name": 1, "household_snapshot": 1, "lines": 1})
            gst = float((b or {}).get("gst") or 0)
            lines = (b or {}).get("lines") or []
            hh = (b or {}).get("household_snapshot")
        else:
            q = (o.get("intent") or {}).get("quote") or {}
            gst, rate, lines, hh = float(q.get("gst") or 0), float(q.get("gst_rate") or 18), [], None
        taxable, gst = _split(o["amount"], gst)
        out.append({"id": f"o_{o['id']}", "date": o.get("paid_at") or o["created_at"], "kind": o["kind"], "description": o["description"],
                    "amount": r2(o["amount"]), "taxable": taxable, "gst": gst, "gst_rate": rate, "payment_ref": o.get("razorpay_payment_id"),
                    "lines": lines, "household": hh})
    async for p in db.payments_log.find({"user_id": user_id, "kind": "autopay"}, {"_id": 0}):
        sub = await db.subscriptions.find_one({"razorpay_subscription_id": p["subscription_id"]}, {"_id": 0, "intent": 1})
        q = ((sub or {}).get("intent") or {}).get("quote") or {}
        taxable, gst = _split(p["amount"], float(q.get("gst") or 0))
        out.append({"id": f"a_{p['id']}", "date": p["at"], "kind": "membership", "description": f"{q.get('name', 'TezHelp Membership')} · monthly autopay",
                    "amount": r2(p["amount"]), "taxable": taxable, "gst": gst, "gst_rate": float(q.get("gst_rate") or 18),
                    "payment_ref": p.get("razorpay_payment_id"), "lines": [], "household": None, "autopay": True})
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


@extras_router.get("/payments")
async def payment_history(user: dict = Depends(current_user)):
    return [{k: v for k, v in p.items() if k not in ("lines", "household")} for p in await user_payments(user["id"])]


@extras_router.post("/payments/{pid}/invoice-link")
async def invoice_link(pid: str, user: dict = Depends(current_user)):
    if not any(p["id"] == pid for p in await user_payments(user["id"])):
        raise HTTPException(404, "Payment not found")
    return {"url": f"/api/payments/{pid}/invoice.pdf?token={make_token({'sub': user['id'], 'pid': pid, 'purpose': 'invoice'}, 15)}"}


async def invoice_number(pid: str, paid_at: str) -> str:
    inv = await db.invoices.find_one({"payment_id": pid})
    if inv:
        return inv["number"]
    d = datetime.fromisoformat(paid_at.replace("Z", "+00:00")).astimezone(IST)
    fy = d.year if d.month >= 4 else d.year - 1
    series = f"TH/{fy}-{str(fy + 1)[2:]}"
    c = await db.counters.find_one_and_update({"id": series}, {"$inc": {"n": 1}}, upsert=True, return_document=True)
    number = f"{series}/{c['n']:05d}"
    try:
        await db.invoices.insert_one({"payment_id": pid, "number": number, "created_at": now_iso()})
    except DuplicateKeyError:  # concurrent first download: keep the number that won
        return (await db.invoices.find_one({"payment_id": pid}))["number"]
    return number


def _t(s) -> str:
    return str(s or "").replace("₹", "Rs. ").replace("—", "-").replace("–", "-").encode("latin-1", "replace").decode("latin-1")


@extras_router.get("/payments/{pid}/invoice.pdf")
async def invoice_pdf(pid: str, token: str):
    data = read_token(token, "invoice")
    if data.get("pid") != pid:
        raise HTTPException(401, "Invalid link")
    user = await db.users.find_one({"id": data["sub"]}, {"_id": 0})
    p = next((x for x in await user_payments(data["sub"]) if x["id"] == pid), None)
    if not p or not user:
        raise HTTPException(404, "Payment not found")
    s = await get_settings()
    number = await invoice_number(pid, p["date"])
    hh = p.get("household") or await db.households.find_one({"user_id": user["id"], "archived": {"$ne": True}}, {"_id": 0}) or {}
    # Place of supply: CGST+SGST inside the supplier's state (Uttar Pradesh, PIN 20xxxx-28xxxx), otherwise IGST.
    pin = str(hh.get("pincode") or "")
    intra = pin[:2] in {str(i) for i in range(20, 29)} and pin[:3] not in {"246", "247", "248", "249", "262", "263"}  # exclude Uttarakhand

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, "TAX INVOICE", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    for ln in (s.get("business_name"), s.get("business_address"), f"GSTIN: {s.get('business_gstin')}"):
        pdf.multi_cell(0, 5, _t(ln), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    paid = datetime.fromisoformat(p["date"].replace("Z", "+00:00")).astimezone(IST)
    for k, v in (("Invoice no.", number), ("Invoice date", paid.strftime("%d %b %Y")), ("Payment ref", p.get("payment_ref") or "-")):
        pdf.cell(40, 6, k)
        pdf.cell(0, 6, _t(v), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, "Billed to", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    addr = ", ".join(x for x in (hh.get("flat"), hh.get("society"), hh.get("locality"), hh.get("city"), hh.get("pincode")) if x)
    for ln in (user.get("name"), user.get("mobile"), user.get("email"), addr):
        if ln:
            pdf.multi_cell(0, 5, _t(ln), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_fill_color(230, 237, 232)
    pdf.cell(110, 8, "Description (SAC 9985)", fill=True)
    pdf.cell(40, 8, "Taxable value", fill=True, align="R")
    pdf.cell(40, 8, "Amount", fill=True, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    rows = [(l["name"] + (f" x {l['qty']}" if l.get("qty", 1) > 1 else ""), l["amount"], r2(l["amount"] + l["gst"])) for l in p["lines"] if not l.get("covered")] \
        or [(p["description"], p["taxable"], p["amount"])]
    for name, tv, amt in rows:
        pdf.cell(110, 7, _t(name)[:60])
        pdf.cell(40, 7, f"Rs. {tv:,.2f}", align="R")
        pdf.cell(40, 7, f"Rs. {amt:,.2f}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    tax_rows = [("Taxable value", p["taxable"])]
    if intra:
        tax_rows += [(f"CGST @ {p['gst_rate'] / 2:g}%", r2(p["gst"] / 2)), (f"SGST @ {p['gst_rate'] / 2:g}%", r2(p["gst"] - r2(p["gst"] / 2)))]
    else:
        tax_rows += [(f"IGST @ {p['gst_rate']:g}%", p["gst"])]
    tax_rows += [("Total paid", p["amount"])]
    for k, v in tax_rows:
        pdf.set_font("Helvetica", "B" if k == "Total paid" else "", 10)
        pdf.cell(150, 7, k, align="R")
        pdf.cell(40, 7, f"Rs. {v:,.2f}", align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)
    pdf.set_font("Helvetica", "", 8)
    pdf.multi_cell(0, 4, _t(f"Place of supply: {'Uttar Pradesh (09)' if intra else 'Outside Uttar Pradesh - ' + (hh.get('city') or 'customer location') + (f' {pin}' if pin else '')}. "
                            "This is a computer-generated invoice and does not require a signature."))
    return Response(bytes(pdf.output()), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{number.replace("/", "-")}.pdf"'})


# ================================================================== ADMIN REVENUE
@extras_router.get("/admin/revenue")
async def revenue(months: int = 6, admin: dict = Depends(admin_only)):
    def month(ts: str) -> str:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(IST).strftime("%Y-%m")

    t = today_ist()
    keys = []
    y, m = t.year, t.month
    for _ in range(max(1, min(months, 24))):
        keys.append(f"{y}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    rows = defaultdict(lambda: {"membership_income": 0.0, "membership_payments": 0, "booking_income": 0.0, "bookings": 0, "platform_fees": 0.0})
    async for o in db.orders.find({"status": "PAID"}, {"_id": 0, "kind": 1, "amount": 1, "paid_at": 1, "created_at": 1, "ref_id": 1}):
        r = rows[month(o.get("paid_at") or o["created_at"])]
        if o["kind"] == "membership":
            r["membership_income"] += o["amount"]
            r["membership_payments"] += 1
        else:
            r["booking_income"] += o["amount"]
    async for p in db.payments_log.find({"kind": "autopay"}, {"_id": 0, "amount": 1, "at": 1}):
        r = rows[month(p["at"])]
        r["membership_income"] += p["amount"]
        r["membership_payments"] += 1
    async for b in db.bookings.find({"status": {"$in": ["confirmed", "in_progress", "completed"]}}, {"_id": 0, "created_at": 1, "lines": 1, "payment_status": 1}):
        r = rows[month(b["created_at"])]
        r["bookings"] += 1
        if b.get("payment_status") == "paid":
            r["platform_fees"] += sum(l["amount"] for l in b.get("lines") or [] if l.get("kind") == "platform_fee")
    out = [{"month": k, **{f: (r2(v) if isinstance(v, float) else v) for f, v in rows[k].items()}} for k in keys]
    total = {f: r2(sum(x[f] for x in out)) if f.endswith(("income", "fees")) else sum(x[f] for x in out)
             for f in ("membership_income", "membership_payments", "booking_income", "bookings", "platform_fees")}
    active = await db.memberships.count_documents({"status": "active"})
    autopay = await db.memberships.count_documents({"status": "active", "autopay.status": "active"})
    return {"months": out, "total": total, "active_members": active, "autopay_members": autopay}
