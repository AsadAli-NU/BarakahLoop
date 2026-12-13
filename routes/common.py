"""Pages for everyone: home (role picker), switch role, reset, about."""
from fastapi import APIRouter, Depends, Request
from sqlmodel import Session

from database import get_session
from seed import demo_ids, reset_demo
from web import flash, go, render

router = APIRouter()

# Where each role lands after choosing it
ROLE_HOME = {"masjid": "/masjid", "donor": "/donor", "receiver": "/receiver"}


@router.get("/")
def home(request: Request):
    return render(request, "home.html")


@router.post("/role/{role}")
def pick_role(role: str, request: Request, session: Session = Depends(get_session)):
    if role not in ROLE_HOME:
        return go("/")
    ids = demo_ids(session)
    phone = request.session.get("phone")  # keep the receiver's phone across role switches (demo)
    request.session.clear()
    if phone:
        request.session["phone"] = phone
    request.session["role"] = role
    if role == "masjid":
        request.session["masjid_id"] = ids["masjid_id"]  # admin of Masjid Al-Noor
    elif role == "donor":
        request.session["user_id"] = ids["donor_id"]  # demo donor Omar
    return go(ROLE_HOME[role])


@router.get("/switch")
def switch_role(request: Request):
    request.session.pop("role", None)
    return go("/")


@router.post("/reset")
def reset(request: Request):
    reset_demo()
    request.session.clear()
    flash(request, "Demo data has been reset.")
    return go("/")


@router.get("/about")
def about(request: Request):
    return render(request, "about.html")
