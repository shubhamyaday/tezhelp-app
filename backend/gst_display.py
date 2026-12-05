"""What customers SEE: every price shown to a customer includes GST.

Everything stored and calculated (service prices, plan prices, discounts, margins, partner pay, finance, revenue) stays EXCLUSIVE of GST.
These helpers only produce the extra `*_incl_gst` display fields next to the ex-GST ones, so no calculation ever reads them back."""
try:
    from backend.core import r2
except ModuleNotFoundError:
    from core import r2


def incl(amount, rate) -> float:
    """An ex-GST amount shown with GST added, rounded to paise."""
    return r2(float(amount or 0) * (1 + float(rate or 0) / 100))


def add_incl(d: dict, *keys: str, rate_key: str = "gst_rate", suffix: str = "_incl_gst") -> dict:
    """Add `<key>_incl_gst` for each listed key that holds a number. Returns d."""
    rate = d.get(rate_key) or 0
    for k in keys:
        if d.get(k) is not None:
            d[k + suffix] = incl(d[k], rate)
    return d
