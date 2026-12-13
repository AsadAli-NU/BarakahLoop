"""Approximate currency conversion, ONLY for display ("≈ $1.08").

Donors always pay the masjid in the masjid's own currency; this just helps
people abroad understand the amount. Rates come from a free public service
(open.er-api.com, no key needed) and are cached for 12 hours. If the service
cannot be reached, conversions are simply not shown.
"""
import threading
import time

import httpx

RATES_URL = "https://open.er-api.com/v6/latest/USD"
CACHE_SECONDS = 12 * 3600
RETRY_AFTER_FAIL = 10 * 60

_lock = threading.Lock()
_cache = {"rates": None, "fetched": 0.0, "failed": 0.0}


def get_rates() -> dict | None:
    """{'USD': 1, 'PKR': 277.2, ...} or None if unavailable."""
    with _lock:
        now = time.time()
        if _cache["rates"] and now - _cache["fetched"] < CACHE_SECONDS:
            return _cache["rates"]
        if now - _cache["failed"] < RETRY_AFTER_FAIL:
            return _cache["rates"]  # last good rates (may be None)
        try:
            data = httpx.get(RATES_URL, timeout=3).json()
            if data.get("result") != "success":
                raise ValueError("bad response")
            _cache.update(rates=data["rates"], fetched=now)
        except Exception:
            _cache["failed"] = now
        return _cache["rates"]


def warm_up() -> None:
    """Fetch rates in the background when the app starts, so no page waits for them."""
    threading.Thread(target=get_rates, daemon=True).start()


def convert(amount: float, from_cur: str, to_cur: str) -> float | None:
    if from_cur == to_cur:
        return float(amount)
    rates = get_rates()
    if not rates or from_cur not in rates or to_cur not in rates:
        return None
    return amount / rates[from_cur] * rates[to_cur]
