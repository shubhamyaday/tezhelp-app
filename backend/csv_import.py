"""Admin CSV bulk import of customers, households and memberships (preview, mapping, validation, partial import, logs)."""
import csv
import io
from datetime import date

from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

try:
    from backend.core import *  # noqa
    from backend.admin import A, AdminMembershipIn, create_admin_membership, invite_customer
except ModuleNotFoundError:
    from core import *  # noqa
    from admin import A, AdminMembershipIn, create_admin_membership, invite_customer

csv_router = APIRouter(prefix="/api/admin")

# ------------------------------------------------------------------ CSV import
CSV_FIELDS = ["name", "mobile", "email", "household_name", "flat", "society", "address", "locality", "city", "pincode",
              "access_instructions", "bathrooms", "plan_name", "membership_start", "visits_used"]
SAMPLE = ("name,mobile,email,household_name,flat,society,address,locality,city,pincode,access_instructions,bathrooms,plan_name,membership_start,visits_used\n"
          "Asha Mehta,9876500001,asha@example.com,Home,B-1204,DLF The Crest,Sector 54 Road,Sector 54,Gurugram,122011,Ask guard to call,2,TezHelp Membership,2026-11-01,0\n"
          "Rohit Verma,9876500002,,Home,A-301,M3M Golf Estate,,Sector 65,Gurugram,122102,,1,,,\n")


@csv_router.get("/csv/sample", response_class=PlainTextResponse)
async def csv_sample():
    return PlainTextResponse(SAMPLE, headers={"Content-Disposition": "attachment; filename=tez_customers_sample.csv"})


class CsvIn(BaseModel):
    csv_text: str
    mapping: dict[str, str] = {}
    send_invites: bool = False
    file_name: str = "upload.csv"


def parse_csv(body: CsvIn) -> tuple[list[str], list[dict]]:
    if len(body.csv_text) > 2_000_000:
        raise HTTPException(400, "File too large (max 2 MB)")
    reader = csv.DictReader(io.StringIO(body.csv_text.lstrip("\ufeff")))
    headers = [h.strip() for h in (reader.fieldnames or [])]
    if not headers:
        raise HTTPException(400, "The file has no header row")
    mapping = {f: body.mapping.get(f) or (f if f in headers else "") for f in CSV_FIELDS}
    rows = []
    for raw in reader:
        raw = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
        rows.append({f: raw.get(h, "") if h else "" for f, h in mapping.items()})
    return headers, rows


async def validate_rows(rows: list[dict]) -> list[dict]:
    plans = {p["name"].lower(): p async for p in db.plans.find({}, {"_id": 0})}
    seen = set()
    out = []
    for i, r in enumerate(rows, start=2):
        errors, actions = [], []
        mobile = None
        if not r["name"]:
            errors.append("name is required")
        try:
            mobile = normalize_mobile(r["mobile"])
        except HTTPException as e:
            errors.append(f"mobile: {e.detail}")
        if mobile and mobile in seen:
            errors.append("duplicate mobile in this file")
        seen.add(mobile)
        existing = await db.users.find_one({"mobile": mobile}, {"id": 1}) if mobile else None
        actions.append("update customer" if existing else "create customer")
        has_hh = any(r[k] for k in ("flat", "society", "locality"))
        if has_hh:
            if not (r["flat"] and r["society"] and r["locality"]):
                errors.append("household needs flat, society and locality")
            elif existing and await db.households.find_one({"user_id": existing["id"], "flat": r["flat"], "society": r["society"]}):
                actions.append("household exists (skip)")
            else:
                actions.append("create household")
        if r["bathrooms"] and not r["bathrooms"].isdigit():
            errors.append("bathrooms must be a number")
        if r["plan_name"]:
            if r["plan_name"].lower() not in plans:
                errors.append(f"unknown plan '{r['plan_name']}'")
            elif not has_hh:
                errors.append("membership needs a household")
            else:
                if r["membership_start"]:
                    try:
                        date.fromisoformat(r["membership_start"])
                    except ValueError:
                        errors.append("membership_start must be YYYY-MM-DD")
                if existing and await db.memberships.find_one({"user_id": existing["id"], "status": {"$in": ["active", "paused"]}}):
                    actions.append("membership exists (skip)")
                else:
                    actions.append("create membership")
        if r["visits_used"] and not r["visits_used"].isdigit():
            errors.append("visits_used must be a number")
        out.append({"row": i, "data": {**r, "mobile": mobile or r["mobile"]}, "errors": errors, "actions": actions,
                    "status": "error" if errors else "ok"})
    return out


@csv_router.post("/csv/preview")
async def csv_preview(body: CsvIn, admin: dict = A):
    headers, rows = parse_csv(body)
    checked = await validate_rows(rows)
    return {"headers": headers, "fields": CSV_FIELDS, "rows": checked[:500], "total": len(checked),
            "valid": sum(1 for r in checked if r["status"] == "ok"), "invalid": sum(1 for r in checked if r["status"] == "error")}


@csv_router.post("/csv/import")
async def csv_import(body: CsvIn, admin: dict = A):
    _, rows = parse_csv(body)
    checked = await validate_rows(rows)
    plans = {p["name"].lower(): p async for p in db.plans.find({}, {"_id": 0})}
    summary = {"customers_created": 0, "customers_updated": 0, "households_created": 0, "memberships_created": 0,
               "skipped": 0, "errors": [], "invites": []}
    for r in checked:
        if r["errors"]:
            summary["skipped"] += 1
            summary["errors"].append({"row": r["row"], "errors": r["errors"]})
            continue
        d = r["data"]
        try:
            u = await db.users.find_one({"mobile": d["mobile"]})
            if u:
                upd = {"name": d["name"]} | ({"email": d["email"]} if d["email"] else {})
                await db.users.update_one({"id": u["id"]}, {"$set": upd})
                summary["customers_updated"] += 1
            else:
                u = {"id": uid(), "name": d["name"], "mobile": d["mobile"], "email": (d["email"] or "").lower() or None, "pin_hash": None,
                     "role": "customer", "status": "pending_activation", "source": "csv", "notif_prefs": {}, "session_version": 0,
                     "created_at": now_iso()}
                await db.users.insert_one(u)
                summary["customers_created"] += 1
                if body.send_invites:
                    summary["invites"].append(await invite_customer(u["id"], admin))
            hh = None
            if d["flat"] and d["society"]:
                hh = await db.households.find_one({"user_id": u["id"], "flat": d["flat"], "society": d["society"]})
                if not hh:
                    hh = {"id": uid(), "user_id": u["id"], "name": d["household_name"] or "Home", "flat": d["flat"], "society": d["society"],
                          "address": d["address"], "locality": d["locality"], "city": d["city"] or "Gurugram", "pincode": d["pincode"],
                          "access_instructions": d["access_instructions"], "bathrooms": int(d["bathrooms"] or 1), "preferences": "",
                          "created_at": now_iso()}
                    await db.households.insert_one(hh)
                    summary["households_created"] += 1
            if d["plan_name"] and hh and "create membership" in r["actions"]:
                await create_admin_membership(admin, AdminMembershipIn(user_id=u["id"], household_id=hh["id"],
                                                                       plan_id=plans[d["plan_name"].lower()]["id"],
                                                                       start_date=d["membership_start"] or None,
                                                                       visits_used=int(d["visits_used"] or 0)), "csv")
                summary["memberships_created"] += 1
        except HTTPException as e:
            summary["skipped"] += 1
            summary["errors"].append({"row": r["row"], "errors": [str(e.detail)]})
    log = {"id": uid(), "file_name": body.file_name, "admin_id": admin["id"], "admin_name": admin["name"], "rows": len(checked),
           **{k: v for k, v in summary.items() if k != "invites"}, "created_at": now_iso()}
    await db.import_logs.insert_one(dict(log))
    await audit(admin, "csv_import", "import", log["id"], {k: v for k, v in summary.items() if isinstance(v, int)})
    return summary


@csv_router.get("/imports")
async def imports(admin: dict = A):
    return await db.import_logs.find({}, {"_id": 0}).sort("created_at", -1).to_list(50)

