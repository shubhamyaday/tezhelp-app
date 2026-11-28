# Helper (not a test): download the GST invoice for the iter9 UI TEST order and print its text (needs /tmp/iter9_ui.json from iter9_ui_seed.py)
import io
import json
import sys

import requests

sys.path.insert(0, "/app/backend")
from tests.test_iter6_razorpay_autopay import API  # noqa: E402

s = json.load(open("/tmp/iter9_ui.json"))
H = {"Authorization": f"Bearer {requests.post(f'{API}/auth/login', json={'identifier': 'tester@example.com', 'pin': '1111'}, timeout=20).json()['token']}"}
for pid in (f"o_{s['oid']}", next(p["id"] for p in requests.get(f"{API}/payments", headers=H, timeout=20).json() if p.get("autopay"))):
    url = requests.post(f"{API}/payments/{pid}/invoice-link", headers=H, timeout=20).json()["url"]
    r = requests.get(API[:-4] + url, timeout=30)
    print(pid, r.status_code, r.headers.get("content-type"), r.headers.get("content-disposition"))
    try:
        from pypdf import PdfReader
        print(PdfReader(io.BytesIO(r.content)).pages[0].extract_text())
    except ImportError:
        open(f"/tmp/{pid}.pdf", "wb").write(r.content)
        print("saved", f"/tmp/{pid}.pdf")
