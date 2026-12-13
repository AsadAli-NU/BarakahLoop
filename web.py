"""Small helpers shared by all routes: templates, flash messages, roles."""
from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

templates = Jinja2Templates(directory="templates")


# ---------- Formatting helpers used inside templates ----------
def fmt_dt(value):
    """12 Dec, 6:45 PM"""
    return value.strftime("%d %b, %I:%M %p").replace(" 0", " ") if value else ""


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
    return templates.TemplateResponse(request, name, context)


def go(url: str) -> RedirectResponse:
    """Redirect after a form POST (303 = 'see other', turns POST into GET)."""
    return RedirectResponse(url, status_code=303)


# ---------- Roles ----------
class WrongRole(Exception):
    """Raised when a page is opened with the wrong role; main.py sends the user home."""


def require_role(request: Request, role: str) -> None:
    if request.session.get("role") != role:
        raise WrongRole()
