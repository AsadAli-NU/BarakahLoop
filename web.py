"""Small helpers shared by all routes: templates, flash messages, roles."""
from pathlib import Path

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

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


def fmt_rs(value):
    """Rs 6,000"""
    return f"Rs {value:,}" if value is not None else ""


templates.env.filters["dt"] = fmt_dt
templates.env.filters["d"] = fmt_date
templates.env.filters["rs"] = fmt_rs


# ---------- Flash messages (shown once on the next page) ----------
def flash(request: Request, message: str, kind: str = "success") -> None:
    """kind is a Bootstrap colour: success, danger, warning, info."""
    request.session.setdefault("flash", []).append({"msg": message, "kind": kind})


def render(request: Request, name: str, **context):
    context["role"] = request.session.get("role")
    context["flashes"] = request.session.pop("flash", [])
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
