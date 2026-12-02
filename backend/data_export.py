"""One-off full database export for moving TezHelp to another host. Read-only.

POST /api/admin/export-db  {"pin": "<your admin PIN>"}  ->  tezhelp-export.jsonl.gz  (every collection, one document per line)

Only the primary admin (PRIMARY_ADMIN_MOBILE) can call it, and it asks for the PIN again. Every call is written to the audit log.
Load the file with scripts/migration/import_export.py. The file contains ALL customer data including PIN hashes: keep it private and delete it after the move.
"""
import json
import os
import zlib

from bson import json_util
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
except ModuleNotFoundError:
    from core import *  # noqa

export_router = APIRouter(prefix="/api/admin")


class ExportIn(BaseModel):
    pin: str = Field(min_length=4, max_length=12)


def _is_primary(user: dict) -> bool:
    return normalize_mobile(os.environ.get("PRIMARY_ADMIN_MOBILE", "")) == normalize_mobile(user.get("mobile") or "") != ""


async def _lines(counts: dict):
    """Each line: {"c": collection, "d": document}. The last line is {"manifest": {collection: count}} so the importer can verify."""
    for name in sorted(await db.list_collection_names()):
        if name.startswith("system."):
            continue
        n = 0
        async for d in db[name].find({}):
            n += 1
            yield (json_util.dumps({"c": name, "d": d}) + "\n").encode()
        counts[name] = n
    yield (json.dumps({"manifest": counts}) + "\n").encode()


async def _gzipped(counts: dict):
    z = zlib.compressobj(6, zlib.DEFLATED, 31)
    async for chunk in _lines(counts):
        out = z.compress(chunk)
        if out:
            yield out
    yield z.flush()


@export_router.post("/export-db")
async def export_db(body: ExportIn, request: Request, admin: dict = Depends(admin_user)):
    rate_limit(request, "export_db", 5, 3600, per_ip=False)
    if not _is_primary(admin):
        raise HTTPException(403, "Only the primary admin can export the database")
    full = await db.users.find_one({"id": admin["id"]}, {"pin_hash": 1})
    if not check_pin(body.pin, (full or {}).get("pin_hash")):
        raise HTTPException(403, "Wrong PIN")
    await audit(admin, "export_database", "database", "", {"ip": request.client.host if request.client else ""})
    return StreamingResponse(_gzipped({}), media_type="application/gzip", headers={"Content-Disposition": 'attachment; filename="tezhelp-export.jsonl.gz"'})
