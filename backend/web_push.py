"""Browser push for the office dashboard. Needs no Firebase: the browser gives us a subscription, we sign messages with our own VAPID key.
The key pair is made once and kept in the database. A person who has not allowed notifications simply gets the in-app alert."""
import base64
import json
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

try:
    from backend.core import *  # noqa
    from backend import core as _core
except ModuleNotFoundError:
    from core import *  # noqa
    import core as _core


def _db():
    return _core.db          # looked up each time, so it is the live database (and the test one in tests)

webpush_router = APIRouter(prefix="/api")
CONTACT = os.environ.get("VAPID_CONTACT", "mailto:hello@tezhelp.com")
MAX_SUBS = 8


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


async def vapid_keys() -> dict:
    doc = await _db().settings.find_one({"id": "webpush"}, {"_id": 0})
    if doc:
        return doc
    from py_vapid import Vapid
    from cryptography.hazmat.primitives import serialization
    v = Vapid()
    v.generate_keys()
    pem = v.private_pem().decode()
    pub = _b64(v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    await _db().settings.update_one({"id": "webpush"}, {"$setOnInsert": {"id": "webpush", "private_pem": pem, "public_key": pub, "created_at": now_iso()}}, upsert=True)
    return await _db().settings.find_one({"id": "webpush"}, {"_id": 0})


class SubIn(BaseModel):
    endpoint: str
    keys: dict


@webpush_router.get("/webpush/key")
async def public_key():
    return {"public_key": (await vapid_keys())["public_key"]}


@webpush_router.post("/webpush/subscribe")
async def subscribe(body: SubIn, user: dict = Depends(current_user)):
    if not body.endpoint.startswith("https://") or not body.keys.get("p256dh") or not body.keys.get("auth"):
        raise HTTPException(400, "That subscription is not valid")
    await _db().web_push_subs.update_one({"endpoint": body.endpoint}, {"$set": {"endpoint": body.endpoint, "keys": {"p256dh": body.keys["p256dh"], "auth": body.keys["auth"]}, "user_id": user["id"], "updated_at": now_iso()}}, upsert=True)
    old = await _db().web_push_subs.find({"user_id": user["id"]}, {"endpoint": 1}).sort("updated_at", -1).to_list(50)
    for o in old[MAX_SUBS:]:
        await _db().web_push_subs.delete_one({"endpoint": o["endpoint"]})
    return {"ok": True}


@webpush_router.post("/webpush/unsubscribe")
async def unsubscribe(body: SubIn, user: dict = Depends(current_user)):
    await _db().web_push_subs.delete_many({"endpoint": body.endpoint, "user_id": user["id"]})
    return {"ok": True}


@webpush_router.get("/webpush/status")
async def status(user: dict = Depends(current_user)):
    return {"devices": await _db().web_push_subs.count_documents({"user_id": user["id"]})}


def _send_one(sub: dict, payload: str, pem: str) -> Optional[int]:
    from pywebpush import webpush, WebPushException
    try:
        webpush(subscription_info={"endpoint": sub["endpoint"], "keys": sub["keys"]}, data=payload, vapid_private_key=pem, vapid_claims={"sub": CONTACT}, ttl=3600)
        return None
    except WebPushException as e:
        return getattr(e.response, "status_code", 0) or 0


async def send_web_push(user_id: str, title: str, body: str, link: str = "/") -> int:
    """Best effort. Returns how many browsers were reached. Browsers that have gone away are forgotten."""
    subs = await _db().web_push_subs.find({"user_id": user_id}, {"_id": 0}).to_list(MAX_SUBS)
    if not subs:
        return 0
    keys = await vapid_keys()
    payload = json.dumps({"title": title, "body": body, "url": link or "/"})
    sent = 0
    for sub in subs:
        code = await run_in_threadpool(_send_one, sub, payload, keys["private_pem"])
        if code is None:
            sent += 1
        elif code in (404, 410):
            await _db().web_push_subs.delete_one({"endpoint": sub["endpoint"]})
    return sent
