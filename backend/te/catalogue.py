"""Service catalogue for Tez, built from TezHelp's real `services` collection plus an optional admin-set list of
categories the operations team will source by hand.

status:
  bookable_in_app  an active service the customer books and pays for themselves in the app (Tez cannot book it)
  coming_soon      listed in the app but not bookable yet
  supported        the ops team sources/arranges this by hand (admin setting `te_ops_sourced`), or a verified onboarded vendor does it (fulfilment vendor_network)
Anything not listed is *not currently offered*; Tez may still raise an exploratory request for the team.
Prices come only from the services collection; Tez never estimates them.
"""
from __future__ import annotations

import re

GENERIC_WORDS = {"cleaning", "clean", "cleaned", "deep", "repair", "repairs", "fix", "service", "services", "servicing", "home",
                 "house", "need", "get", "find", "someone", "help", "install", "installation", "maintenance", "the", "and",
                 "for", "my", "can", "you", "book", "this", "that", "with", "want"}


def slug(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")


def book_link(service_id: str) -> str:
    return f"/booking/{service_id}"


class ServiceCatalogue:
    def __init__(self, db, availability_fn=None, vendors_fn=None):
        self._db = db
        self._vendors = vendors_fn                    # async () -> [{"category", "name"}] for verified, active onboarded vendors
        self._availability = availability_fn          # async (service_doc, days) -> [{"date", "slots":[{"time","remaining"}]}]

    async def _entries(self) -> list[dict]:
        out: list[dict] = []
        async for s in self._db.services.find({"$or": [{"active": True}, {"coming_soon": True}]}, {"_id": 0}).sort("sort", 1):
            active = bool(s.get("active"))
            e = {"key": s["id"], "name": s["name"], "category": slug(s.get("category") or s["name"]), "subcategory": None,
                 "description": s.get("description"), "keywords": [slug(s["name"]).replace("_", " ")],
                 "status": "bookable_in_app" if active else "coming_soon",
                 "fulfilment": "customer_books_in_app" if active else None}
            if active:
                price, gst = s.get("price"), s.get("gst_rate") or 0
                e.update({"unit_label": s.get("unit_label"), "duration_mins": s.get("duration_mins"), "book_link": book_link(s["id"]),
                          "includes": s.get("includes") or []})
                if price is not None:
                    e["price_inr"] = price
                    e["gst_rate_percent"] = gst
                    e["price_with_gst_inr"] = round(price * (1 + gst / 100), 2)
                    e["price_note"] = (f"₹{price:g} {s.get('unit_label') or ''} plus {gst:g}% GST "
                                       f"(₹{round(price * (1 + gst / 100), 2):g} with GST). Member prices and add-ons are shown when booking.").replace("  ", " ")
            out.append(e)
        st = await self._db.settings.find_one({"id": "global"}, {"te_ops_sourced": 1}) or {}
        for o in st.get("te_ops_sourced") or []:
            if isinstance(o, dict) and o.get("name"):
                out.append({"key": f"ops:{slug(o['name'])}", "name": o["name"], "category": slug(o.get("category") or o["name"]),
                            "subcategory": slug(o.get("subcategory")) or None, "description": o.get("description"),
                            "keywords": [str(k).lower() for k in o.get("keywords", [])],
                            "status": "supported", "fulfilment": "ops_fulfilled"})
        seen = {e["category"] for e in out}
        for v in (await self._vendors() if self._vendors else []):
            c = slug(v.get("category"))
            if c and c not in seen:
                seen.add(c)
                out.append({"key": f"vendor:{c}", "name": v.get("name") or c.replace("_", " ").title(), "category": c, "subcategory": None,
                            "description": "Done by a verified TezHelp partner business. Tez gets quotes and manages the job; you approve and pay in the app.",
                            "keywords": [c.replace("_", " ")], "status": "supported", "fulfilment": "vendor_network"})
        return out

    async def list(self, query: str | None = None, include_unsupported: bool = True) -> list[dict]:
        docs = await self._entries()
        if not include_unsupported:
            docs = [d for d in docs if d["status"] in ("supported", "bookable_in_app")]
        if query:
            tokens = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 2]
            specific = [t for t in tokens if t not in GENERIC_WORDS]     # "curtain cleaning" must not match "bathroom cleaning"
            tokens = specific or tokens
            if tokens:
                def hit(d):
                    hay = " ".join([d["name"], d["category"], d.get("subcategory") or "", " ".join(d.get("keywords", []))]).lower().replace("_", " ")
                    return any(t in hay for t in tokens)
                docs = [d for d in docs if hit(d)]
        return docs

    async def match(self, category: str, subcategory: str | None = None) -> dict | None:
        cat = slug(category)
        docs = [d for d in await self._entries() if d["category"] == cat or slug(d["name"]) == cat]
        if not docs:
            return None
        if subcategory:
            for d in docs:
                if d.get("subcategory") == slug(subcategory):
                    return d
        return docs[0]

    async def open_slots(self, service_key: str, on_date: str | None = None, max_days: int = 5) -> dict:
        """Real availability from the booking engine for a bookable service. Empty list means nothing is open."""
        if not self._availability:
            return {"available": None, "note": "Availability is not connected."}
        svc = await self._db.services.find_one({"id": service_key, "active": True}, {"_id": 0})
        if not svc:
            return {"available": None, "note": "Service is not bookable."}
        days = await self._availability(svc, None)
        if on_date:
            days = [d for d in days if d["date"] == on_date]
            return {"date": on_date, "slots": days[0]["slots"] if days else [], "open": bool(days)}
        return {"next_open_days": [{"date": d["date"], "times": [s["time"] for s in d["slots"]]} for d in days[:max_days]]}
