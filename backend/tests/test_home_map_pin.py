"""The partner's Navigate button must reach the right door: the customer's own pin wins, a text search leaves out the flat number, only Google Maps
links are accepted, and visits already booked follow a corrected address."""
import asyncio
import os

for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "pin_test", "JWT_SECRET": "test-secret-0123456789abcdef0123456789",
             "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)

import pytest
from mongomock_motor import AsyncMongoMockClient

from contact import customer_block, map_query, map_url
from geo import clean_map_link, parse_pin, with_pin
from household_sync import sync_bookings

HOME = {"flat": "B-1204", "society": "DLF The Crest", "address": "Golf Course Road", "locality": "Sector 54", "city": "Gurugram", "pincode": "122002"}


def test_search_text_leaves_out_the_flat_number_but_keeps_the_rest():
    q = map_query(HOME)
    assert "B-1204" not in q and q == "DLF The Crest, Golf Course Road, Sector 54, Gurugram, 122002"
    assert "B-1204" in customer_block("A", "9", HOME, False)["address"]          # the partner still reads the full address, flat included


def test_pin_beats_link_beats_text():
    assert map_url({**HOME, "lat": 28.4421, "lng": 77.1012, "map_link": "https://maps.app.goo.gl/x"}).endswith("destination=28.4421,77.1012&travelmode=driving")
    assert map_url({**HOME, "map_link": "https://maps.app.goo.gl/abc"}) == "https://maps.app.goo.gl/abc"
    assert "destination=DLF%20The%20Crest" in map_url(HOME)
    assert map_url("Palm Court, Sector 66").startswith("https://www.google.com/maps/dir/?api=1&destination=Palm%20Court")
    assert map_url({}) == ""


def test_customer_block_tells_the_partner_whether_the_location_is_exact():
    assert customer_block("A", "9", HOME, False)["map_precise"] is False
    assert customer_block("A", "9", {**HOME, "lat": 28.4, "lng": 77.1}, False)["map_precise"] is True
    assert customer_block("A", "9", {**HOME, "map_link": "https://maps.app.goo.gl/x"}, False)["map_precise"] is True


def test_reads_the_dropped_pin_from_google_maps_links():
    assert parse_pin("https://www.google.com/maps/place/Tower/@28.4500,77.0900,17z/data=!3m1!4b1!4d!3d28.442100!4d77.101200") == (28.4421, 77.1012)
    assert parse_pin("https://www.google.com/maps/place/X/@28.45012,77.09001,17z") == (28.45012, 77.09001)
    assert parse_pin("https://www.google.com/maps?q=28.4421,77.1012") == (28.4421, 77.1012)
    assert parse_pin("https://maps.app.goo.gl/abc123") is None
    assert parse_pin("") is None


def test_only_google_maps_links_are_accepted():
    assert clean_map_link("") == "" and clean_map_link("  ") == ""
    assert clean_map_link("https://maps.app.goo.gl/abc") and clean_map_link("https://www.google.com/maps/place/x/@28.4,77.1,17z")
    for bad in ("http://maps.app.goo.gl/abc", "https://evil.example.com/maps", "https://www.google.com/search?q=x", "javascript:alert(1)", "my flat is near the gate", "https://maps.app.goo.gl/a b"):
        with pytest.raises(ValueError):
            clean_map_link(bad)


def test_with_pin_sets_lat_lng_or_clears_them():
    assert with_pin({"map_link": "https://www.google.com/maps?q=28.4421,77.1012"})["lat"] == 28.4421
    assert with_pin({"map_link": ""}) == {"map_link": "", "lat": None, "lng": None}


def test_upcoming_visits_follow_a_corrected_home_but_finished_ones_do_not():
    async def go():
        db = AsyncMongoMockClient()["t"]
        await db.households.insert_one({"id": "h1", **HOME, "lat": 28.4421, "lng": 77.1012, "map_link": "https://www.google.com/maps?q=28.4421,77.1012"})
        old = {"flat": "B-1204", "society": "DLF Crest", "locality": "Sector 54"}
        for bid, st in (("up", "confirmed"), ("pay", "pending_payment"), ("done", "completed"), ("gone", "cancelled")):
            await db.bookings.insert_one({"id": bid, "household_id": "h1", "status": st, "household_snapshot": dict(old)})
        await db.bookings.insert_one({"id": "other", "household_id": "h2", "status": "confirmed", "household_snapshot": dict(old)})
        assert await sync_bookings(db, "h1") == 2
        up = (await db.bookings.find_one({"id": "up"}))["household_snapshot"]
        assert up["society"] == "DLF The Crest" and up["lat"] == 28.4421 and up["address"] == "Golf Course Road"
        assert (await db.bookings.find_one({"id": "done"}))["household_snapshot"]["society"] == "DLF Crest"
        assert (await db.bookings.find_one({"id": "gone"}))["household_snapshot"]["society"] == "DLF Crest"
        assert (await db.bookings.find_one({"id": "other"}))["household_snapshot"]["society"] == "DLF Crest"
        assert await sync_bookings(db, "missing") == 0
    asyncio.run(go())


def test_household_endpoint_data_checks_the_link_and_stores_the_pin():
    from fastapi import HTTPException
    import server as S
    ok = S._household_data(S.HouseholdIn(flat="B-1", society="Palm Court", locality="Sector 66", map_link="https://www.google.com/maps?q=28.4421,77.1012"))
    assert ok["lat"] == 28.4421 and ok["lng"] == 77.1012
    none = S._household_data(S.HouseholdIn(flat="B-1", society="Palm Court", locality="Sector 66"))
    assert none["map_link"] == "" and none["lat"] is None
    with pytest.raises(HTTPException) as e:
        S._household_data(S.HouseholdIn(flat="B-1", society="Palm Court", locality="Sector 66", map_link="https://evil.example.com/maps"))
    assert e.value.status_code == 400 and "Google Maps" in e.value.detail
