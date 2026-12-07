"""Exact home location. Text addresses geocode badly in Indian apartment complexes (a flat number or a repeated society name sends Google Maps to
the wrong gate or tower), so a home can carry the customer's own Google Maps pin. A partner's Navigate button uses the pin when there is one."""
import re
from urllib.parse import parse_qs, unquote, urlparse

SHORT_HOSTS = {"maps.app.goo.gl", "goo.gl"}
_NUM = r"(-?\d{1,3}\.\d{3,})"
_PIN_PATTERNS = (re.compile(rf"!3d{_NUM}!4d{_NUM}"), re.compile(rf"@{_NUM},{_NUM}"))        # the dropped pin first, then the map centre
_PAIR = re.compile(rf"^\s*{_NUM}\s*,\s*{_NUM}\s*$")


def clean_map_link(value: str) -> str:
    """'' or a safe Google Maps link. The partner opens this link, so only Google Maps hosts are accepted. Raises ValueError with a message for the customer."""
    s = (value or "").strip()
    if not s:
        return ""
    if len(s) > 500 or re.search(r"\s", s):
        raise ValueError("That doesn't look like a Google Maps link. Open Google Maps, tap Share and paste the link.")
    u = urlparse(s)
    host = (u.hostname or "").lower()
    ok = u.scheme == "https" and (host in SHORT_HOSTS or host.startswith("maps.google.") or
                                  (host.endswith(("google.com", "google.co.in")) and u.path.startswith("/maps")))
    if not ok:
        raise ValueError("That doesn't look like a Google Maps link. Open Google Maps, tap Share and paste the link.")
    return s


def _valid(lat: float, lng: float) -> bool:
    return -90 <= lat <= 90 and -180 <= lng <= 180 and not (lat == 0 and lng == 0)


def parse_pin(url: str):
    """(lat, lng) read from a full Google Maps link, or None (short links hide it; they still work as a link)."""
    if not url:
        return None
    text = unquote(url)
    for rx in _PIN_PATTERNS:
        m = rx.search(text)
        if m and _valid(float(m[1]), float(m[2])):
            return float(m[1]), float(m[2])
    q = parse_qs(urlparse(text).query)
    for key in ("destination", "q", "ll", "query", "center"):
        for v in q.get(key, []):
            m = _PAIR.match(v)
            if m and _valid(float(m[1]), float(m[2])):
                return float(m[1]), float(m[2])
    return None


def with_pin(data: dict) -> dict:
    """Return data with lat/lng worked out from its map_link (None when there is no readable pin)."""
    pin = parse_pin(data.get("map_link") or "")
    return {**data, "lat": pin[0] if pin else None, "lng": pin[1] if pin else None}
