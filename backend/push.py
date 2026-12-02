"""Push notifications. Firebase Cloud Messaging when a Firebase service account is configured, otherwise the old Emergent relay.
Never blocks the caller: failures are logged, and tokens Firebase says are dead are removed."""
import asyncio
import logging
import os

import httpx
from fastapi import HTTPException

logger = logging.getLogger(__name__)

PUSH_BASE_URL = "https://integrations.emergentagent.com"
PUSH_KEY = os.environ.get("EMERGENT_PUSH_KEY", "placeholder")

_client = httpx.AsyncClient(base_url=PUSH_BASE_URL, headers={"X-Push-Key": PUSH_KEY}, timeout=10.0)


async def _relay_register(user_id: str, platform: str, device_token: str) -> None:
    resp = await _client.post("/api/v1/push/users/register",
                              json={"user_id": user_id, "platform": platform, "device_token": device_token})
    if resp.status_code == 401:
        raise HTTPException(500, "EMERGENT_PUSH_KEY missing or invalid")
    if resp.status_code >= 500:
        raise HTTPException(502, "Push provider unavailable")
    resp.raise_for_status()


async def _relay_send(recipients: list[str], data: dict, idempotency_key: str | None = None, _attempt: int = 0) -> None:
    if not recipients:
        return
    if len(recipients) > 100:
        raise ValueError("max 100 recipients per /trigger call; chunk before sending")
    if "title" not in data or "message" not in data:
        raise ValueError("data must include title and message")
    payload: dict = {"recipients": recipients, "data": data}
    if idempotency_key:
        payload["$idempotency_key"] = idempotency_key
    resp = await _client.post("/api/v1/push/trigger", json=payload)
    if resp.status_code == 401:
        raise HTTPException(500, "EMERGENT_PUSH_KEY missing or invalid")
    code = resp.json().get("code", "") if resp.headers.get("content-type", "").startswith("application/json") else ""
    if code == "idempotency_key_in_progress" and idempotency_key and _attempt < 3:
        await asyncio.sleep(3)
        return await _relay_send(recipients, data, idempotency_key=idempotency_key, _attempt=_attempt + 1)
    if code in ("insufficient_credits", "integration_disabled", "daily_limit_reached"):
        logger.warning(f"Push paused: {code} ({resp.status_code}): {resp.json().get('message', '')}")
        return
    if resp.status_code >= 500:
        raise HTTPException(502, "Push provider unavailable")
    resp.raise_for_status()


# ================================================================== Firebase Cloud Messaging (HTTP v1)
import base64
import json
import re
import time

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
MAX_TOKENS_PER_USER = 10
_cred = {"info": None, "loaded": False, "token": None, "exp": 0.0}


def _core():
    try:
        import core
    except ModuleNotFoundError:
        from backend import core
    return core


def _service_account() -> dict | None:
    """The Firebase service account from FIREBASE_SERVICE_ACCOUNT_JSON (plain or base64) or FIREBASE_SERVICE_ACCOUNT_FILE."""
    if _cred["loaded"]:
        return _cred["info"]
    raw = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "").strip()
    info = None
    try:
        if raw:
            info = json.loads(raw if raw.startswith("{") else base64.b64decode(raw).decode())
        elif os.environ.get("FIREBASE_SERVICE_ACCOUNT_FILE"):
            with open(os.environ["FIREBASE_SERVICE_ACCOUNT_FILE"]) as f:
                info = json.load(f)
    except Exception as e:  # noqa: BLE001
        logger.error(f"Firebase service account could not be read: {e}")
    if info and not (info.get("client_email") and info.get("private_key") and (info.get("project_id") or os.environ.get("FIREBASE_PROJECT_ID"))):
        logger.error("Firebase service account is missing client_email, private_key or project_id")
        info = None
    _cred.update(info=info, loaded=True)
    return info


def fcm_enabled() -> bool:
    return bool(_service_account())


def reset_fcm_for_tests() -> None:
    _cred.update(info=None, loaded=False, token=None, exp=0.0)


def _project() -> str:
    return os.environ.get("FIREBASE_PROJECT_ID") or (_service_account() or {}).get("project_id", "")


async def _access_token() -> str:
    if _cred["token"] and _cred["exp"] - time.time() > 120:
        return _cred["token"]

    def fetch():
        from google.oauth2 import service_account
        from google.auth.transport.requests import Request
        c = service_account.Credentials.from_service_account_info(_service_account(), scopes=[FCM_SCOPE])
        c.refresh(Request())
        return c.token, c.expiry.timestamp() if c.expiry else time.time() + 1800
    tok, exp = await asyncio.to_thread(fetch)
    _cred.update(token=tok, exp=exp)
    return tok


_http_client: httpx.AsyncClient | None = None


def _http() -> httpx.AsyncClient:
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(timeout=10.0)
    return _http_client


APNS_RE = re.compile(r"^[0-9a-fA-F]{64,}$")


async def _apns_to_fcm(apns_token: str) -> str:
    """iOS gives an Apple token; Firebase needs its own. This is Firebase's documented import call."""
    bundle = os.environ.get("IOS_BUNDLE_ID", "com.emergent.tezhelpcare.u1pups")
    sandbox = os.environ.get("FIREBASE_APNS_SANDBOX", "false").lower() in ("1", "true", "yes")
    r = await _http().post("https://iid.googleapis.com/iid/v1:batchImport",
                           headers={"Authorization": f"Bearer {await _access_token()}", "access_token_auth": "true"},
                           json={"application": bundle, "sandbox": sandbox, "apns_tokens": [apns_token]})
    try:
        res = (r.json().get("results") or [{}])[0]
    except Exception:  # noqa: BLE001
        res = {}
    if r.status_code != 200 or res.get("status") != "OK" or not res.get("registration_token"):
        logger.warning(f"APNs token import failed: {r.status_code} {res.get('status')}")
        raise HTTPException(502, "Couldn't set up notifications for this device")
    return res["registration_token"]


async def register_device(user_id: str, platform: str, device_token: str) -> None:
    device_token = (device_token or "").strip()
    if not fcm_enabled():
        return await _relay_register(user_id, platform, device_token)
    if not 20 <= len(device_token) <= 4096:
        raise HTTPException(400, "That doesn't look like a device token")
    fcm_token = await _apns_to_fcm(device_token) if platform == "ios" and APNS_RE.match(device_token) else device_token
    db = _core().db
    await db.push_tokens.update_one({"token": fcm_token}, {"$set": {"user_id": user_id, "platform": platform, "updated_at": _core().now_iso()},
                                                          "$setOnInsert": {"id": _core().uid(), "created_at": _core().now_iso()}}, upsert=True)
    rows = await db.push_tokens.find({"user_id": user_id}, {"token": 1, "updated_at": 1}).sort("updated_at", -1).to_list(100)
    for old in rows[MAX_TOKENS_PER_USER:]:                         # keep the newest few devices per person
        await db.push_tokens.delete_one({"token": old["token"]})


async def unregister_device(user_id: str, device_token: str) -> None:
    if fcm_enabled():
        await _core().db.push_tokens.delete_many({"user_id": user_id, "token": device_token})


def _message(token: str, data: dict) -> dict:
    url = str(data.get("action_url") or "/")
    return {"message": {"token": token,
                        "notification": {"title": str(data["title"])[:120], "body": str(data["message"])[:400]},
                        "data": {"action_url": url, **{str(k): str(v) for k, v in data.items() if k not in ("title", "message", "action_url")}},
                        "android": {"priority": "HIGH", "notification": {"channel_id": "default", "sound": "default"}},
                        "apns": {"headers": {"apns-priority": "10"}, "payload": {"aps": {"sound": "default"}}}}}


async def _send_one(bearer: str, token: str, data: dict) -> str:
    """'ok', 'dead' (Firebase says this token is no longer valid) or 'failed'."""
    url = f"https://fcm.googleapis.com/v1/projects/{_project()}/messages:send"
    for attempt in (0, 1):
        try:
            r = await _http().post(url, headers={"Authorization": f"Bearer {bearer}"}, json=_message(token, data))
        except httpx.HTTPError as e:
            logger.warning(f"FCM request failed: {e}")
            r = None
        if r is not None and r.status_code == 200:
            return "ok"
        if r is not None:
            try:
                err = r.json().get("error", {})
            except Exception:  # noqa: BLE001
                err = {}
            codes = {d.get("errorCode") for d in err.get("details", []) if isinstance(d, dict)}
            if "UNREGISTERED" in codes or r.status_code == 404:
                return "dead"
            if r.status_code == 400 and "INVALID_ARGUMENT" in codes and "token" in (err.get("message") or "").lower():
                return "dead"
            if r.status_code not in (429, 500, 502, 503, 504):
                logger.warning(f"FCM rejected a message: {r.status_code} {err.get('status')} {str(err.get('message'))[:120]}")
                return "failed"
        if attempt == 0:
            await asyncio.sleep(0.5)
    return "failed"


async def send_fcm(recipients: list[str], data: dict) -> dict:
    """Send to every device of these people. Returns counts; never raises."""
    out = {"devices": 0, "sent": 0, "removed": 0, "failed": 0}
    try:
        db = _core().db
        rows = await db.push_tokens.find({"user_id": {"$in": recipients}}, {"_id": 0, "token": 1}).to_list(1000)
        out["devices"] = len(rows)
        if not rows:
            return out
        bearer = await _access_token()
        sem = asyncio.Semaphore(10)

        async def one(row):
            async with sem:
                return row["token"], await _send_one(bearer, row["token"], data)
        for token, res in await asyncio.gather(*[one(r) for r in rows]):
            if res == "ok":
                out["sent"] += 1
            elif res == "dead":
                await db.push_tokens.delete_one({"token": token})
                out["removed"] += 1
            else:
                out["failed"] += 1
    except Exception as e:  # noqa: BLE001
        logger.warning(f"FCM send failed: {e}")
        out["failed"] = max(out["failed"], 1)
    return out


async def send_push(recipients: list[str], data: dict, idempotency_key: str | None = None, _attempt: int = 0) -> None:
    """Firebase when configured, otherwise the old relay. `notify` already de-duplicates, so a repeat call here never re-sends."""
    if not recipients:
        return
    if "title" not in data or "message" not in data:
        raise ValueError("data must include title and message")
    if fcm_enabled():
        for i in range(0, len(recipients), 100):
            await send_fcm(recipients[i:i + 100], data)
        return
    await _relay_send(recipients, data, idempotency_key, _attempt)
