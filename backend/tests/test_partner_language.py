"""The language a partner or crew member sees the app in is saved on their account."""
from __future__ import annotations

import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "vd_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from fastapi import HTTPException

import partners as PT
from tests.test_vendors import ADMIN, db  # noqa: F401

pytestmark = pytest.mark.asyncio


async def make(db):
    PT.db = db
    c = await PT.create_partner(PT.PartnerIn(name="Ravi", mobile="9811111111", pin="1234", categories=["Bathroom"], salary_monthly=30000), ADMIN)
    return await db.users.find_one({"id": c["id"]})


async def test_unset_until_chosen_and_each_language_is_saved(db):  # noqa: F811
    u = await make(db)
    assert PT.partner_card(u)["language"] is None
    for lang in ("hi", "hinglish", "en"):
        assert await PT.set_language(PT.LanguageIn(language=lang), u) == {"language": lang}
        assert PT.partner_card(await db.users.find_one({"id": u["id"]}))["language"] == lang


async def test_unknown_language_is_refused_and_nothing_changes(db):  # noqa: F811
    u = await make(db)
    await PT.set_language(PT.LanguageIn(language="hi"), u)
    for bad in ("fr", "", "HI", "hi-IN"):
        with pytest.raises(HTTPException) as e:
            await PT.set_language(PT.LanguageIn(language=bad), u)
        assert e.value.status_code == 400
    assert PT.partner_card(await db.users.find_one({"id": u["id"]}))["language"] == "hi"


async def test_a_stored_value_that_is_no_longer_supported_counts_as_unset(db):  # noqa: F811
    u = await make(db)
    await db.users.update_one({"id": u["id"]}, {"$set": {"partner.language": "klingon"}})
    assert PT.partner_card(await db.users.find_one({"id": u["id"]}))["language"] is None
