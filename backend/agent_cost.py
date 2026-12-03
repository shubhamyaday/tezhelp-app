"""What the Tez agent (Claude) costs to run. Every call to Claude records its token counts; cost is worked out from the rates saved in Finance settings,
so changing a rate corrects the whole history. The total counts as an operating expense on the admin Overview (no input GST credit: it is a foreign service)."""
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

try:
    from backend.core import *  # noqa
    from backend.partners import admin_only
except ModuleNotFoundError:
    from core import *  # noqa
    from partners import admin_only

agent_router = APIRouter(prefix="/api")
# Defaults are placeholders. Check Anthropic's price page and set the real rates under Overview > Agent credits.
# Two price points: the small model (Haiku) used for short notes, and the main model (Sonnet / larger) used by the Tez chat agent.
# Cache multipliers are applied to the model's input rate: a cache write costs more than a normal input token, a cache read far less.
DEFAULT_RATES = {"input_usd_per_mtok": 1.0, "output_usd_per_mtok": 5.0, "main_input_usd_per_mtok": 3.0, "main_output_usd_per_mtok": 15.0,
                 "cache_write_x": 1.25, "cache_read_x": 0.1, "usd_inr": 85.0}
FEATURES = {"extra_work": "Extra-work price note", "warranty": "Warranty triage tip", "tez_chat": "Tez chat agent", "tez_search": "Tez web search (tokens only)", "other": "Other"}
BIG_MODELS = ("sonnet", "opus", "fable", "mythos")


async def rates() -> dict:
    s = await db.settings.find_one({"id": "finance"}, {"_id": 0}) or {}
    return {**DEFAULT_RATES, **(s.get("agent_rates") or {})}


def cost_inr(inp: int, out: int, r: dict, cache_write: int = 0, cache_read: int = 0, model: str = "") -> float:
    big = any(k in (model or "").lower() for k in BIG_MODELS)       # unknown / legacy rows are priced as the small model
    pin, pout = (r["main_input_usd_per_mtok"], r["main_output_usd_per_mtok"]) if big else (r["input_usd_per_mtok"], r["output_usd_per_mtok"])
    usd = inp * pin + out * pout + cache_write * pin * r["cache_write_x"] + cache_read * pin * r["cache_read_x"]
    return usd / 1_000_000 * r["usd_inr"]


def row_cost(x: dict, r: dict) -> float:
    return cost_inr(x["input_tokens"], x["output_tokens"], r, x.get("cache_write_tokens", 0), x.get("cache_read_tokens", 0), x.get("model", ""))


async def record(feature: str, model: str, inp: int, out: int, user_id: Optional[str] = None, ok: bool = True,
                 cache_write: int = 0, cache_read: int = 0, database=None) -> None:
    """Never raises: tracking must not break the feature it measures."""
    try:
        await (database if database is not None else db).agent_usage.insert_one({
            "id": uid(), "at": now_iso(), "feature": feature, "model": model, "input_tokens": int(inp or 0), "output_tokens": int(out or 0),
            "cache_write_tokens": int(cache_write or 0), "cache_read_tokens": int(cache_read or 0), "user_id": user_id, "ok": ok})
    except Exception:  # noqa: BLE001
        pass


def _d(iso: str) -> date:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(IST).date() if "T" in iso else date.fromisoformat(iso[:10])


async def rows_in(start: date, end: date) -> list:
    return [x for x in await db.agent_usage.find({}, {"_id": 0}).to_list(200000) if x.get("at") and start <= _d(x["at"]) <= end]


async def daily(start: date, end: date, r: Optional[dict] = None) -> dict:
    r = r or await rates()
    out: dict = {}
    for x in await rows_in(start, end):
        k = _d(x["at"]).isoformat()
        out[k] = out.get(k, 0.0) + row_cost(x, r)
    return out


async def summary(start: date, end: date, orders: int = 0, net_revenue: float = 0.0) -> dict:
    r = await rates()
    rows = await rows_in(start, end)
    ok = [x for x in rows if x.get("ok", True)]
    cost = round(sum(row_cost(x, r) for x in ok), 2)
    users = {x["user_id"] for x in ok if x.get("user_id")}
    customers = await db.users.count_documents({"role": "customer"})
    by_f: dict = {}
    by_u: dict = {}
    for x in ok:
        c = row_cost(x, r)
        f = by_f.setdefault(x["feature"], {"feature": x["feature"], "label": FEATURES.get(x["feature"], x["feature"]), "calls": 0, "tokens": 0, "cost": 0.0})
        f["calls"] += 1; f["tokens"] += x["input_tokens"] + x["output_tokens"] + x.get("cache_write_tokens", 0) + x.get("cache_read_tokens", 0); f["cost"] += c
        if x.get("user_id"):
            u = by_u.setdefault(x["user_id"], {"user_id": x["user_id"], "calls": 0, "cost": 0.0})
            u["calls"] += 1; u["cost"] += c
    top = sorted(by_u.values(), key=lambda u: -u["cost"])[:5]
    for u in top:
        doc = await db.users.find_one({"id": u["user_id"]}, {"name": 1}) or {}
        u["name"], u["cost"] = doc.get("name") or "Customer", round(u["cost"], 2)
    pct = lambda a, b: round(a / b * 100, 2) if b else 0.0  # noqa: E731
    c_in, c_w, c_r = sum(x["input_tokens"] for x in ok), sum(x.get("cache_write_tokens", 0) for x in ok), sum(x.get("cache_read_tokens", 0) for x in ok)
    return {"cost_inr": cost, "calls": len(ok), "failed_calls": len(rows) - len(ok), "input_tokens": c_in, "output_tokens": sum(x["output_tokens"] for x in ok),
            "cache_write_tokens": c_w, "cache_read_tokens": c_r, "cache_hit_pct": pct(c_r, c_in + c_w + c_r),
            "users": len(users), "avg_per_call": round(cost / len(ok), 3) if ok else 0.0, "avg_per_user": round(cost / len(users), 2) if users else 0.0,
            "avg_per_customer": round(cost / customers, 2) if customers else 0.0, "customers": customers, "avg_per_order": round(cost / orders, 2) if orders else 0.0, "pct_of_revenue": pct(cost, net_revenue),
            "by_feature": sorted(({**f, "cost": round(f["cost"], 2)} for f in by_f.values()), key=lambda f: -f["cost"]), "top_users": top, "rates": r,
            "note": "Estimated from token counts at the rates below. Compare with your Anthropic invoice and adjust the rates if they differ."}


class RatesIn(BaseModel):
    input_usd_per_mtok: float = Field(ge=0, le=1000)
    output_usd_per_mtok: float = Field(ge=0, le=1000)
    main_input_usd_per_mtok: float = Field(default=DEFAULT_RATES["main_input_usd_per_mtok"], ge=0, le=1000)
    main_output_usd_per_mtok: float = Field(default=DEFAULT_RATES["main_output_usd_per_mtok"], ge=0, le=1000)
    cache_write_x: float = Field(default=DEFAULT_RATES["cache_write_x"], ge=0, le=10)
    cache_read_x: float = Field(default=DEFAULT_RATES["cache_read_x"], ge=0, le=10)
    usd_inr: float = Field(gt=0, le=1000)


@agent_router.put("/admin/finance/agent-rates")
async def save_rates(body: RatesIn, admin: dict = Depends(admin_only)):
    await db.settings.update_one({"id": "finance"}, {"$set": {"agent_rates": body.model_dump()}}, upsert=True)
    return await rates()
