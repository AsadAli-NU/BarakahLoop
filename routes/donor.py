"""Pages for the Donor role (acts as demo donor Omar)."""
from fastapi import APIRouter, Depends, Request
from sqlmodel import Session, select

import services as sv
from database import get_session
from models import Masjid, Night
from web import go, render, require_role

router = APIRouter(prefix="/donor")


def donor_id(request: Request) -> int:
    """The logged-in donor's user id (also checks the role)."""
    require_role(request, "donor")
    return request.session["user_id"]


# ---------------- Browse masjids ----------------
@router.get("")
def browse(request: Request, session: Session = Depends(get_session)):
    donor_id(request)
    cards = [sv.masjid_card(session, m) for m in session.exec(
        select(Masjid).where(Masjid.approved == True)).all()]  # noqa: E712
    return render(request, "donor/masjids.html", cards=cards)


@router.get("/masjid/{mid}")
def masjid_profile(mid: int, request: Request, session: Session = Depends(get_session)):
    donor_id(request)
    masjid = session.get(Masjid, mid)
    if masjid is None:
        return go("/donor")
    sv.expire_holds(session)
    nights = [(n, sv.plate_counts(session, n)) for n in sv.upcoming_nights(session, mid)]
    return render(request, "profile.html", **sv.public_profile(session, masjid), nights=nights)


# ---------------- Night detail with progress bar ----------------
@router.get("/night/{night_id}")
def night_detail(night_id: int, request: Request, session: Session = Depends(get_session)):
    donor_id(request)
    night = session.get(Night, night_id)
    if night is None:
        return go("/donor")
    sv.expire_holds(session)
    return render(request, "donor/night.html", night=night, masjid=session.get(Masjid, night.masjid_id),
                  c=sv.plate_counts(session, night), open_for_donations=sv.accepts_donations(night))
