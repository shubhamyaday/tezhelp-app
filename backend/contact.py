"""What a partner, crew member or vendor may see of the customer. While a job is live they get name, phone, address and a navigation link so they can
reach the home and coordinate. Once the job is completed only the name stays; the server removes the rest, the app doesn't merely hide it."""
from urllib.parse import quote

VENDOR_GST_RATE = 18.0


def address_of(h: dict) -> str:
    h = h or {}
    return ", ".join(x for x in (h.get("flat"), h.get("society"), h.get("address"), h.get("locality"), h.get("city"), h.get("pincode")) if x)


def map_query(h: dict) -> str:
    """What Google Maps is asked to find when there is no pin. The flat number is left out: it is not on the map and makes the search miss the building."""
    h = h or {}
    return ", ".join(x for x in (h.get("society"), h.get("address"), h.get("locality"), h.get("city"), h.get("pincode")) if x)


def has_pin(h: dict) -> bool:
    h = h or {}
    return (h.get("lat") is not None and h.get("lng") is not None) or bool(h.get("map_link"))


def map_url(home) -> str:
    """The Navigate link. The customer's own pin wins, then their Google Maps link, then a search of the whole address (a plain string still works)."""
    if isinstance(home, str):
        return f"https://www.google.com/maps/dir/?api=1&destination={quote(home)}&travelmode=driving" if home else ""
    h = home or {}
    if h.get("lat") is not None and h.get("lng") is not None:
        return f"https://www.google.com/maps/dir/?api=1&destination={h['lat']},{h['lng']}&travelmode=driving"
    if h.get("map_link"):
        return h["map_link"]
    q = map_query(h)
    return f"https://www.google.com/maps/dir/?api=1&destination={quote(q)}&travelmode=driving" if q else ""


def customer_block(name: str, mobile: str, home: dict, done: bool) -> dict:
    """The fields to merge into a job view. `done` removes everything except the name."""
    if done:
        return {"customer_name": name or "Customer", "customer_mobile": "", "address": "", "access_instructions": "", "preferences": "", "map_url": "", "contact_hidden": True}
    a = address_of(home)
    return {"customer_name": name or "Customer", "customer_mobile": mobile or "", "address": a, "access_instructions": (home or {}).get("access_instructions", ""),
            "preferences": (home or {}).get("preferences", ""), "map_url": map_url(home or {}), "map_precise": has_pin(home or {}), "contact_hidden": False}


def r2(x: float) -> float:
    return round(float(x) + 1e-9, 2)


def booking_breakup(lines: list[dict]) -> dict:
    """What the job was billed for, without TezHelp's own platform fee. Membership-covered lines show as covered."""
    rows = [{"name": l.get("name"), "qty": l.get("qty", 1), "amount": l.get("amount", 0), "gst_rate": l.get("gst_rate", 0), "gst": l.get("gst", 0), "covered": bool(l.get("covered"))}
            for l in lines or [] if l.get("kind") != "platform_fee"]
    sub, gst = r2(sum(x["amount"] for x in rows)), r2(sum(x["gst"] for x in rows))
    return {"lines": rows, "subtotal": sub, "gst": gst, "total": r2(sub + gst)}


def vendor_breakup(base_inr: float, extras: list[dict], rate: float = VENDOR_GST_RATE) -> dict:
    """A vendor's own price is GST-inclusive, so show how much of it is GST. TezHelp's margin is never part of this."""
    rows = [{"name": "Original job", "amount": r2(base_inr)}] + [{"name": e["title"], "amount": r2(e["amount_inr"])} for e in extras]
    total = r2(sum(x["amount"] for x in rows))
    gst = r2(total - total / (1 + rate / 100))
    return {"lines": rows, "total": total, "gst_included": gst, "excl_gst": r2(total - gst), "gst_rate": rate}
