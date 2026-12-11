"""Image uploads (service posters, profile and job photos), cropped and served publicly.

Where the bytes live is chosen by STORAGE_BACKEND:
  emergent (default)  Emergent Object Storage, as before
  s3                  any S3-compatible store: AWS S3, Cloudflare R2, DigitalOcean Spaces, MinIO
                      (S3_BUCKET, S3_REGION, S3_ENDPOINT_URL for non-AWS, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY)
Every upload records which store holds it (`storage` on its db.uploads row; no field means emergent), so files in both
stores keep working while you move. scripts/migration/copy_uploads.py copies the old ones across.
"""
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


# ------------------------------------------------------------------ storage backends
def storage_backend() -> str:
    return (os.environ.get("STORAGE_BACKEND") or "emergent").strip().lower()


_s3 = None


def _s3_client():
    global _s3
    if _s3 is None:
        import boto3
        _s3 = boto3.client("s3", region_name=os.environ.get("S3_REGION") or None, endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None,
                           aws_access_key_id=os.environ.get("S3_ACCESS_KEY_ID") or None, aws_secret_access_key=os.environ.get("S3_SECRET_ACCESS_KEY") or None)
    return _s3


class StorageError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def put_object(store: str, path: str, data: bytes, content_type: str) -> str:
    """Save bytes; returns the path the store used. Blocking: call from a thread."""
    if store == "s3":
        try:
            _s3_client().put_object(Bucket=os.environ["S3_BUCKET"], Key=path, Body=data, ContentType=content_type, CacheControl="public, max-age=31536000, immutable")
        except Exception as e:  # noqa: BLE001
            raise StorageError(502, f"s3 put failed: {e}")
        return path
    r = _request("PUT", path, headers={"Content-Type": content_type}, data=data)
    if r.status_code == 402:
        raise StorageError(402, "Storage credits are exhausted. Please top up and try again.")
    if not r.ok:
        raise StorageError(502, f"emergent put failed {r.status_code}: {r.text[:200]}")
    return r.json().get("path", path)


def get_object(store: str, path: str) -> bytes:
    """Fetch bytes. Blocking: call from a thread."""
    if store == "s3":
        try:
            return _s3_client().get_object(Bucket=os.environ["S3_BUCKET"], Key=path)["Body"].read()
        except Exception as e:  # noqa: BLE001
            raise StorageError(502, f"s3 get failed: {e}")
    r = _request("GET", path)
    if not r.ok:
        raise StorageError(502, f"emergent get failed {r.status_code}")
    return r.content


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


async def store_image(file: UploadFile, owner: dict, shape: str, private: bool = False) -> dict:
    raw = await file.read()
    if len(raw) > MAX_BYTES:
        raise HTTPException(400, "Image is larger than 10 MB")
    data = await run_in_threadpool(to_poster, raw, shape)
    admin = owner
    fid = uid()
    path = f"{APP_NAME}/uploads/{admin['id']}/{fid}.jpg"
    store = storage_backend()
    try:
        saved = await run_in_threadpool(put_object, store, path, data, "image/jpeg")
    except StorageError as e:
        if e.status == 402:
            raise HTTPException(402, str(e))
        logger.error(f"upload failed: {e}")
        raise HTTPException(502, "Upload failed. Please try again.")
    await db.uploads.insert_one({"id": fid, "path": saved, "storage": store, "owner_id": admin["id"], "content_type": "image/jpeg",
                                 "original_name": file.filename, "size": len(data), "created_at": now_iso(), "private": private})
    return {"id": fid, "url": f"/api/files/{fid}"}


@uploads_router.post("/admin/uploads")
async def upload_image(file: UploadFile = File(...), shape: str = "poster", admin: dict = Depends(current_user)):
    if admin.get("role") != "admin":
        raise HTTPException(403, "Admins only")
    return await store_image(file, admin, shape if shape in ("poster", "square", "photo") else "poster")


@uploads_router.get("/files/{fid}")
async def get_file(fid: str):
    # Catalogue images are public marketing content.
    doc = await db.uploads.find_one({"id": fid, "deleted": {"$ne": True}, "private": {"$ne": True}})   # ID documents are private: only the admin endpoint serves them
    if not doc:
        raise HTTPException(404, "Not found")
    try:
        body = await run_in_threadpool(get_object, doc.get("storage") or "emergent", doc["path"])
    except StorageError:
        raise HTTPException(502, "Could not load image")
    return Response(body, media_type=doc["content_type"], headers={"Cache-Control": "public, max-age=31536000, immutable"})
