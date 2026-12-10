"""Check-in QR codes for client sites.

Each site has a secret token. Its QR code is printed, stuck up at the office, and staff scan it with their phone camera. That opens
{PUBLIC_APP_URL}/c/<token>, where a signed-in staff member sees their shift at that site and taps Check in (or Check out).
A selfie is optional with the QR (the code proves they were at the door); location is still recorded and still flagged if far away.
Only someone rostered at the site today can use it, so a photo of the QR is no use to anyone else. Replace the code if it leaks.
"""
import os
import secrets
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only, partner_only
    from backend.b2b_attendance import ensure_day, do_check_in, do_check_out, _view, ist_now
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only, partner_only
    from b2b_attendance import ensure_day, do_check_in, do_check_out, _view, ist_now

qr_router = APIRouter(prefix="/api")


def app_url() -> str:
    return (os.environ.get("PUBLIC_APP_URL") or "https://app.tezhelp.com").rstrip("/")


def qr_url(token: str) -> str:
    return f"{app_url()}/c/{token}"


async def _site(sid: str) -> dict:
    s = await db.b2b_sites.find_one({"id": sid}, {"_id": 0})
    if not s:
        raise HTTPException(404, "Site not found")
    return s


async def ensure_token(site: dict) -> str:
    if site.get("qr_token"):
        return site["qr_token"]
    token = secrets.token_urlsafe(12)
    res = await db.b2b_sites.update_one({"id": site["id"], "qr_token": {"$exists": False}}, {"$set": {"qr_token": token, "qr_created_at": now_iso()}})
    if res.modified_count:
        return token
    return (await _site(site["id"]))["qr_token"]


def _matrix(url: str) -> list:
    try:
        import segno
    except ImportError:
        raise HTTPException(503, "The QR library is not installed on the server yet. Ask your developer to install 'segno'.")
    q = segno.make(url, error="q")
    return [[bool(c) for c in row] for row in q.matrix]


# ---------------------------------------------------------------- admin
@qr_router.get("/admin/b2b/sites/{sid}/qr")
async def get_qr(sid: str, admin: dict = Depends(admin_only)):
    s = await _site(sid)
    token = await ensure_token(s)
    url = qr_url(token)
    return {"url": url, "created_at": s.get("qr_created_at"), "rotated_at": s.get("qr_rotated_at"), "rows": ["".join("1" if c else "0" for c in row) for row in _matrix(url)]}


@qr_router.post("/admin/b2b/sites/{sid}/qr/rotate")
async def rotate_qr(sid: str, admin: dict = Depends(admin_only)):
    await _site(sid)
    await db.b2b_sites.update_one({"id": sid}, {"$set": {"qr_token": secrets.token_urlsafe(12), "qr_rotated_at": now_iso()}})
    await audit(admin, "b2b_site_qr_replaced", "b2b_site", sid)
    return await get_qr(sid, admin)


def qr_page(title: str, client_name: str, site_name: str, url: str, steps: str, filename: str) -> Response:
    """One printable A4 page: a big QR code with a heading and three short steps for staff."""
    from fpdf import FPDF
    m = _matrix(url)
    n = len(m)
    p = FPDF(format="A4")
    p.add_page()
    p.set_auto_page_break(False)
    p.set_fill_color(11, 61, 44)
    p.rect(0, 0, 210, 52, "F")
    p.set_text_color(248, 249, 247)
    p.set_font("Helvetica", "B", 30)
    p.set_xy(15, 14)
    p.cell(180, 14, title)
    p.set_font("Helvetica", "", 14)
    p.set_xy(15, 32)
    p.cell(180, 8, f"{client_name}  |  {site_name}")
    p.set_text_color(11, 61, 44)
    size = 120.0
    cell = size / (n + 8)                       # 4 modules of quiet zone each side
    x0, y0 = (210 - size) / 2, 70.0
    p.set_fill_color(255, 255, 255)
    p.rect(x0 - 4, y0 - 4, size + 8, size + 8, "F")
    p.set_draw_color(11, 61, 44)
    p.set_line_width(0.6)
    p.rect(x0 - 4, y0 - 4, size + 8, size + 8)
    p.set_fill_color(11, 61, 44)
    for r, row in enumerate(m):
        for col, on in enumerate(row):
            if on:
                p.rect(x0 + (col + 4) * cell, y0 + (r + 4) * cell, cell + 0.05, cell + 0.05, "F")
    p.set_font("Helvetica", "B", 20)
    p.set_xy(15, 205)
    p.cell(180, 10, "TezHelp staff", align="C")
    p.set_font("Helvetica", "", 14)
    p.set_xy(30, 218)
    p.multi_cell(150, 8, steps, align="L")
    p.set_font("Helvetica", "", 10)
    p.set_text_color(90, 106, 98)
    p.set_xy(15, 280)
    p.cell(180, 6, "Please do not remove or photograph this code. TezHelp  |  99355 56714", align="C")
    return Response(bytes(p.output()), media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{filename}"'})


CHECKIN_STEPS = "1. Open your phone camera and point it at this code.\n2. Tap the link and sign in with your mobile number and PIN.\n3. Tap Check in when you arrive. Scan again to check out when you leave."


@qr_router.get("/admin/b2b/sites/{sid}/qr.pdf")
async def qr_pdf(sid: str, admin: dict = Depends(admin_only)):
    s = await _site(sid)
    c = await db.b2b_clients.find_one({"id": s["client_id"]}, {"_id": 0, "name": 1}) or {}
    return qr_page("Scan to check in", c.get("name", ""), s["name"], qr_url(await ensure_token(s)), CHECKIN_STEPS, f'checkin-qr-{s["name"][:30].replace(" ", "-")}.pdf')


# ---------------------------------------------------------------- staff
async def _resolve(token: str, user: dict) -> tuple:
    if not token or len(token) > 40:
        raise HTTPException(404, "This QR code is not valid. Ask the TezHelp office.")
    site = await db.b2b_sites.find_one({"qr_token": token}, {"_id": 0})
    if not site or site.get("status") != "active":
        raise HTTPException(404, "This QR code is not valid. Ask the TezHelp office.")
    d = today_ist().isoformat()
    await ensure_day(d, partner_id=user["id"], client_id=site["client_id"])
    r = await db.b2b_attendance.find_one({"site_id": site["id"], "partner_id": user["id"], "date": d}, {"_id": 0})
    client = await db.b2b_clients.find_one({"id": site["client_id"]}, {"_id": 0, "name": 1}) or {}
    return site, client, r


@qr_router.get("/partner/qr/{token}")
async def scan(token: str, user: dict = Depends(partner_only)):
    site, client, r = await _resolve(token, user)
    head = {"site_name": site["name"], "client_name": client.get("name", ""), "address": site.get("address", "")}
    if not r:
        return {**head, "shift": None, "message": "You are not on the roster for this site today. If you are covering someone, ask the TezHelp office to add you."}
    return {**head, "shift": (await _view([r], ist_now()))[0], "message": ""}


@qr_router.post("/partner/qr/{token}/check-in")
async def scan_in(token: str, file: Optional[UploadFile] = File(None), lat: Optional[float] = Form(None), lng: Optional[float] = Form(None),
                  accuracy: Optional[float] = Form(None), user: dict = Depends(partner_only)):
    _, _, r = await _resolve(token, user)
    if not r:
        raise HTTPException(403, "You are not on the roster for this site today. Ask the TezHelp office.")
    return await do_check_in(r, user, file, lat, lng, accuracy, method="qr")


@qr_router.post("/partner/qr/{token}/check-out")
async def scan_out(token: str, lat: Optional[float] = Form(None), lng: Optional[float] = Form(None), user: dict = Depends(partner_only)):
    _, _, r = await _resolve(token, user)
    if not r:
        raise HTTPException(403, "You are not on the roster for this site today. Ask the TezHelp office.")
    return await do_check_out(r, user, None, lat, lng, method="qr")
