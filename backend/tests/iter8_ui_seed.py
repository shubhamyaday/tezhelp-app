# Helper: create a TEST_ service with an uploaded poster for UI testing (prints id/url). Usage: python iter8_ui_seed.py [cleanup <sid>]
import io, sys, requests
from dotenv import dotenv_values
from PIL import Image, ImageDraw

API = dotenv_values("/app/frontend/.env")["EXPO_PUBLIC_BACKEND_URL"].rstrip("/") + "/api"
tok = requests.post(f"{API}/auth/login", json={"identifier": "9028489568", "pin": "3070"}, timeout=20).json()["token"]
H = {"Authorization": f"Bearer {tok}"}
if len(sys.argv) > 2 and sys.argv[1] == "cleanup":
    print(requests.delete(f"{API}/admin/catalog/services/{sys.argv[2]}", headers=H, timeout=20).status_code)
    sys.exit()
img = Image.new("RGB", (1920, 1080), (220, 80, 40))
ImageDraw.Draw(img).rectangle([400, 200, 1500, 880], fill=(20, 90, 200))
b = io.BytesIO(); img.save(b, "PNG")
up = requests.post(f"{API}/admin/uploads", headers=H, files={"file": ("TEST_ui.png", b.getvalue(), "image/png")}, timeout=120).json()
s = requests.post(f"{API}/admin/catalog/services", headers=H, json={"name": "TEST_PosterSvc", "price": 149, "image_url": up["url"], "one_time_enabled": True, "sort": 0}, timeout=20).json()
print(s["id"], up["url"], up["id"])
