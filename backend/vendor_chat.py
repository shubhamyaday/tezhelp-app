"""Messages between a vendor and the customer's side (Tez on the customer's behalf, the customer, or TezHelp admin), per lead.

Every message notifies the other side in the app and by push (core.notify). Until a vendor has been awarded the job, nobody may share phone
numbers or e-mail addresses in a message: contact details stay private exactly as in the rest of the vendor flow.
"""
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    import backend.vendors as V
except ModuleNotFoundError:
    from core import *  # noqa
    import vendors as V

chat_router = APIRouter(prefix="/api")

_PHONE = re.compile(r"(?:\+?\d[\s\-.]?){9,}")
_MAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=600)


def _clean(text: str, lead: dict) -> str:
    t = text.strip()
    if not t:
        raise HTTPException(400, "Write a message first")
    if lead["status"] not in V.WON_FAMILY and (_PHONE.search(t) or _MAIL.search(t)):
        raise HTTPException(400, "Phone numbers and e-mail addresses can be shared only after the job is booked. Keep it in the app for now.")
    return t


def view(m: dict) -> dict:
    return {"id": m["id"], "from": m["from"], "name": m.get("name", ""), "text": m["text"], "at": m["at"]}


async def post(lead: dict, sender: str, text: str, name: str = "") -> dict:
    """sender: tez | customer | vendor | admin. Stores the message and notifies the other side (in app and push)."""
    t = _clean(text, lead)
    m = {"id": uid(), "lead_id": lead["id"], "request_id": lead["request_id"], "vendor_id": lead["vendor_id"], "from": sender, "name": name, "text": t, "at": now_iso()}
    await db.vendor_messages.insert_one(dict(m))
    r = await db.te_requests.find_one({"_id": lead["request_id"]}, {"customer_id": 1, "category": 1}) or {}
    cat = (r.get("category") or "job").replace("_", " ")
    if sender == "vendor":
        await notify(r.get("customer_id", ""), "booking_update", "Your provider sent a message", t[:140], "/te-requests", dedupe=f"vmsg-{m['id']}")
    else:
        who = "Tez" if sender == "tez" else "The customer" if sender == "customer" else "TezHelp"
        await notify(lead["vendor_id"], "booking_update", f"{who} messaged you about {cat}", t[:140], "/partner", dedupe=f"vmsg-{m['id']}")
    await V.log_event(lead["request_id"], sender, "message", f"{sender.title()} message: {t[:120]}", lead["id"], customer_visible=sender != "admin")
    return view(m)


async def thread(lead_id: str, limit: int = 50) -> list[dict]:
    rows = await db.vendor_messages.find({"lead_id": lead_id}, {"_id": 0}).sort("at", -1).to_list(limit)
    return [view(m) for m in reversed(rows)]


# ------------------------------------------------------------------ vendor
@chat_router.get("/vendor/leads/{lid}/messages")
async def vendor_thread(lid: str, user: dict = Depends(V.vendor_only)):
    lead = await V._my_lead(lid, user)
    return {"messages": await thread(lead["id"])}


@chat_router.post("/vendor/leads/{lid}/messages")
async def vendor_send(lid: str, body: MessageIn, user: dict = Depends(V.vendor_only)):
    lead = await V._my_lead(lid, user)
    if lead["status"] in ("declined", "lost", "cancelled", "vendor_cancelled", "no_show"):
        raise HTTPException(409, "This job is closed")
    name = ((user.get("partner") or {}).get("vendor") or {}).get("business_name") or user.get("name", "")
    return await post(lead, "vendor", body.text, name)


# ------------------------------------------------------------------ customer (the app; Tez uses `post` directly)
async def _customer_lead(lid: str, user: dict) -> dict:
    lead = await db.vendor_leads.find_one({"id": lid})
    if not lead:
        raise HTTPException(404, "Not found")
    await V._my_request(lead["request_id"], user)
    return lead


@chat_router.get("/te/leads/{lid}/messages")
async def customer_thread(lid: str, user: dict = Depends(current_user)):
    return {"messages": await thread((await _customer_lead(lid, user))["id"])}


@chat_router.post("/te/leads/{lid}/messages")
async def customer_send(lid: str, body: MessageIn, user: dict = Depends(current_user)):
    return await post(await _customer_lead(lid, user), "customer", body.text, user.get("name", ""))


# ------------------------------------------------------------------ admin
@chat_router.get("/admin/vendor-leads/{lid}/messages")
async def admin_thread(lid: str, admin: dict = Depends(V.admin_only)):
    return {"messages": await thread(lid)}
