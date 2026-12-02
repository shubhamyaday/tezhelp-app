"""Firebase push: device registration, sending, dead tokens, fallbacks. Firebase itself is faked; nothing leaves the machine."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import json

import httpx
import pytest
import pytest_asyncio
from fastapi import HTTPException
from mongomock_motor import AsyncMongoMockClient

import core
import push as P
import push_routes as PR

pytestmark = pytest.mark.asyncio
ADMIN = {"id": "adm", "name": "Ops", "role": "admin"}
TOK_A, TOK_B = "tokenA" + "x" * 30, "tokenB" + "y" * 30


class Fake:
    """Stands in for Firebase: records every call, answers per token."""
    def __init__(self):
        self.sent, self.imports, self.answers = [], [], {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if "batchImport" in str(request.url):
            self.imports.append(body)
            return httpx.Response(200, json={"results": [{"apns_token": body["apns_tokens"][0], "status": "OK", "registration_token": "fcm-for-" + body["apns_tokens"][0][:8] + "z" * 20}]})
        tok = body["message"]["token"]
        self.sent.append(body["message"])
        ans = self.answers.get(tok, 200)
        if ans == 200:
            return httpx.Response(200, json={"name": "projects/p/messages/1"})
        if ans == "dead":
            return httpx.Response(404, json={"error": {"status": "NOT_FOUND", "message": "Requested entity was not found.", "details": [{"errorCode": "UNREGISTERED"}]}})
        return httpx.Response(ans, json={"error": {"status": "UNAVAILABLE", "message": "try later"}})


@pytest_asyncio.fixture
async def env(monkeypatch):
    d = AsyncMongoMockClient()["vd_test"]
    core.db = PR.db = d
    await d.users.insert_many([{"id": "u1", "name": "Aarav", "role": "customer"}, {"id": "u2", "name": "Priya", "role": "customer"}, {"id": "adm", "name": "Ops", "role": "admin"}])
    sa = {"project_id": "tez-test", "client_email": "x@tez-test.iam.gserviceaccount.com", "private_key": "k"}
    monkeypatch.setenv("FIREBASE_SERVICE_ACCOUNT_JSON", json.dumps(sa))
    P.reset_fcm_for_tests()
    fake = Fake()
    monkeypatch.setattr(P, "_http_client", httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)))

    async def token():
        return "bearer-123"
    monkeypatch.setattr(P, "_access_token", token)
    monkeypatch.setattr(P.asyncio, "sleep", lambda *_: _noop())
    yield d, fake
    P.reset_fcm_for_tests()


async def _noop():
    return None


async def test_registering_stores_the_token_and_moves_it_to_the_latest_user(env):
    d, _ = env
    await P.register_device("u1", "android", TOK_A)
    await P.register_device("u2", "android", TOK_A)                 # same phone, someone else signed in
    rows = await d.push_tokens.find({}, {"_id": 0}).to_list(10)
    assert len(rows) == 1 and rows[0]["user_id"] == "u2"
    with pytest.raises(HTTPException):
        await P.register_device("u1", "android", "short")


async def test_only_the_newest_devices_are_kept_per_person(env):
    d, _ = env
    for i in range(13):
        await P.register_device("u1", "android", f"device{i:02d}" + "z" * 30)
    assert await d.push_tokens.count_documents({"user_id": "u1"}) == P.MAX_TOKENS_PER_USER


async def test_ios_apple_tokens_are_exchanged_for_firebase_tokens(env):
    d, fake = env
    await P.register_device("u1", "ios", "ab" * 32)
    assert fake.imports and fake.imports[0]["apns_tokens"] == ["ab" * 32] and fake.imports[0]["sandbox"] is False
    row = await d.push_tokens.find_one({"user_id": "u1"})
    assert row["token"].startswith("fcm-for-")


async def test_a_message_reaches_only_that_persons_devices_with_the_right_shape(env):
    d, fake = env
    await P.register_device("u1", "android", TOK_A)
    await P.register_device("u2", "android", TOK_B)
    await P.send_push(["u1"], {"title": "Quotes ready", "message": "Two quotes are in", "action_url": "/te-requests"})
    assert len(fake.sent) == 1
    m = fake.sent[0]
    assert m["token"] == TOK_A and m["notification"] == {"title": "Quotes ready", "body": "Two quotes are in"}
    assert m["data"]["action_url"] == "/te-requests" and all(isinstance(v, str) for v in m["data"].values())
    assert m["android"]["notification"]["channel_id"] == "default"


async def test_dead_tokens_are_removed_and_other_devices_still_get_it(env):
    d, fake = env
    await P.register_device("u1", "android", TOK_A)
    await P.register_device("u1", "android", TOK_B)
    fake.answers[TOK_A] = "dead"
    r = await P.send_fcm(["u1"], {"title": "t", "message": "m"})
    assert r == {"devices": 2, "sent": 1, "removed": 1, "failed": 0}
    assert [x["token"] async for x in d.push_tokens.find({})] == [TOK_B]


async def test_temporary_firebase_trouble_never_deletes_tokens_or_raises(env):
    d, fake = env
    await P.register_device("u1", "android", TOK_A)
    fake.answers[TOK_A] = 503
    await P.send_push(["u1"], {"title": "t", "message": "m"})                                   # must not raise
    assert await d.push_tokens.count_documents({}) == 1
    assert len([m for m in fake.sent if m["token"] == TOK_A]) == 2                              # tried once more, then gave up


async def test_notify_sends_in_app_and_push_and_respects_the_push_preference(env):
    d, fake = env
    await P.register_device("u1", "android", TOK_A)
    await core.notify("u1", "booking_update", "Your quotes are ready", "Compare them", "/te-requests")
    assert await d.notifications.count_documents({"user_id": "u1"}) == 1 and len(fake.sent) == 1
    await d.users.update_one({"id": "u1"}, {"$set": {"notif_prefs": {"push": False}}})
    await core.notify("u1", "booking_update", "Another", "x", "/")
    assert await d.notifications.count_documents({"user_id": "u1"}) == 2 and len(fake.sent) == 1   # in-app yes, push no
    await d.users.update_one({"id": "u1"}, {"$set": {"notif_prefs": {}}})
    await core.notify("u1", "booking_update", "Once", "x", "/", dedupe="same")
    await core.notify("u1", "booking_update", "Once", "x", "/", dedupe="same")
    assert len(fake.sent) == 2                                                                     # a repeated notification is not re-sent


async def test_signing_out_removes_that_phone_only_for_that_person(env):
    d, _ = env
    await P.register_device("u1", "android", TOK_A)
    await PR.unregister_push(PR.UnregisterIn(device_token=TOK_A), {"id": "u2"})                  # someone else can't remove it
    assert await d.push_tokens.count_documents({}) == 1
    await PR.unregister_push(PR.UnregisterIn(device_token=TOK_A), {"id": "u1"})
    assert await d.push_tokens.count_documents({}) == 0


async def test_without_firebase_credentials_the_old_relay_is_used(env, monkeypatch):
    d, fake = env
    monkeypatch.delenv("FIREBASE_SERVICE_ACCOUNT_JSON")
    P.reset_fcm_for_tests()
    calls = []

    async def relay(recipients, data, key=None, attempt=0):
        calls.append(recipients)
    monkeypatch.setattr(P, "_relay_send", relay)
    await P.send_push(["u1"], {"title": "t", "message": "m"})
    assert calls == [["u1"]] and not fake.sent


async def test_admin_status_and_test_push(env):
    d, fake = env
    st = await PR.push_status(ADMIN)
    assert st["provider"] == "firebase" and st["project_id"] == "tez-test" and st["my_devices"] == 0
    r = await PR.push_test(ADMIN)
    assert r["sent"] == 0 and "allow notifications" in r["message"]
    await P.register_device("adm", "android", TOK_A)
    r = await PR.push_test(ADMIN)
    assert r["sent"] == 1 and fake.sent[-1]["notification"]["title"] == "TezHelp test notification"


async def test_a_broken_service_account_falls_back_instead_of_crashing(env, monkeypatch):
    monkeypatch.setenv("FIREBASE_SERVICE_ACCOUNT_JSON", "{not json")
    P.reset_fcm_for_tests()
    assert P.fcm_enabled() is False
