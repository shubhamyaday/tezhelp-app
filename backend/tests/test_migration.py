"""Moving off Emergent: pluggable image storage, the copy tools, and our own Google sign-in."""
from __future__ import annotations

import io
import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient
from PIL import Image
from starlette.datastructures import UploadFile
from starlette.requests import Request

import auth_routes as AR
import core
import migration_tools as M
import uploads as U

pytestmark = pytest.mark.asyncio


def req():
    return Request({"type": "http", "client": ("9.9.9.9", 1), "headers": [], "method": "GET", "path": "/", "query_string": b""})


def jpg(color=(200, 30, 30)):
    b = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(b, "JPEG")
    return b.getvalue()


@pytest_asyncio.fixture
async def db():
    d = AsyncMongoMockClient()["vd_test"]
    core.db = U.db = AR.db = d
    AR.rate_limit = lambda *a, **k: None
    return d


class FakeS3:
    def __init__(self, fail=False):
        self.objects, self.fail = {}, fail

    def put_object(self, Bucket, Key, Body, **kw):
        if self.fail:
            raise RuntimeError("no network")
        self.objects[(Bucket, Key)] = Body

    def get_object(self, Bucket, Key):
        if self.fail or (Bucket, Key) not in self.objects:
            raise RuntimeError("missing")
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}


@pytest.fixture
def s3(monkeypatch):
    f = FakeS3()
    monkeypatch.setenv("S3_BUCKET", "tez-test")
    monkeypatch.setattr(U, "_s3", f)
    return f


# ------------------------------------------------------------------ storage
async def test_new_uploads_go_to_s3_and_are_served_from_it(db, s3, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    out = await U.store_image(UploadFile(file=io.BytesIO(jpg()), filename="a.jpg"), {"id": "adm"}, "poster")
    row = await db.uploads.find_one({"id": out["id"]})
    assert row["storage"] == "s3" and ("tez-test", row["path"]) in s3.objects
    resp = await U.get_file(out["id"])
    assert resp.body == s3.objects[("tez-test", row["path"])] and resp.media_type == "image/jpeg"


async def test_old_rows_without_a_storage_field_still_come_from_emergent(db, s3, monkeypatch):
    calls = []

    class R:
        ok, content, status_code = True, b"old-bytes", 200

    monkeypatch.setattr(U, "_request", lambda method, path, **kw: calls.append((method, path)) or R())
    await db.uploads.insert_one({"id": "old1", "path": "tezhelp-care/uploads/a/old1.jpg", "content_type": "image/jpeg"})
    resp = await U.get_file("old1")
    assert resp.body == b"old-bytes" and calls == [("GET", "tezhelp-care/uploads/a/old1.jpg")]


async def test_a_storage_outage_gives_a_clear_error_and_no_database_row(db, monkeypatch):
    monkeypatch.setenv("STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_BUCKET", "tez-test")
    monkeypatch.setattr(U, "_s3", FakeS3(fail=True))
    with pytest.raises(HTTPException) as e:
        await U.store_image(UploadFile(file=io.BytesIO(jpg()), filename="a.jpg"), {"id": "adm"}, "poster")
    assert e.value.status_code == 502 and await db.uploads.count_documents({}) == 0


# ------------------------------------------------------------------ copying images
def fake_stores(extra=None):
    st = {"emergent": {}, "s3": {}}
    st["emergent"].update(extra or {})

    def get(store, path):
        if path not in st[store]:
            raise RuntimeError(f"{store} has no {path}")
        return st[store][path]

    def put(store, path, data, ct):
        st[store][path] = data
        return path
    return st, get, put


async def seed_uploads(db):
    await db.uploads.insert_many([
        {"id": "a", "path": "p/a.jpg", "content_type": "image/jpeg", "size": 5},                       # old row, no storage field
        {"id": "b", "path": "p/b.jpg", "content_type": "image/jpeg", "storage": "emergent", "size": 3},
        {"id": "c", "path": "p/c.jpg", "content_type": "image/jpeg", "storage": "s3"},                 # already moved
        {"id": "d", "path": "p/d.jpg", "content_type": "image/jpeg", "deleted": True}])                # deleted: ignored


async def test_copy_moves_each_image_and_marks_it(db):
    await seed_uploads(db)
    st, get, put = fake_stores({"p/a.jpg": b"AAAAA", "p/b.jpg": b"BBB"})
    out = await M.copy_uploads(db, "s3", get, put)
    assert out["total"] == 3 and out["copied"] == 2 and out["already"] == 1 and out["failed"] == []
    assert st["s3"] == {"p/a.jpg": b"AAAAA", "p/b.jpg": b"BBB"} and st["emergent"]["p/a.jpg"] == b"AAAAA"      # source kept
    row = await db.uploads.find_one({"id": "a"})
    assert row["storage"] == "s3" and row["migrated_from"] == "emergent"
    again = await M.copy_uploads(db, "s3", get, put)
    assert again["copied"] == 0 and again["already"] == 3


async def test_dry_run_changes_nothing_and_limit_is_respected(db):
    await seed_uploads(db)
    st, get, put = fake_stores({"p/a.jpg": b"AAAAA", "p/b.jpg": b"BBB"})
    out = await M.copy_uploads(db, "s3", get, put, dry_run=True)
    assert out["copied"] == 2 and st["s3"] == {} and "storage" not in await db.uploads.find_one({"id": "a"})
    out = await M.copy_uploads(db, "s3", get, put, limit=1)
    assert out["copied"] == 1 and len(st["s3"]) == 1


async def test_a_bad_copy_is_reported_and_never_marked_moved(db):
    await seed_uploads(db)
    st, get, put = fake_stores({"p/a.jpg": b"AAAAA", "p/b.jpg": b"BB"})                              # b is the wrong size
    out = await M.copy_uploads(db, "s3", get, put)
    assert [f["id"] for f in out["failed"]] == ["b"] and "size" in out["failed"][0]["error"]
    assert (await db.uploads.find_one({"id": "b"}))["storage"] == "emergent"
    await db.uploads.update_one({"id": "a"}, {"$unset": {"storage": "", "migrated_from": ""}, "$set": {"path": "p/a.jpg"}})   # a moved fine above; put it back
    st2, get2, _ = fake_stores({"p/a.jpg": b"AAAAA", "p/b.jpg": b"BBB"})
    corrupt = lambda store, path, data, ct: st2[store].__setitem__(path, data[:-1]) or path           # noqa: E731
    out = await M.copy_uploads(db, "s3", get2, corrupt)
    assert {f["id"] for f in out["failed"]} == {"a", "b"} and all("does not match" in f["error"] or "size" in f["error"] for f in out["failed"])
    assert (await db.uploads.find_one({"id": "a"})).get("storage") is None
    st3, get3, put3 = fake_stores({})                                                                 # source file gone
    assert len((await M.copy_uploads(db, "s3", get3, put3))["failed"]) == 2


# ------------------------------------------------------------------ database comparison
async def test_comparison_detects_missing_extra_and_changed_data():
    a, b = AsyncMongoMockClient()["a"], AsyncMongoMockClient()["b"]
    for d in (a, b):
        await d.users.insert_many([{"_id": "1"}, {"_id": "2"}])
        await d.bookings.insert_many([{"_id": "x"}])
    assert (await M.compare_databases(a, b))["ok"]
    await b.users.insert_one({"_id": "3"})
    r = await M.compare_databases(a, b)
    assert not r["ok"] and "2 documents before, 3 after" in r["differences"][0]["problem"]
    await b.users.delete_one({"_id": "3"})
    await b.users.delete_one({"_id": "2"})
    await b.users.insert_one({"_id": "9"})
    assert "different ids" in (await M.compare_databases(a, b))["differences"][0]["problem"]
    await a.notes.insert_one({"_id": "n"})
    assert any(d["collection"] == "notes" and "missing" in d["problem"] for d in (await M.compare_databases(a, b))["differences"])


# ------------------------------------------------------------------ our own Google sign-in
@pytest.fixture
def google(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "secret")
    monkeypatch.setenv("GOOGLE_REDIRECT_URI", "https://api.example.com/api/auth/google/callback")
    monkeypatch.setenv("GOOGLE_ALLOWED_REDIRECTS", "https://app.example.com/,tez://")


class FakeHttp:
    """Stands in for httpx.AsyncClient in auth_routes: Google's token endpoint and Emergent's session endpoint."""
    token_status, token_body, emergent = 200, {"id_token": "idtok"}, {"status": 401, "json": {}}

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, data=None, **k):
        r = type("R", (), {})()
        r.status_code, r.json = FakeHttp.token_status, lambda: FakeHttp.token_body
        return r

    async def get(self, url, headers=None, **k):
        r = type("R", (), {})()
        r.status_code, r.json = FakeHttp.emergent["status"], lambda: FakeHttp.emergent["json"]
        return r


@pytest.fixture
def fakehttp(monkeypatch):
    FakeHttp.token_status, FakeHttp.token_body, FakeHttp.emergent = 200, {"id_token": "idtok"}, {"status": 401, "json": {}}
    monkeypatch.setattr(AR.httpx, "AsyncClient", FakeHttp)

    async def ok(tok):
        return {"email": "Aarav@Example.com", "email_verified": True, "name": "Aarav Mehta"}
    monkeypatch.setattr(AR, "_google_verify_id_token", ok)
    return FakeHttp


async def start_state(google_back="https://app.example.com/"):
    r = await AR.google_start(google_back, req())
    return r.headers["location"].split("state=")[1].split("&")[0]


async def test_start_sends_the_person_to_google_with_our_settings(db, google):
    r = await AR.google_start("https://app.example.com/", req())
    loc = r.headers["location"]
    assert r.status_code == 302 and loc.startswith("https://accounts.google.com/") and "client_id=cid.apps.googleusercontent.com" in loc
    assert "redirect_uri=https%3A%2F%2Fapi.example.com%2Fapi%2Fauth%2Fgoogle%2Fcallback" in loc and "scope=openid+email+profile" in loc


async def test_start_refuses_unknown_return_addresses_and_unconfigured_servers(db, google, monkeypatch):
    for bad in ("https://evil.example.net/", "javascript:alert(1)", "https://app.example.com/\nSet-Cookie: x=1"):
        with pytest.raises(HTTPException) as e:
            await AR.google_start(bad, req())
        assert e.value.status_code == 400
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET")
    with pytest.raises(HTTPException) as e:
        await AR.google_start("tez://", req())
    assert e.value.status_code == 404


async def test_full_sign_in_returns_a_one_time_session_that_works_once(db, google, fakehttp):
    await db.users.insert_one({"id": "u1", "name": "Aarav", "email": "aarav@example.com", "status": "active", "role": "customer", "mobile": "+919800000001"})
    state = await start_state()
    r = await AR.google_callback(req(), code="abc", state=state)
    back = r.headers["location"]
    assert back.startswith("https://app.example.com/?session_id=")
    sid = back.split("session_id=")[1]
    out = await AR.google_auth(AR.GoogleIn(session_id=sid), req())
    assert out["status"] == "signed_in" and out["user"]["id"] == "u1" and out["token"]
    with pytest.raises(HTTPException) as e:                                                      # replaying it
        await AR.google_auth(AR.GoogleIn(session_id=sid), req())
    assert e.value.status_code == 401


async def test_a_new_google_email_continues_to_the_profile_step(db, google, fakehttp):
    state = await start_state("tez://")
    sid = (await AR.google_callback(req(), code="abc", state=state)).headers["location"].split("session_id=")[1]
    out = await AR.google_auth(AR.GoogleIn(session_id=sid), req())
    assert out["status"] == "needs_profile" and out["email"] == "aarav@example.com" and out["google_token"]


async def test_expired_sessions_unverified_emails_and_forged_state_are_refused(db, google, fakehttp, monkeypatch):
    sid = (await AR.google_callback(req(), code="abc", state=await start_state())).headers["location"].split("session_id=")[1]
    await db.google_sessions.update_one({"id": sid}, {"$set": {"expires_at": "2020-01-01T00:00:00+00:00"}})
    with pytest.raises(HTTPException) as e:
        await AR.google_auth(AR.GoogleIn(session_id=sid), req())
    assert e.value.status_code == 401

    async def unverified(tok):
        return {"email": "a@example.com", "email_verified": False}
    monkeypatch.setattr(AR, "_google_verify_id_token", unverified)
    r = await AR.google_callback(req(), code="abc", state=await start_state())
    assert r.headers["location"].endswith("google_error=unverified") and await db.google_sessions.count_documents({}) == 1
    with pytest.raises(HTTPException) as e:
        await AR.google_callback(req(), code="abc", state="not-a-real-state")
    assert e.value.status_code in (400, 401)
    FakeHttp.token_status = 400
    r = await AR.google_callback(req(), code="abc", state=await start_state())
    assert "google_error=failed" in r.headers["location"]


async def test_cancelling_at_google_returns_to_the_app_without_a_session(db, google, fakehttp):
    r = await AR.google_callback(req(), code="", state=await start_state(), error="access_denied")
    assert r.headers["location"].endswith("google_error=cancelled") and await db.google_sessions.count_documents({}) == 0


async def test_sessions_the_app_did_not_get_from_us_still_go_to_emergent_until_you_switch(db, google, fakehttp):
    FakeHttp.emergent = {"status": 200, "json": {"email": "new@example.com", "name": "New Person"}}
    out = await AR.google_auth(AR.GoogleIn(session_id="emergent-session-xyz"), req())
    assert out["status"] == "needs_profile" and out["email"] == "new@example.com"
    FakeHttp.emergent = {"status": 401, "json": {}}
    with pytest.raises(HTTPException):
        await AR.google_auth(AR.GoogleIn(session_id="emergent-session-abc"), req())
