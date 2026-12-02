# Iteration 14: regression for the feature/te-agent merge (Tez AI agent, Home Engine drafts, core regressions)
import os
import requests
import pytest
from dotenv import load_dotenv

load_dotenv("/app/frontend/.env")
BASE = (os.environ.get("EXPO_PUBLIC_BACKEND_URL") or os.environ.get("EXPO_BACKEND_URL")).rstrip("/")
API = f"{BASE}/api"
ADMIN = ("9028489568", "3070")
MEMBER = ("+12015550142", "1234")
PARTNER = ("9000011122", "4321")


def _login(ident, pin):
    r = requests.post(f"{API}/auth/login", json={"identifier": ident, "pin": pin}, timeout=20)
    assert r.status_code == 200, r.text
    return r.json()


def h(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture(scope="module")
def admin():
    d = _login(*ADMIN)
    assert d["user"]["role"] == "admin"
    return d["token"]


@pytest.fixture(scope="module")
def member():
    return _login(*MEMBER)["token"]


# --- Auth gating for new routers
def test_te_requires_auth():
    assert requests.get(f"{API}/te/config", timeout=15).status_code in (401, 403)
    assert requests.post(f"{API}/te/chat", json={"text": "hi"}, timeout=15).status_code in (401, 403)
    assert requests.get(f"{API}/home/overview", timeout=15).status_code in (401, 403)


def test_te_admin_forbidden_for_member(member):
    assert requests.get(f"{API}/admin/te/queue", headers=h(member), timeout=15).status_code in (401, 403)
    assert requests.get(f"{API}/admin/home/households", headers=h(member), timeout=15).status_code in (401, 403)


# --- Tez agent (member)
def test_te_config(member):
    r = requests.get(f"{API}/te/config", headers=h(member), timeout=15)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["name"] == "Tez" and d["ready"] is True


def test_te_chat_real_reply(member):
    r = requests.post(f"{API}/te/chat", headers=h(member), json={"text": "TEST_ Hi Tez, what can you help me with? Reply in one short sentence."}, timeout=120)
    assert r.status_code == 200, r.text
    d = r.json()
    print("chat keys:", list(d.keys()))
    txt = str(d.get("reply") or d.get("text") or d.get("message") or "")
    print("reply:", txt[:300])
    assert d.get("conversation_id")
    assert len(txt.strip()) > 0
    # latest conversation persisted
    r2 = requests.get(f"{API}/te/chat/latest", headers=h(member), timeout=15)
    assert r2.status_code == 200, r2.text


def test_te_member_requests_and_conversations(member):
    for p in ("/te/requests", "/te/conversations"):
        r = requests.get(f"{API}{p}", headers=h(member), timeout=15)
        assert r.status_code == 200, f"{p}: {r.text}"


# --- Home engine (member)
def test_home_overview_and_households(member):
    for p in ("/home/overview", "/home/households", "/home/inspection/slots"):
        r = requests.get(f"{API}{p}", headers=h(member), timeout=15)
        assert r.status_code == 200, f"{p}: {r.status_code} {r.text[:300]}"


# --- Admin new sections
def test_admin_te_and_home(admin):
    for p in ("/admin/te/queue", "/admin/te/settings", "/admin/home/households", "/admin/home/settings"):
        r = requests.get(f"{API}{p}", headers=h(admin), timeout=15)
        assert r.status_code == 200, f"{p}: {r.status_code} {r.text[:300]}"


# --- Premium/Gold drafts
def test_drafts_not_in_public_catalog():
    r = requests.get(f"{API}/catalog/plans", timeout=15)
    assert r.status_code == 200
    plans = r.json()
    assert len(plans) >= 1
    for p in plans:
        assert (p.get("home") or {}).get("tier") not in ("premium", "gold"), p["name"]
        assert p["name"] not in ("Premium Membership", "Gold Membership")


def test_drafts_listed_in_admin(admin):
    r = requests.get(f"{API}/admin/catalog/plans", headers=h(admin), timeout=15)
    assert r.status_code == 200, r.text
    plans = r.json() if isinstance(r.json(), list) else r.json().get("items", [])
    tiers = {}
    for p in plans:
        t = (p.get("home") or {}).get("tier")
        if t:
            tiers.setdefault(t, []).append(p)
    assert len(tiers.get("premium", [])) == 1, tiers.keys()
    assert len(tiers.get("gold", [])) == 1
    for t in ("premium", "gold"):
        p = tiers[t][0]
        assert p["active"] is False and p["price"] == 0, p


# --- Regressions
def test_services_and_quote(member):
    s = requests.get(f"{API}/catalog/services", timeout=15)
    assert s.status_code == 200 and len(s.json()) > 0
    hh = requests.get(f"{API}/households", headers=h(member), timeout=15)
    assert hh.status_code == 200
    hhs = [x for x in hh.json() if not x.get("archived")]
    if not hhs:
        pytest.skip("member has no household")
    q = requests.post(f"{API}/bookings/quote", headers=h(member), json={"service_id": s.json()[0]["id"], "household_id": hhs[0]["id"]}, timeout=20)
    assert q.status_code == 200, q.text
    assert "total" in q.json() or "grand_total" in q.json() or "amount" in str(q.json())


def test_partner_login_and_jobs():
    d = _login(*PARTNER)
    assert d["user"]["role"] == "partner"
    r = requests.get(f"{API}/partner/me", headers=h(d["token"]), timeout=15)
    assert r.status_code == 200, r.text
    assert requests.get(f"{API}/partner/jobs", headers=h(d["token"]), timeout=15).status_code == 200


def test_admin_revenue_partners_stats(admin):
    for p in ("/admin/revenue", "/admin/partners", "/admin/stats", "/admin/memberships"):
        r = requests.get(f"{API}{p}", headers=h(admin), timeout=20)
        assert r.status_code == 200, f"{p}: {r.status_code} {r.text[:300]}"
