"""Full-database export (primary admin only) and its importer."""
from __future__ import annotations

import gzip
import os
import subprocess
import sys
from datetime import datetime, timezone

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import bcrypt
import pytest
import pytest_asyncio
from bson import json_util
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from starlette.requests import Request

import core
import data_export as DE

pytestmark = pytest.mark.asyncio


def req():
    return Request({"type": "http", "client": ("9.9.9.9", 1), "headers": [], "method": "POST", "path": "/", "query_string": b""})


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = DE.db = d
    DE.rate_limit = lambda *a, **k: None
    h = bcrypt.hashpw(b"1234", bcrypt.gensalt()).decode()
    await d.users.insert_many([
        {"id": "a1", "role": "admin", "mobile": "+919999999999", "pin_hash": h, "name": "Primary"},
        {"id": "a2", "role": "admin", "mobile": "+918888888888", "pin_hash": h, "name": "Other admin"},
        {"id": "c1", "role": "customer", "mobile": "+917777777777", "pin_hash": h, "name": "Cust", "created": datetime(2026, 1, 2, tzinfo=timezone.utc)}])
    await d.bookings.insert_many([{"id": f"b{i}", "n": i} for i in range(3)])
    return d


async def body(resp):
    return b"".join([c async for c in resp.body_iterator])


async def test_only_the_primary_admin_with_the_right_pin_can_export(db):
    with pytest.raises(HTTPException) as e:
        await DE.export_db(DE.ExportIn(pin="1234"), req(), {"id": "a2", "mobile": "+918888888888", "role": "admin"})
    assert e.value.status_code == 403
    with pytest.raises(HTTPException) as e:
        await DE.export_db(DE.ExportIn(pin="9999"), req(), {"id": "a1", "mobile": "+919999999999", "role": "admin"})
    assert e.value.status_code == 403 and "PIN" in e.value.detail
    assert await db.audit_logs.count_documents({"action": "export_database"}) == 0
    ok = await DE.export_db(DE.ExportIn(pin="1234"), req(), {"id": "a1", "mobile": "+919999999999", "role": "admin"})
    assert ok.media_type == "application/gzip"
    assert await db.audit_logs.count_documents({"action": "export_database"}) == 1


async def test_export_contains_every_document_and_a_manifest(db):
    resp = await DE.export_db(DE.ExportIn(pin="1234"), req(), {"id": "a1", "mobile": "+919999999999", "role": "admin"})
    lines = gzip.decompress(await body(resp)).decode().splitlines()
    rows = [json_util.loads(x) for x in lines]
    assert rows[-1] == {"manifest": {"audit_logs": 1, "bookings": 3, "users": 3}} or rows[-1]["manifest"]["users"] == 3
    docs = [r for r in rows if "c" in r]
    assert sum(1 for r in docs if r["c"] == "bookings") == 3 and sum(1 for r in docs if r["c"] == "users") == 3
    cust = [r["d"] for r in docs if r["c"] == "users" and r["d"]["id"] == "c1"][0]
    assert isinstance(cust["created"], datetime)                                  # dates survive as dates


def load_importer():
    import importlib.util
    spec = importlib.util.spec_from_file_location("imp", os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "migration", "import_export.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


async def export_lines(db):
    resp = await DE.export_db(DE.ExportIn(pin="1234"), req(), {"id": "a1", "mobile": "+919999999999", "role": "admin"})
    return gzip.decompress(await body(resp)).decode().splitlines()


async def test_round_trip_restores_everything_exactly(db, tmp_path):
    import mongomock
    f = tmp_path / "e.jsonl.gz"
    f.write_bytes(gzip.compress("\n".join(await export_lines(db)).encode() + b"\n"))
    new = mongomock.MongoClient()["new"]
    summary, bad = load_importer().load(str(f), new)
    assert bad == [] and summary["documents"] == 7                                 # 3 users + 3 bookings + 1 audit row
    assert new.users.find_one({"id": "c1"})["created"].year == 2026 and new.bookings.count_documents({}) == 3


async def test_importer_rejects_truncated_files_and_non_empty_targets(db, tmp_path):
    import mongomock
    raw = await export_lines(db)
    cut = tmp_path / "cut.jsonl.gz"
    cut.write_bytes(gzip.compress("\n".join(raw[:-1]).encode() + b"\n"))          # manifest line missing
    with pytest.raises(ValueError, match="cut off"):
        load_importer().load(str(cut), mongomock.MongoClient()["n1"])
    short = tmp_path / "short.jsonl.gz"
    short.write_bytes(gzip.compress("\n".join(raw[1:]).encode() + b"\n"))          # a document lost, manifest intact
    _, bad = load_importer().load(str(short), mongomock.MongoClient()["n2"])
    assert bad and "expected" in bad[0]
    used = mongomock.MongoClient()["n3"]
    used.x.insert_one({"a": 1})
    with pytest.raises(ValueError, match="already has data"):
        load_importer().load(str(short), used)
