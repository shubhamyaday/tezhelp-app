"""The code a customer reads out at the door before a partner starts the job. Never stored: derived from a server secret and a counter."""
import hashlib
import hmac

from fastapi import HTTPException

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

OTP_MAX_TRIES = 5


def otp_code(bid: str, counter: int) -> str:
    mac = hmac.new(JWT_SECRET.encode(), f"site-otp:{bid}:{counter}".encode(), hashlib.sha256).hexdigest()
    return f"{int(mac[:8], 16) % 10000:04d}"


def start_code(b: dict) -> str:
    return otp_code(b["id"], int((b.get("site_otp") or {}).get("counter", 1)))


def customer_code_view(b: dict) -> dict | None:
    """What the customer's app shows. Only once the partner has reached the door and until the job starts."""
    if not b.get("assigned_to") or b["status"] != "confirmed" or (b.get("progress") or "") != "arrived":
        return None
    o = b.get("site_otp") or {}
    return {"code": start_code(b), "locked": int(o.get("attempts", 0)) >= OTP_MAX_TRIES}


async def regenerate(b: dict) -> None:
    o = b.get("site_otp") or {}
    await db.bookings.update_one({"id": b["id"]}, {"$set": {"site_otp": {"counter": int(o.get("counter", 1)) + 1, "attempts": 0, "used": False}},
                                                   "$push": {"history": {"at": now_iso(), "event": "new start code made by customer"}}})


async def verify_start_code(b: dict, code: str | None, who: str) -> None:
    o = b.get("site_otp") or {}
    if int(o.get("attempts", 0)) >= OTP_MAX_TRIES:
        raise HTTPException(423, "Too many wrong codes. Ask the customer to make a new code in their app, or call TezHelp.")
    if not code or not hmac.compare_digest(str(code), start_code(b)):
        res = await db.bookings.find_one_and_update({"id": b["id"]}, {"$inc": {"site_otp.attempts": 1}, "$set": {"site_otp.counter": int(o.get("counter", 1))}}, return_document=True)
        tries = int((res.get("site_otp") or {}).get("attempts", 1))
        await db.bookings.update_one({"id": b["id"]}, {"$push": {"history": {"at": now_iso(), "event": f"wrong start code ({tries}/{OTP_MAX_TRIES}) by {who}"}}})
        if tries >= OTP_MAX_TRIES:
            await db.bookings.update_one({"id": b["id"]}, {"$set": {"needs_admin": True, "needs_admin_reason": "Start code locked after 5 wrong tries"}})
            async for a in db.users.find({"role": "admin", "status": "active"}, {"id": 1}).limit(20):
                await notify(a["id"], "booking_update", "Start code locked", f"{b.get('code', '')}: partner entered the wrong start code 5 times.", "/admin")
        raise HTTPException(400, "That code isn't right." + ("" if tries < OTP_MAX_TRIES else " It is now locked."))
    await db.bookings.update_one({"id": b["id"]}, {"$set": {"site_otp.used": True, "site_otp.counter": int(o.get("counter", 1))}})
