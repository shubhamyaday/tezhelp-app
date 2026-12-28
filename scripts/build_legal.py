"""Regenerates legal/*.html (the pages search engines and no-JavaScript visitors see) from backend/policy_defaults/*.md.
Each page also asks the API for the version the admin last published and swaps it in, so admin edits go live without a rebuild.
Run:  python3 scripts/build_legal.py   (after changing a default in backend/policy_defaults)"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
for k, v in {"MONGO_URL": "mongodb://x", "DB_NAME": "x", "JWT_SECRET": "x" * 40, "PRIMARY_ADMIN_MOBILE": "9999999999", "PRIMARY_ADMIN_PIN": "1234"}.items():
    os.environ.setdefault(k, v)
import ld_policies as PL  # noqa: E402

LIVE = ('<script>fetch("https://api.tezhelp.com/api/laundry/policies/%s").then(function(r){return r.ok?r.json():null}).then(function(d){'
        'if(d){document.getElementById("policy").innerHTML=d.html;document.title=d.title+" | TezHelp"}}).catch(function(){})</script>')
nav = [(t, f"/{k}.html") for k, (t, _) in PL.CORE.items()]
for key, (title, eff) in PL.CORE.items():
    html = PL.page(title, PL.block(title, PL.fill(PL.default_body(key), PL.C.DEFAULT_CONFIG), eff), nav).replace("</body>", LIVE % key + "</body>")
    open(os.path.join(ROOT, "legal", f"{key}.html"), "w", encoding="utf-8").write(html)
    print("wrote legal/%s.html" % key)
