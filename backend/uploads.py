"""Admin image uploads (service posters etc.) stored in Emergent Object Storage, cropped to 16:9 and served publicly."""
import io
import os

import requests
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageOps
from starlette.concurrency import run_in_threadpool

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

uploads_router = APIRouter(prefix="/api")

STORAGE_BASE = (os.environ.get("INTEGRATION_PROXY_URL") or "").strip() or "https://integrations.emergentagent.com"
STORAGE_URL = STORAGE_BASE.rstrip("/") + "/objstore/api/v1/storage"
APP_NAME = "tezhelp-care"
MAX_BYTES = 10 * 1024 * 1024
_storage_key: str | None = None


def init_storage() -> str:
    global _storage_key
    if _storage_key:
        return _storage_key
    r = requests.post(f"{STORAGE_URL}/init", json={"emergent_key": os.environ.get("EMERGENT_LLM_KEY")}, timeout=30)
    r.raise_for_status()
    _storage_key = r.json()["storage_key"]
    return _storage_key


def _request(method: str, path: str, **kw) -> requests.Response:
    global _storage_key
    for attempt in range(2):
        r = requests.request(method, f"{STORAGE_URL}/objects/{path}", headers={"X-Storage-Key": init_storage(), **kw.pop("headers", {})}, timeout=120, **kw)
        if r.status_code == 503 and attempt == 0:  # stale key: re-init once
            _storage_key = None
            continue
        return r
    return r


def to_poster(raw: bytes, shape: str = "poster") -> bytes:
    """poster: centre-crop 16:9 (1600x900); square: profile photo 600x600; photo: keep ratio, max 1600px."""
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw))).convert("RGB")
    except Exception:
        raise HTTPException(400, "This file is not a supported image")
    if shape == "square":
        img = ImageOps.fit(img, (600, 600), Image.LANCZOS)
    elif shape == "photo":
        img.thumbnail((1600, 1600), Image.LANCZOS)
    else:
        img = ImageOps.fit(img, (1600, 900), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85, optimize=True)
    return out.getvalue()


async def store_image(file: UploadFile, owner: dict, shape: str) -> dict:
    raw = await file.read()
    if len(raw) > MAX_BYTES:
        raise HTTPException(400, "Image is larger than 10 MB")
    data = await run_in_threadpool(to_poster, raw, shape)
    admin = owner
    fid = uid()
    path = f"{APP_NAME}/uploads/{admin['id']}/{fid}.jpg"
    r = await run_in_threadpool(_request, "PUT", path, headers={"Content-Type": "image/jpeg"}, data=data)
    if r.status_code == 402:
        raise HTTPException(402, "Storage credits are exhausted. Please top up and try again.")
    if not r.ok:
        logger.error(f"upload failed {r.status_code}: {r.text[:200]}")
        raise HTTPException(502, "Upload failed. Please try again.")
    await db.uploads.insert_one({"id": fid, "path": r.json().get("path", path), "owner_id": admin["id"], "content_type": "image/jpeg",
                                 "original_name": file.filename, "size": len(data), "created_at": now_iso()})
    return {"id": fid, "url": f"/api/files/{fid}"}


@uploads_router.post("/admin/uploads")
async def upload_image(file: UploadFile = File(...), shape: str = "poster", admin: dict = Depends(current_user)):
    if admin.get("role") != "admin":
        raise HTTPException(403, "Admins only")
    return await store_image(file, admin, shape if shape in ("poster", "square", "photo") else "poster")


@uploads_router.get("/files/{fid}")
async def get_file(fid: str):
    # Catalogue images are public marketing content.
    doc = await db.uploads.find_one({"id": fid, "deleted": {"$ne": True}})
    if not doc:
        raise HTTPException(404, "Not found")
    r = await run_in_threadpool(_request, "GET", doc["path"])
    if not r.ok:
        raise HTTPException(502, "Could not load image")
    return Response(r.content, media_type=doc["content_type"], headers={"Cache-Control": "public, max-age=31536000, immutable"})
