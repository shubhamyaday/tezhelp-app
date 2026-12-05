"""One itemised price breakup for every payment screen: what each thing costs at list price, every discount by name, GST by rate, and the total.

The same shape is built for a service booking, a membership and a plan top-up, so the app can show one component everywhere:

    items      [{name, detail, amount, gst_rate}]          price of each thing before any discount, excluding GST
    list_total                                              sum of the items
    discounts  [{key, label, note, amount}]                 each reason the price is lower, amounts are positive
    discount_total
    taxable                                                 list_total - discount_total: the amount GST is charged on
    gst        [{rate, on, amount}], gst_total
    total                                                   what the customer pays now
    notes      [str]

It is built from the very lines the server charges, never recomputed on the phone, so the screen and the payment can't disagree."""
try:
    from backend.core import r2
except ModuleNotFoundError:
    from core import r2

COVERED_LABELS = {
    "covered": ("Covered by your membership", "This visit is part of your plan, so there is nothing to pay for it"),
    "free_addon": ("Free add-on (plan credit)", "Your plan's monthly add-on credit"),
    "member_price": ("Member price", "The lower rate TezHelp members get"),
}


def _add_inclusive(items: list, discounts: list, total: float) -> None:
    """Display only. Each item and discount as the customer sees it, GST included, so the rows add up exactly to the amount charged:
    items are grossed up at their own rate; the discounts share what is left between the item total and the charge (the last absorbs rounding)."""
    for i in items:
        i["amount_incl"] = r2(i["amount"] * (1 + float(i.get("gst_rate") or 0) / 100))
    list_incl = r2(sum(i["amount_incl"] for i in items))
    off_incl = r2(list_incl - r2(total))
    if not discounts or off_incl <= 0:
        for d in discounts:
            d["amount_incl"] = 0.0
        if items and abs(list_incl - r2(total)) < 0.05 and not discounts:
            items[-1]["amount_incl"] = r2(items[-1]["amount_incl"] + r2(total) - list_incl)      # a paisa of rounding never shows as a gap
        return
    ex_total = sum(d["amount"] for d in discounts) or 1.0
    used = 0.0
    for n, d in enumerate(discounts):
        d["amount_incl"] = r2(off_incl - used) if n == len(discounts) - 1 else r2(off_incl * d["amount"] / ex_total)
        used = r2(used + d["amount_incl"])


def _finish(items: list, discounts: list, gst_parts: list, total: float, notes: list) -> dict:
    """Assemble the breakup and make the parts add up exactly to the amount charged."""
    list_total = r2(sum(i["amount"] for i in items))
    discount_total = r2(sum(d["amount"] for d in discounts))
    taxable = r2(list_total - discount_total)
    if discounts:                                   # rounding left over from splitting is absorbed by the last discount, never by the total
        drift = r2(list_total - discount_total - taxable)
        discounts[-1]["amount"] = r2(discounts[-1]["amount"] + drift)
    groups: dict = {}
    for rate, on, amt in gst_parts:
        g = groups.setdefault(float(rate), {"rate": float(rate), "on": 0.0, "amount": 0.0})
        g["on"], g["amount"] = r2(g["on"] + on), r2(g["amount"] + amt)
    gst = sorted((g for g in groups.values() if g["on"] or g["amount"]), key=lambda g: g["rate"])
    gst_total = r2(sum(g["amount"] for g in gst))
    _add_inclusive(items, discounts, total)
    return {"items": items, "list_total": list_total, "list_total_incl": r2(sum(i["amount_incl"] for i in items)),
            "discount_total_incl": r2(sum(d["amount_incl"] for d in discounts)),
            "gst_included": r2(sum(g["amount"] for g in gst)), "discounts": [d for d in discounts if d["amount"] > 0], "discount_total": discount_total,
            "taxable": taxable, "gst": gst, "gst_total": gst_total, "total": r2(total), "notes": notes,
            "balanced": abs(r2(taxable + gst_total) - r2(total)) < 0.011}


def booking_breakup(lines: list[dict], total: float) -> dict:
    """From the priced lines of a booking quote (core.line). Needs each line's list_unit_price to show what a discount took off."""
    items, disc, gst_parts, notes = [], {}, [], []
    for l in lines:
        unit_list = float(l.get("list_unit_price", l["unit_price"]))
        listed = r2(unit_list * l["qty"])
        qty = f" × {l['qty']}" if l["qty"] > 1 else ""
        items.append({"name": l["name"].replace(" (free with your plan)", ""), "detail": f"{l['qty']} × ₹{unit_list:,.2f}".replace(".00", "") if l["qty"] > 1 else "",
                      "amount": listed, "gst_rate": l["gst_rate"], "kind": l["kind"]})
        off = r2(listed - l["amount"])
        if off > 0:
            key = ("covered" if l["kind"] in ("service", "extra_units") else "free_addon") if l["covered"] else "member_price"
            disc[key] = r2(disc.get(key, 0) + off)
        if l["amount"] or l["gst"]:
            gst_parts.append((l["gst_rate"], l["amount"], l["gst"]))
    mem_listed = sum(r2(float(l.get("list_unit_price", l["unit_price"])) * l["qty"]) for l in lines if l["kind"] in ("service", "extra_units") and not l["covered"])
    def label(k):
        if k == "member_price" and mem_listed > 0:
            return f"{COVERED_LABELS[k][0]} ({round(disc[k] / mem_listed * 100, 1):g}% off)"
        return COVERED_LABELS[k][0]
    discounts = [{"key": k, "label": label(k), "note": COVERED_LABELS[k][1], "amount": disc[k]} for k in ("covered", "free_addon", "member_price") if k in disc]
    if any(i["kind"] == "platform_fee" for i in items):
        notes.append("Members don't pay the platform fee.")
    return _finish(items, discounts, gst_parts, total, notes)


def membership_breakup(q: dict, plan: dict | None, parts: list[tuple], capped_note: str = "") -> dict:
    """From a membership quote. `parts` are the discount sources as (label, percent, note); the discount the quote applied is split between them
    in proportion, so each is shown separately and they add up to the discount actually taken off."""
    # extras bought with a plan are shown at the normal price, then the member price and the visit-frequency discount are taken off by name
    items = [{"name": l["name"], "detail": "", "amount": r2(l["amount"] + l.get("member_saving", 0) + l.get("frequency_saving", 0)), "gst_rate": q["gst_rate"], "kind": "membership"} for l in q["lines"]]
    discounts, notes = [], []
    ms = r2(sum(l.get("member_saving", 0) for l in q["lines"]))
    fs = r2(sum(l.get("frequency_saving", 0) for l in q["lines"]))
    if ms > 0:
        pcts = sorted({l["member_pct"] for l in q["lines"] if l.get("member_saving")})
        discounts.append({"key": "member_price", "label": f"Member price ({pcts[0]:g}% off)" if len(pcts) == 1 else "Member price", "note": COVERED_LABELS["member_price"][1], "amount": ms})
    if fs > 0:
        pcts = sorted({l["frequency_pct"] for l in q["lines"] if l.get("frequency_saving")})
        discounts.append({"key": "frequency", "label": f"Visit-frequency discount ({pcts[0]:g}%)" if len(pcts) == 1 and pcts[0] else "Visit-frequency discount", "note": "For booking this service more often", "amount": fs})
    total_pct = sum(p for _, p, _ in parts if p > 0)
    live = [(label, pct, note) for label, pct, note in parts if pct > 0]
    if q["discount"] > 0 and total_pct > 0:
        capped = capped_note != ""
        used = 0.0
        for i, (label, pct, note) in enumerate(live):
            amt = r2(q["discount"] - used) if i == len(live) - 1 else r2(q["discount"] * pct / total_pct)
            used = r2(used + amt)
            discounts.append({"key": "membership_discount", "label": label if capped else f"{label} ({pct:g}%)", "note": note, "amount": amt})
        if capped:
            notes.append(capped_note)
    gst_parts = [(q["gst_rate"], q["subtotal"], q["gst"])] if q["subtotal"] or q["gst"] else []
    if plan and plan.get("price_includes_gst"):
        notes.append(f"The plan price of ₹{plan['price'] * int(q['commitment_months'] if q['billing'] != 'monthly' else 1):,.0f} already includes GST. It is shown here split into price and GST.")
    if q.get("future_payments"):
        notes.append(q["future_note"].capitalize() + ", the same amount each time, collected automatically.")
    return _finish(items, discounts, gst_parts, q["due_today"], notes)


def topup_breakup(lines: list[dict], frac: float, due: float, remaining_days: int, period_days: int) -> dict:
    """A part-month top-up of a plan: each extra service for the days left in this cycle."""
    live = [l for l in lines if not l["already_covered"]]
    items = [{"name": f"{l['name']} · {l['target_units']} {str(l['unit_label']).removeprefix('per ')}(s) · {l['frequency_label']}", "detail": "",
              "amount": r2(l["list_monthly_ex_gst"] * frac), "gst_rate": l["gst_rate"], "kind": "topup"} for l in live]
    discounts = []
    ms, fs = r2(sum(l["member_saving_ex_gst"] for l in live) * frac), r2(sum(l["frequency_saving_ex_gst"] for l in live) * frac)
    if ms > 0:
        discounts.append({"key": "member_price", "label": "Member price", "note": COVERED_LABELS["member_price"][1], "amount": ms})
    if fs > 0:
        discounts.append({"key": "frequency", "label": "Visit-frequency discount", "note": "For booking this service more often", "amount": fs})
    taxable = r2(sum(i["amount"] for i in items) - ms - fs)
    rates = sorted({i["gst_rate"] for i in items})
    gst_total = r2(due - taxable)                                    # the charged amount decides: GST is whatever makes the total exact
    parts = [(rates[0], taxable, gst_total)] if len(rates) == 1 else [(0.0, taxable, gst_total)]
    notes = [f"Charged for the {remaining_days} day(s) left in this cycle ({remaining_days} of {period_days} days), not the full month."]
    if len(rates) > 1:
        notes.append("GST is the total across these services, which have different rates.")
    return _finish(items, discounts, parts, due, notes)
