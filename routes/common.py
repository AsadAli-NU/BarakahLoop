"""Pages for everyone: home (role picker), sign in, preferences, switch role, reset, about."""
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse
from sqlmodel import Session

import services as sv
from countries import COUNTRIES, CURRENCIES, DEFAULT_COUNTRY, country_from_timezone, currency_for
from database import get_session
from seed import demo_ids, reset_demo
from web import flash, go, render

router = APIRouter()

# Where each role lands after choosing it
ROLE_HOME = {"masjid": "/masjid", "donor": "/donor", "receiver": "/receiver"}
KEEP = ("phone", "me", "country", "view_currency")  # kept when switching roles


def back(request: Request) -> str:
    """Return to the page the form came from (only inside this site)."""
    ref = request.headers.get("referer") or "/"
    host = request.headers.get("host", "")
    return ref if ref.startswith("/") or f"//{host}/" in ref else "/"


@router.get("/")
def home(request: Request):
    return render(request, "home.html")


@router.post("/role/{role}")
def pick_role(role: str, request: Request, session: Session = Depends(get_session)):
    if role not in ROLE_HOME:
        return go("/")
    ids = demo_ids(session)
    kept = {k: request.session[k] for k in KEEP if k in request.session}
    request.session.clear()
    request.session.update(kept)
    request.session["role"] = role
    me = kept.get("me")
    if role == "masjid":
        request.session["masjid_id"] = ids["masjid_id"]  # admin of Masjid Al-Noor (demo)
    elif role == "donor":
        # Signed in: donate as yourself. Otherwise: the demo donor Omar.
        request.session["user_id"] = sv.donor_for(session, me).id if me else ids["donor_id"]
    elif role == "receiver" and me:
        request.session["phone"] = me["phone"]
    return go(ROLE_HOME[role])


@router.get("/switch")
def switch_role(request: Request):
    request.session.pop("role", None)
    return go("/")


# ---------------- Optional sign-in (no password) ----------------
@router.post("/signin")
def signin(request: Request, session: Session = Depends(get_session),
           name: str = Form(""), phone: str = Form(""), country: str = Form("PK")):
    try:
        me = sv.sign_in(session, name, phone, country)
    except sv.RuleError as e:
        flash(request, str(e), "danger")
        return go(back(request))
    request.session["me"] = me
    request.session["country"] = me["country"]
    request.session.setdefault("view_currency", currency_for(me["country"]))
    request.session["phone"] = me["phone"]
    if request.session.get("role") == "donor":
        request.session["user_id"] = sv.donor_for(session, me).id
    flash(request, f"Assalamu alaikum, {me['name']}! You are signed in.")
    return go(back(request))


@router.post("/signout")
def signout(request: Request, session: Session = Depends(get_session)):
    request.session.pop("me", None)
    request.session.pop("phone", None)
    if request.session.get("role") == "donor":
        request.session["user_id"] = demo_ids(session)["donor_id"]
    flash(request, "Signed out. You can keep using the demo.", "info")
    return go(back(request))


# ---------------- Preferences: country and display currency ----------------
@router.post("/prefs")
def prefs(request: Request, country: str = Form(""), currency: str = Form("")):
    if country in COUNTRIES:
        request.session["country"] = country
    if currency in CURRENCIES:
        request.session["view_currency"] = currency
    return go(back(request))


@router.post("/prefs/detect")
async def prefs_detect(request: Request):
    """Called once by the browser with its time zone, to guess the visitor's country."""
    data = await request.json()
    code = country_from_timezone(str(data.get("tz", ""))) or DEFAULT_COUNTRY
    if "country" not in request.session:  # never overrides a choice the visitor made
        request.session["country"] = code
        request.session.setdefault("view_currency", currency_for(code))
    return JSONResponse({"country": request.session.get("country")})


@router.post("/reset")
def reset(request: Request):
    reset_demo()
    kept = {k: request.session[k] for k in ("country", "view_currency") if k in request.session}
    request.session.clear()
    request.session.update(kept)
    flash(request, "Demo data has been reset.")
    return go("/")


@router.get("/about")
def about(request: Request):
    return render(request, "about.html")
