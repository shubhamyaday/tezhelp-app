"""Chat between a customer and the Laundry Pro doing their order. Prefix /api/laundry.

Open from the moment a Pro is assigned until the order is delivered. Either side can speak first. Both can send text and photos (camera or gallery).
Reply promise: when someone writes and the other side has not answered, an answer is due within REPLY_MINUTES. The Pro is shown that clock in red when
it runs short, and gets a reminder before it ends. Admins can read a chat but not write in it."""
from datetime import timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile

try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
    from backend.uploads import store_image
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C
    from uploads import store_image

chat_router = APIRouter(prefix="/api/laundry")
REPLY_MINUTES = 60
REMIND_AT_MINUTES = 45
MAX_PHOTOS = 6
MAX_TEXT = 1000
OPEN_STATUSES = ("assigned", "picked_up", "washing", "ready", "out_for_delivery")


async def _who(oid: str, user: dict) -> tuple:
    """(order, my role, the other side's user id). 404 for anyone who is not in this order."""
    db = C._db()
    o = await db.ld_orders.find_one({"id": oid}, {"_id": 0})
    if not o:
        raise HTTPException(404, "Order not found")
    pro = await db.ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0}) if o.get("pro_id") else None
    if user.get("role") == "admin":
        return o, "admin", pro, None
    if o["customer_id"] == user["id"]:
        return o, "customer", pro, o["customer_id"]
    if pro and pro["user_id"] == user["id"]:
        return o, "pro", pro, pro["user_id"]
    raise HTTPException(404, "Order not found")


def chat_state(o: dict) -> dict:
    """Is the chat open, and if not, why."""
    if o["status"] in OPEN_STATUSES and o.get("pro_id"):
        return {"open": True, "why_closed": ""}
    if o["status"] == "booked" or not o.get("pro_id") and o["status"] not in ("delivered", "closed", "claim_open", "cancelled"):
        return {"open": False, "why_closed": "Chat opens as soon as a Laundry Pro is assigned."}
    if o["status"] == "cancelled":
        return {"open": False, "why_closed": "This order was cancelled."}
    return {"open": False, "why_closed": "This order is complete, so the chat is closed."}


def pending_reply(msgs: list, at=None) -> Optional[dict]:
    """The oldest message of the current run of unanswered messages: who is waiting on whom, and until when."""
    at = at or C.now()
    if not msgs:
        return None
    last_side = msgs[-1]["from"]
    first = msgs[-1]
    for m in reversed(msgs):
        if m["from"] != last_side:
            break
        first = m
    due = parse(first["at"]) + timedelta(minutes=REPLY_MINUTES)
    mins = int((due - at).total_seconds() // 60)
    return {"waiting_on": "pro" if last_side == "customer" else "customer", "asked_by": last_side, "since": first["at"], "due_at": iso(due), "minutes_left": mins, "overdue": mins < 0}


def _view(m: dict) -> dict:
    return {k: m.get(k) for k in ("id", "at", "from", "name", "text", "photos", "replied_in_min")}


async def _seen_get(oid: str) -> dict:
    return await C._db().ld_chat_seen.find_one({"order_id": oid}, {"_id": 0}) or {}


@chat_router.get("/orders/{oid}/chat")
async def read_chat(oid: str, user: dict = Depends(current_user)):
    o, role, pro, _ = await _who(oid, user)
    db = C._db()
    msgs = [m async for m in db.ld_chat.find({"order_id": oid}, {"_id": 0}).sort("at", 1)]
    if role in ("customer", "pro"):
        await db.ld_chat_seen.update_one({"order_id": oid}, {"$set": {f"{role}_at": iso(C.now())}}, upsert=True)
    st = chat_state(o)
    other = {"customer": {"name": pro["name"] if pro else "Your Laundry Pro", "role": "pro"}, "pro": {"name": o.get("customer_name") or "Customer", "role": "customer"}}.get(role, {"name": "", "role": ""})
    return {"messages": [_view(m) for m in msgs], "me": role, "other": other, "order_no": o["no"], "reply_minutes": REPLY_MINUTES,
            "pending": pending_reply(msgs) if st["open"] else None, "max_photos": MAX_PHOTOS, **st}


@chat_router.get("/orders/{oid}/chat/status")
async def chat_status(oid: str, user: dict = Depends(current_user)):
    """Small and cheap, for the Chat button on the order and job screens: is it open, how many unread, and is a reply due."""
    o, role, pro, _ = await _who(oid, user)
    db = C._db()
    seen = (await _seen_get(oid)).get(f"{role}_at", "")
    other = {"customer": "pro", "pro": "customer"}.get(role, "")
    unread = await db.ld_chat.count_documents({"order_id": oid, "from": other, "at": {"$gt": seen}}) if other else 0
    msgs = [m async for m in db.ld_chat.find({"order_id": oid}, {"_id": 0, "from": 1, "at": 1}).sort("at", 1)]
    st = chat_state(o)
    pend = pending_reply(msgs) if st["open"] else None
    return {**st, "me": role, "unread": unread, "total": len(msgs), "pending": pend if pend and pend["waiting_on"] == role else None}


@chat_router.post("/orders/{oid}/chat")
async def send(oid: str, request: Request, text: str = Form(""), photos: List[UploadFile] = File(default=[]), user: dict = Depends(current_user)):
    o, role, pro, _ = await _who(oid, user)
    if role == "admin":
        raise HTTPException(403, "Admins can read this chat but not write in it")
    rate_limit(request, f"ld_chat:{user['id']}", 60, 600)
    st = chat_state(o)
    if not st["open"]:
        raise HTTPException(409, st["why_closed"])
    text = text.strip()
    files = [f for f in (photos or []) if f is not None and getattr(f, "filename", "")]
    if not text and not files:
        raise HTTPException(400, "Write a message or add a photo")
    if len(text) > MAX_TEXT:
        raise HTTPException(400, f"Messages can be up to {MAX_TEXT} characters")
    if len(files) > MAX_PHOTOS:
        raise HTTPException(400, f"You can send up to {MAX_PHOTOS} photos at a time")
    urls = [(await store_image(f, {"id": user["id"]}, "photo"))["url"] for f in files]
    db = C._db()
    prior = [m async for m in db.ld_chat.find({"order_id": oid}, {"_id": 0}).sort("at", 1)]
    pend = pending_reply(prior)
    t = C.now()
    name = pro["name"] if role == "pro" else (user.get("name") or "Customer")
    m = {"id": uid(), "order_id": oid, "at": iso(t), "from": role, "user_id": user["id"], "name": name, "text": text, "photos": urls}
    if pend and pend["waiting_on"] == role:                               # this answers someone: keep how long it took
        m["replied_in_min"] = max(0, int((t - parse(pend["since"])).total_seconds() // 60))
    await db.ld_chat.insert_one(dict(m))
    target = o["customer_id"] if role == "pro" else pro["user_id"]
    body = (text[:90] + ("…" if len(text) > 90 else "")) if text else ("sent you a photo" if len(urls) == 1 else f"sent you {len(urls)} photos")
    await notify(target, "chat", f"{name} · {o['no']}", body if text else f"{name} {body}", f"/chat/{oid}", must_see=(role == "customer"))
    return _view(m)


async def remind_slow_replies(at=None):
    """Called by the background loop: nudge a Pro whose customer has waited REMIND_AT_MINUTES, and tell admins when it passes the full hour."""
    at = at or C.now()
    db = C._db()
    async for o in db.ld_orders.find({"status": {"$in": list(OPEN_STATUSES)}, "pro_id": {"$ne": None}}, {"_id": 0}):
        msgs = [m async for m in db.ld_chat.find({"order_id": o["id"]}, {"_id": 0, "from": 1, "at": 1}).sort("at", 1)]
        p = pending_reply(msgs, at)
        if not p or p["waiting_on"] != "pro":
            continue
        waited = REPLY_MINUTES - p["minutes_left"]
        pro = await db.ld_pros.find_one({"id": o["pro_id"]}, {"_id": 0})
        if not pro:
            continue
        if waited >= REMIND_AT_MINUTES:
            await notify(pro["user_id"], "chat", "A customer is waiting for your reply", f"{o['no']}: please reply within the hour.", f"/chat/{o['id']}", dedupe=f"chat-remind:{o['id']}:{p['since']}", must_see=True)
        if p["overdue"]:
            try:
                from backend import ld_dispatch as D
            except ModuleNotFoundError:
                import ld_dispatch as D
            await D.raise_alert("chat_slow", o["id"], f"{pro['name']} has not replied to the customer on {o['no']} for over an hour", pro["id"])
