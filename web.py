"""Small helpers shared by all routes: templates, flash messages, roles."""
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

import fx
from countries import COUNTRIES, CURRENCIES, DEFAULT_COUNTRY, country_name, currency_for, dial_code, format_iban, money

BASE_DIR = Path(__file__).resolve().parent  # folders work from any working directory
templates = Jinja2Templates(directory=BASE_DIR / "templates")


# ---------- Formatting helpers used inside templates ----------
def fmt_dt(value):
    """12 Dec, 6:45 PM"""
    if not value:
        return ""
    return f"{value.day} {value:%b}, {value.hour % 12 or 12}:{value:%M %p}"


def fmt_date(value):
    """Sun 13 Dec 2026"""
    return value.strftime("%a %d %b %Y") if value else ""


PKT = ZoneInfo("Asia/Karachi")


def fmt_local(value, masjid):
    """A stored (Pakistan) time shown in the masjid's own local time: '13 Dec, 6:45 PM London time'."""
    if not value:
        return ""
    local = value.replace(tzinfo=PKT).astimezone(ZoneInfo(masjid.timezone))
    return f"{fmt_dt(local)} {masjid.city or 'local'} time"


templates.env.filters["dt"] = fmt_dt
templates.env.filters["d"] = fmt_date
templates.env.filters["local"] = fmt_local
templates.env.filters["money"] = money  # {{ amount|money(masjid.currency) }}
templates.env.filters["iban"] = format_iban
templates.env.globals["country_name"] = country_name


# ---------- Visitor preferences: country (phone code) and display currency ----------
def visitor_country(request: Request) -> str:
    return request.session.get("country", DEFAULT_COUNTRY)


def view_currency(request: Request) -> str:
    return request.session.get("view_currency") or currency_for(visitor_country(request))


def approx_maker(request: Request):
    """approx(300, 'PKR') -> '≈ $1.08' in the visitor's currency, or '' if same currency / no rates."""
    target = view_currency(request)

    def approx(amount, currency):
        if amount is None or currency == target:
            return ""
        value = fx.convert(amount, currency, target)
        return money(round(value, 2), target, approx=True) if value is not None else ""
    return approx


# ---------- Flash messages (shown once on the next page) ----------
def flash(request: Request, message: str, kind: str = "success") -> None:
    """kind is a Bootstrap colour: success, danger, warning, info."""
    request.session.setdefault("flash", []).append({"msg": message, "kind": kind})


def render(request: Request, name: str, **context):
    context["role"] = request.session.get("role")
    context["flashes"] = request.session.pop("flash", [])
    context["me"] = request.session.get("me")  # optional sign-in: {"name", "phone", "country"}
    context["country"] = visitor_country(request)
    context["session_has_country"] = "country" in request.session
    context["dial"] = dial_code(visitor_country(request))
    context["view_currency"] = view_currency(request)
    context["approx"] = approx_maker(request)
    context["countries"] = COUNTRIES
    context["currencies"] = CURRENCIES
    status_code = context.get("status_code", 200)
    return templates.TemplateResponse(request, name, context, status_code=status_code)


def go(url: str) -> RedirectResponse:
    """Redirect after a form POST (303 = 'see other', turns POST into GET)."""
    return RedirectResponse(url, status_code=303)


# ---------- Roles ----------
class WrongRole(Exception):
    """Raised when a page is opened with the wrong role; main.py sends the user home."""


def require_role(request: Request, role: str) -> None:
    if request.session.get("role") != role:
        raise WrongRole()
