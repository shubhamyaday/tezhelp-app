"""Policy pages (Terms of Service, Privacy Policy, Refund Policy and any page the admin adds) that the admin edits as a draft and publishes.

Public, no sign-in:   GET /api/laundry/policies, /{key} (JSON with ready HTML) and /{key}/page (a full web page).
Admin:                /api/laundry/admin/policies... list, read, save draft, preview, publish, discard changes, version history, restore, add and delete pages.
The pages are written in a small Markdown: ## headings, paragraphs, - bullet lists, | tables |, **bold**, *italic*, [links](url). Raw HTML is never allowed."""
import html as _html
import os
import re
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

try:
    from backend.ld_core import *  # noqa
    from backend import ld_core as C
    from backend.partners import admin_only
except ModuleNotFoundError:
    from ld_core import *  # noqa
    import ld_core as C
    from partners import admin_only

policy_router = APIRouter(prefix="/api/laundry/policies")
admin_policy_router = APIRouter(prefix="/api/laundry/admin/policies")

COMPANY = "TezHelp Hospitality"
CORE = {"terms": ("Terms of Service", "2026-12-28"), "privacy": ("Privacy Policy", "2026-12-11"), "refund": ("Refund Policy", "2026-12-28")}
LETTER = {"terms": "T", "privacy": "P", "refund": "R"}
DEFAULT_REV = 13          # bump when the built-in text changes; pages the admin has never edited are brought up to date
MAX_BODY = 60000
SLUG = re.compile(r"^[a-z][a-z0-9-]{2,39}$")

STYLE = ("body{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;line-height:1.6;color:#2B1B2E;max-width:760px;margin:0 auto;padding:32px 20px 64px;background:#fff}"
         "h1{color:#C2335C;margin-bottom:4px}h2{color:#C2335C;margin-top:32px;font-size:1.15rem}h3{color:#C2335C;font-size:1rem}p,li{font-size:1rem}.muted{color:#6B5A6E;font-size:.9rem}"
         "a{color:#C2335C}nav{margin-bottom:24px;font-size:.9rem}table{border-collapse:collapse;width:100%}td,th{border:1px solid #EBD7DD;padding:8px;text-align:left;vertical-align:top;font-size:.95rem}th{background:#FFF1F4}")


# ---------------------------------------------------------------- the small Markdown
def _inline(s: str) -> str:
    s = _html.escape(s, quote=False)

    def link(m):
        url = _html.unescape(m.group(2)).strip()
        if not re.match(r"^(https?://|mailto:|/|#)", url):
            return m.group(1)
        return f'<a href="{_html.escape(url, quote=True)}">{m.group(1)}</a>'
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\*\w])\*(?!\s)(.+?)(?<!\s)\*(?![\*\w])", r"<em>\1</em>", s)
    return s


def render_md(md: str) -> str:
    out, para, items, rows = [], [], [], []

    def flush():
        nonlocal para, items, rows
        if para:
            out.append("<p>" + "<br>".join(_inline(x) for x in para) + "</p>")
        if items:
            out.append("<ul>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + "</ul>")
        if rows:
            cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
            body = [r for r in cells if not all(re.fullmatch(r":?-{2,}:?", c) for c in r)]
            if body:
                head, rest = body[0], body[1:]
                out.append("<table><tr>" + "".join(f"<th>{_inline(c)}</th>" for c in head) + "</tr>" + "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rest) + "</table>")
        para, items, rows = [], [], []

    for raw in (md or "").replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            flush(); continue
        m = re.match(r"^(#{1,3})\s+(.*)$", line)
        if m:
            flush(); lvl = max(2, len(m.group(1)))        # the page title is the h1, so # and ## are both section headings
            out.append(f"<h{lvl}>{_inline(m.group(2))}</h{lvl}>"); continue
        if re.match(r"^[-*]\s+", line):
            if para or rows:
                flush()
            items.append(re.sub(r"^[-*]\s+", "", line)); continue
        if line.lstrip().startswith("|"):
            if para or items:
                flush()
            rows.append(line); continue
        if items or rows:
            flush()
        para.append(line)
    flush()
    return "\n".join(out)


def _date_text(d: str) -> str:
    try:
        x = datetime.strptime(d[:10], "%Y-%m-%d")
        return f"{x.day} {x.strftime('%B %Y')}"
    except Exception:
        return d


def min_weight_text(cfg: dict) -> str:
    """The minimum order weight for the policy text: one figure when every service and speed shares it, otherwise each one."""
    vals = {(sv, sp): C.min_order_grams(cfg, sv, sp) for sv in SERVICES if not C.per_piece(sv) for sp in SPEEDS}
    kg = lambda g: f"{g / 1000:g} kg"
    if len(set(vals.values())) == 1:
        return kg(next(iter(vals.values())))
    return "; ".join(f"{SERVICE_LABEL[sv]}, {sp.replace('_', '-')}: {kg(g)}" for (sv, sp), g in vals.items())


def min_pieces_text(cfg: dict) -> str:
    n = {sp: C.pieces_of(C.min_order_grams(cfg, "iron_piece", sp)) for sp in C.speeds_of("iron_piece")}
    return f"{n['next_day']} pieces for next-day, {n['express']} for Express and {n['tez']} for Tez"


def ambassador_text(cfg: dict) -> str:
    """The ambassador benefit in words, from the figures in Settings."""
    a = cfg.get("ambassador") or {}
    kg = lambda g: f"{g / 1000:g} kg"
    free = " and ".join(f"{kg(a['free_grams'][sv])} of {SERVICE_LABEL[sv]}" for sv in AMB_SERVICES if a.get("free_grams", {}).get(sv))
    rates = {a["rate"][sv] for sv in AMB_SERVICES if a.get("rate", {}).get(sv)}
    rate = f"Rs {min(rates) / 100:g} a kilo" if len(rates) == 1 else "the ambassador rate shown in the app"
    return f"{free or 'no free kilos'} free each month, then {rate}"


def fill(md: str, cfg: dict) -> str:
    """Put the live figures into a policy: {{min_weight}} becomes the minimum order weight set in the admin Settings."""
    return (md or "").replace("{{min_weight}}", min_weight_text(cfg)).replace("{{min_pieces}}", min_pieces_text(cfg)).replace("{{ambassador_benefit}}", ambassador_text(cfg))


def block(title: str, md: str, effective: str) -> str:
    """What sits inside the page: the title, the effective line, and the body."""
    return f'<h1>{_html.escape(title)}</h1><p class="muted">{COMPANY} &middot; Effective {_html.escape(_date_text(effective))}</p>\n{render_md(md)}'


def page(title: str, inner: str, nav: list) -> str:
    links = " &middot; ".join(f'<a href="{_html.escape(u, quote=True)}">{_html.escape(t)}</a>' for t, u in nav)
    return (f'<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{_html.escape(title)} | TezHelp</title>'
            f'<link rel="icon" href="/brand/favicon.svg" type="image/svg+xml"><style>{STYLE}</style></head><body><nav><a href="https://app.tezhelp.com/">TezHelp</a> &middot; {links}</nav>'
            f'<main id="policy">{inner}</main></body></html>')


# ---------------------------------------------------------------- storage
def default_body(key: str) -> str:
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "policy_defaults", f"{key}.md"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


async def _get(key: str) -> Optional[dict]:
    db = C._db()
    d = await db.ld_policies.find_one({"key": key}, {"_id": 0})
    if d is None and key in CORE:
        title, eff = CORE[key]
        body = default_body(key)
        d = {"key": key, "core": True, "title": title, "published_title": title, "published": body, "draft": body, "draft_title": title, "version": 1, "effective": eff, "published_at": eff + "T00:00:00+00:00",
             "published_by": "TezHelp", "draft_updated_at": None, "draft_by": "", "history": [], "rev": DEFAULT_REV}
        try:
            await db.ld_policies.insert_one(dict(d))
        except Exception:
            d = await db.ld_policies.find_one({"key": key}, {"_id": 0}) or d
    elif d and d.get("core") and d.get("rev", 1) < DEFAULT_REV:
        if d["version"] == 1 and d["draft"] == d["published"]:          # never edited by the admin: bring it up to the new built-in text
            body = default_body(key)
            d = {**d, "published": body, "draft": body, "rev": DEFAULT_REV, "effective": ist(now()).date().isoformat(), "published_at": iso(now())}
            await db.ld_policies.update_one({"key": key}, {"$set": {"published": body, "draft": body, "rev": DEFAULT_REV, "effective": d["effective"], "published_at": d["published_at"]}})
        else:                                                          # edited by the admin: leave their text alone
            await db.ld_policies.update_one({"key": key}, {"$set": {"rev": DEFAULT_REV}})
    return d


async def legal_version() -> str:
    """Which published versions of the three core policies a person agreed to, for example T2-P1-R1."""
    parts = []
    for k in ("terms", "privacy", "refund"):
        d = await C._db().ld_policies.find_one({"key": k}, {"_id": 0, "version": 1})
        parts.append(f"{LETTER[k]}{(d or {}).get('version', 1)}")
    return "-".join(parts)


async def _nav() -> list:
    out = []
    for k, (t, _) in CORE.items():
        d = await _get(k)
        out.append((d["published_title"], f"/{k}.html"))
    return out


def _published(d: dict, cfg: dict) -> dict:
    return {"key": d["key"], "title": d["published_title"], "version": d["version"], "effective": d["effective"], "html": block(d["published_title"], fill(d["published"], cfg), d["effective"])}


# ---------------------------------------------------------------- public
@policy_router.get("")
async def list_public():
    docs = [d async for d in C._db().ld_policies.find({"published": {"$ne": None}}, {"_id": 0, "key": 1, "published_title": 1, "version": 1, "effective": 1})]
    for k in CORE:
        if not any(d["key"] == k for d in docs):
            d = await _get(k); docs.append(d)
    return [{"key": d["key"], "title": d["published_title"], "version": d["version"], "effective": d["effective"]} for d in docs]


@policy_router.get("/{key}")
async def read_public(key: str):
    d = await _get(key)
    if not d or not d.get("published"):
        raise HTTPException(404, "Page not found")
    return JSONResponse(_published(d, await C.get_config()), headers={"Cache-Control": "public, max-age=60"})


@policy_router.get("/{key}/page")
async def page_public(key: str):
    d = await _get(key)
    if not d or not d.get("published"):
        raise HTTPException(404, "Page not found")
    return HTMLResponse(page(d["published_title"], _published(d, await C.get_config())["html"], await _nav()), headers={"Cache-Control": "public, max-age=60"})


# ---------------------------------------------------------------- admin
def _status(d: dict) -> dict:
    changed = d["draft"] != (d["published"] or "") or d["draft_title"] != d["published_title"]
    return {"key": d["key"], "core": bool(d.get("core")), "title": d["draft_title"], "published_title": d["published_title"], "version": d["version"], "effective": d["effective"], "published_at": d["published_at"],
            "published_by": d.get("published_by", ""), "has_changes": changed, "draft_updated_at": d.get("draft_updated_at"), "draft_by": d.get("draft_by", "")}


async def _need(key: str) -> dict:
    d = await _get(key)
    if not d:
        raise HTTPException(404, "Page not found")
    return d


@admin_policy_router.get("")
async def admin_list(admin: dict = Depends(admin_only)):
    for k in CORE:
        await _get(k)
    docs = [d async for d in C._db().ld_policies.find({}, {"_id": 0})]
    docs.sort(key=lambda d: (not d.get("core"), d["key"] != "terms", d["key"]))
    return [_status(d) for d in docs]


@admin_policy_router.get("/{key}")
async def admin_read(key: str, admin: dict = Depends(admin_only)):
    d = await _need(key)
    return {**_status(d), "draft": d["draft"], "published": d["published"], "history": [{"version": h["version"], "at": h["at"], "by": h.get("by", ""), "note": h.get("note", ""), "title": h["title"], "effective": h.get("effective", "")} for h in reversed(d.get("history", []))]}


class DraftIn(BaseModel):
    title: str = Field(min_length=2, max_length=80)
    body: str = Field(max_length=MAX_BODY)


@admin_policy_router.put("/{key}/draft")
async def save_draft(key: str, body: DraftIn, admin: dict = Depends(admin_only)):
    d = await _need(key)
    await C._db().ld_policies.update_one({"key": key}, {"$set": {"draft": body.body.replace("\r\n", "\n"), "draft_title": body.title.strip(), "draft_updated_at": iso(now()), "draft_by": admin.get("name", "Admin")}})
    return _status(await _need(key))


class PreviewIn(BaseModel):
    title: str = Field(default="Preview", max_length=80)
    body: str = Field(max_length=MAX_BODY)
    effective: Optional[str] = None


@admin_policy_router.post("/preview")
async def preview(body: PreviewIn, admin: dict = Depends(admin_only)):
    eff = body.effective or ist(now()).date().isoformat()
    return {"html": block(body.title.strip() or "Preview", fill(body.body, await C.get_config()), eff)}


class PublishIn(BaseModel):
    note: str = Field(default="", max_length=200)
    effective: Optional[str] = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@admin_policy_router.post("/{key}/publish")
async def publish(key: str, body: PublishIn, admin: dict = Depends(admin_only)):
    d = await _need(key)
    if not d["draft"].strip():
        raise HTTPException(400, "The page is empty. Write something before publishing")
    if d["draft"] == d["published"] and d["draft_title"] == d["published_title"] and not body.effective:
        raise HTTPException(400, "There are no changes to publish")
    who = admin.get("name", "Admin")
    old = {"version": d["version"], "at": d["published_at"], "by": d.get("published_by", ""), "note": d.get("publish_note", ""), "title": d["published_title"], "body": d["published"], "effective": d["effective"]}
    t = iso(now())
    await C._db().ld_policies.update_one({"key": key}, {
        "$set": {"published": d["draft"], "published_title": d["draft_title"], "title": d["draft_title"], "version": d["version"] + 1, "published_at": t, "published_by": who, "publish_note": body.note.strip(),
                 "effective": body.effective or ist(now()).date().isoformat()},
        "$push": {"history": {"$each": [old], "$slice": -50}}})
    await C._db().ld_order_events.insert_one({"id": uid(), "order_id": f"policy:{key}", "at": t, "from": "", "to": "", "kind": "policy_published", "actor_role": "admin", "actor_id": admin.get("id", ""), "actor_name": who, "note": f"{d['draft_title']} v{d['version'] + 1}: {body.note.strip()}", "data": {}})
    return _status(await _need(key))


@admin_policy_router.post("/{key}/discard")
async def discard(key: str, admin: dict = Depends(admin_only)):
    d = await _need(key)
    await C._db().ld_policies.update_one({"key": key}, {"$set": {"draft": d["published"], "draft_title": d["published_title"], "draft_updated_at": None, "draft_by": ""}})
    return _status(await _need(key))


class RestoreIn(BaseModel):
    version: int


@admin_policy_router.post("/{key}/restore")
async def restore(key: str, body: RestoreIn, admin: dict = Depends(admin_only)):
    """Copies an older published version into the draft. Nothing goes live until it is published again."""
    d = await _need(key)
    h = next((x for x in d.get("history", []) if x["version"] == body.version), None)
    if not h:
        raise HTTPException(404, "That version was not found")
    await C._db().ld_policies.update_one({"key": key}, {"$set": {"draft": h["body"], "draft_title": h["title"], "draft_updated_at": iso(now()), "draft_by": admin.get("name", "Admin")}})
    return _status(await _need(key))


class NewPageIn(BaseModel):
    key: str
    title: str = Field(min_length=2, max_length=80)


@admin_policy_router.post("")
async def create_page(body: NewPageIn, admin: dict = Depends(admin_only)):
    key = body.key.strip().lower()
    if not SLUG.match(key):
        raise HTTPException(400, "Use a short address of letters, numbers and dashes, for example cancellation-policy")
    if await C._db().ld_policies.find_one({"key": key}) or key in CORE:
        raise HTTPException(409, "A page with that address already exists")
    d = {"key": key, "core": False, "title": body.title.strip(), "published_title": body.title.strip(), "published": None, "draft": "## 1. About this page\n\nWrite here.\n", "draft_title": body.title.strip(), "version": 0,
         "effective": ist(now()).date().isoformat(), "published_at": None, "published_by": "", "draft_updated_at": iso(now()), "draft_by": admin.get("name", "Admin"), "history": []}
    await C._db().ld_policies.insert_one(dict(d))
    return _status(d)


@admin_policy_router.delete("/{key}")
async def delete_page(key: str, admin: dict = Depends(admin_only)):
    d = await _need(key)
    if d.get("core"):
        raise HTTPException(400, "The Terms, Privacy and Refund pages cannot be deleted")
    await C._db().ld_policies.delete_one({"key": key})
    return {"ok": True}
