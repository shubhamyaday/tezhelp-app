"""Unregistering a device, and an admin check that Firebase push is set up and working."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
    import backend.push as P
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only
    import push as P

push_router = APIRouter(prefix="/api")


class UnregisterIn(BaseModel):
    device_token: str = Field(min_length=10, max_length=4096)


@push_router.post("/unregister-push")
async def unregister_push(body: UnregisterIn, user: dict = Depends(current_user)):
    """Called on sign-out so the next person on this phone doesn't get the last person's notifications."""
    await P.unregister_device(user["id"], body.device_token.strip())
    return {"ok": True}


@push_router.get("/admin/push/status")
async def push_status(admin: dict = Depends(admin_only)):
    on = P.fcm_enabled()
    return {"provider": "firebase" if on else "relay", "firebase_ready": on, "project_id": P._project() if on else None,
            "devices": await db.push_tokens.count_documents({}) if on else None,
            "my_devices": await db.push_tokens.count_documents({"user_id": admin["id"]}) if on else None}


@push_router.post("/admin/push/test")
async def push_test(admin: dict = Depends(admin_only)):
    """Sends a real notification to the admin's own registered phones."""
    if not P.fcm_enabled():
        return {"provider": "relay", "devices": 0, "sent": 0, "message": "Firebase isn't set up on the server yet."}
    r = await P.send_fcm([admin["id"]], {"title": "TezHelp test notification", "message": "Push notifications are working.", "action_url": "/admin"})
    msg = ("Sent. It should arrive in a few seconds." if r["sent"] else "No phone has registered for push yet. Open the app on your phone and allow notifications." if not r["devices"]
           else "Firebase didn't accept it. Check the server logs.")
    return {"provider": "firebase", **r, "message": msg}
