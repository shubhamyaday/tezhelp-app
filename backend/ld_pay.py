"""TezHelp wallet and Razorpay. Prefix /api/laundry.

Money in: a customer adds money to their wallet with Razorpay (UPI, card, netbanking). The payment is confirmed two ways, so it is never lost:
the browser sends the signed result to /wallet/verify, and Razorpay's own webhook calls /payments/webhook. Whichever comes first credits the wallet, the
other does nothing (each Razorpay order is credited exactly once).
Money out: orders, extra charges and tips are paid from the wallet. Refunds go back into the wallet.

Set on the server: RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET. Without keys no payment can be taken, unless PAYMENTS_MODE=mock (tests and local use only)."""
import hashlib
import hmac
import json
import os
from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
    from backend.ld_orders import customer_only
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C
    from ld_orders import customer_only

wallet_router = APIRouter(prefix="/api/laundry")
PRESETS = [10000, 20000, 50000, 100000, 200000, 500000, 1000000]      # Rs 100, 200, 500, 1,000, 2,000, 5,000, 10,000
MIN_TOPUP, MAX_TOPUP = 100, 5000000                                    # Rs 1 to Rs 50,000 a time


def mode() -> Optional[str]:
    if os.environ.get("RAZORPAY_KEY_ID") and os.environ.get("RAZORPAY_KEY_SECRET"):
        return "razorpay"
    return "mock" if os.environ.get("PAYMENTS_MODE") == "mock" else None


def _sign(secret: str, msg: str) -> str:
    return hmac.new(secret.encode(), msg.encode(), hashlib.sha256).hexdigest()


def verify_payment(order_id: str, payment_id: str, signature: str) -> bool:
    m = mode()
    if m == "mock":
        return signature == "mock"
    if m == "razorpay":
        return hmac.compare_digest(_sign(os.environ["RAZORPAY_KEY_SECRET"], f"{order_id}|{payment_id}"), signature or "")
    return False


def verify_webhook(raw: bytes, signature: str) -> bool:
    secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
    return bool(secret) and hmac.compare_digest(_sign(secret, raw.decode()), signature or "")


async def create_gateway_order(amount: int, receipt: str, notes: dict) -> str:
    m = mode()
    if m == "mock":
        return f"order_mock_{secrets.token_hex(6)}"
    if m != "razorpay":
        raise HTTPException(503, "Online payments are not switched on yet. Please try again soon.")
    try:
        async with httpx.AsyncClient(timeout=15) as cl:
            r = await cl.post("https://api.razorpay.com/v1/orders", auth=(os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"]),
                              json={"amount": amount, "currency": "INR", "receipt": receipt, "notes": notes})
        if r.status_code != 200:
            logger.warning("Razorpay order failed: %s %s", r.status_code, r.text[:300])
            raise HTTPException(502, "The payment service is not answering. Please try again.")
        return r.json()["id"]
    except httpx.HTTPError:
        raise HTTPException(502, "The payment service is not answering. Please try again.")


async def credit_intent(rzp_order_id: str, payment_id: str, amount: Optional[int] = None) -> Optional[dict]:
    """Put a paid Razorpay order into the customer's wallet, once. Returns the intent if this call did it, None if it was already done."""
    db = C._db()
    it = await db.ld_pay_intents.find_one_and_update({"rzp_order_id": rzp_order_id, "status": "created"}, {"$set": {"status": "paid", "payment_id": payment_id, "paid_at": iso(now())}})
    if not it:
        return None
    if amount is not None and int(amount) != int(it["amount"]):          # Razorpay says a different amount was paid: do not credit, flag it for a person
        await db.ld_pay_intents.update_one({"id": it["id"]}, {"$set": {"status": "mismatch"}})
        await D_alert(it, f"Payment {payment_id}: expected Rs {it['amount'] // 100}, Razorpay reported Rs {int(amount) // 100}")
        return None
    await db.ld_payments.insert_one({"id": uid(), "order_id": it["customer_id"], "kind": "topup", "amount": it["amount"], "ref": payment_id, "ok": True, "at": iso(now())})
    await wallet_add(it["customer_id"], it["amount"], "topup", payment_id, "gateway")
    return it


async def D_alert(it: dict, text: str):
    try:
        try:
            from backend import ld_dispatch as D
        except ModuleNotFoundError:
            import ld_dispatch as D
        await D.raise_alert("payment_failed", it["id"], text, "payment")
    except Exception:
        logger.exception("payment alert failed")


class TopupIn(BaseModel):
    amount: int = Field(ge=MIN_TOPUP, le=MAX_TOPUP)
    purpose: str = Field(default="topup", max_length=20)     # topup | order | extra | tip: only used to remind the customer what it was for


@wallet_router.post("/wallet/topup")
async def topup(body: TopupIn, request: Request, user: dict = Depends(customer_only)):
    rate_limit(request, f"ld_topup:{user['id']}", 20, 3600)
    amount = body.amount - body.amount % 100 if body.amount >= 100 else body.amount
    iid = uid()
    rzp = await create_gateway_order(amount, iid[:30], {"customer": user["id"], "purpose": body.purpose})
    await C._db().ld_pay_intents.insert_one({"id": iid, "rzp_order_id": rzp, "customer_id": user["id"], "amount": amount, "purpose": body.purpose, "status": "created", "at": iso(now())})
    return {"mode": mode(), "key_id": os.environ.get("RAZORPAY_KEY_ID", ""), "razorpay_order_id": rzp, "amount": amount, "name": user["name"], "contact": user["mobile"]}


class VerifyIn(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


@wallet_router.post("/wallet/verify")
async def verify(body: VerifyIn, user: dict = Depends(customer_only)):
    it = await C._db().ld_pay_intents.find_one({"rzp_order_id": body.razorpay_order_id, "customer_id": user["id"]}, {"_id": 0})
    if not it:
        raise HTTPException(404, "Payment not found")
    if not verify_payment(body.razorpay_order_id, body.razorpay_payment_id, body.razorpay_signature):
        raise HTTPException(400, "We could not confirm that payment")
    await credit_intent(body.razorpay_order_id, body.razorpay_payment_id)       # a webhook may have got there first: that is fine
    return {"ok": True, "balance": await wallet_balance(user["id"]), "added": it["amount"]}


@wallet_router.post("/payments/webhook")
async def webhook(request: Request):
    raw = await request.body()
    if not verify_webhook(raw, request.headers.get("x-razorpay-signature", "")):
        raise HTTPException(400, "Bad signature")
    ev = json.loads(raw or b"{}")
    if ev.get("event") in ("payment.captured", "order.paid"):
        pay = ((ev.get("payload") or {}).get("payment") or {}).get("entity") or {}
        if pay.get("order_id") and pay.get("id"):
            await credit_intent(pay["order_id"], pay["id"], pay.get("amount"))
    return {"ok": True}


LABEL = {"topup": "Money added", "order_pay": "Paid for {no}", "order_due": "Paid the extra for {no}", "settle_refund": "Refund for {no}: lighter than booked", "cancel_refund": "Refund for {no}: cancelled",
         "tip": "Tip for {no}", "late_credit": "Late delivery credit for {no}", "late_refund": "Express fee refunded for {no}", "referral": "Referral bonus", "goodwill": "Credit from TezHelp for {no}",
         "claim": "Claim paid for {no}", "refund": "Refund for {no}", "delivery": "Credits used on {no}"}


@wallet_router.get("/wallet")
async def wallet(user: dict = Depends(customer_only)):
    """The balance and every movement in and out of it, newest first, each with the balance it left."""
    db = C._db()
    rows = [e async for e in db.ld_ledger.find({"account": f"cust_credit:{user['id']}"}, {"_id": 0}).sort("at", 1)]
    ids = list({r["ref"] for r in rows})
    nos = {o["id"]: o["no"] async for o in db.ld_orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "no": 1})}
    run, out = 0, []
    for r in rows:
        amt = r["credit"] - r["debit"]
        run += amt
        out.append({"id": r["id"], "at": r["at"], "kind": r["kind"], "label": LABEL.get(r["kind"], r["kind"].replace("_", " ").title()).format(no=nos.get(r["ref"], "your order")), "amount": amt, "balance": run, "order_id": r["ref"] if r["ref"] in nos else None})
    out.reverse()
    return {"balance": max(0, run), "presets": PRESETS, "min": MIN_TOPUP, "max": MAX_TOPUP, "ready": mode() is not None, "entries": out[:300]}
