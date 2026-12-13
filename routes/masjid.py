"""Pages for the Masjid role (acts as admin of Masjid Al-Noor)."""
from datetime import date, datetime

from fastapi import APIRouter, Depends, Form, Request
from sqlmodel import Session, func, select

import services as sv
from database import get_session
from models import Donation, DonationStatus, Night
from web import flash, go, render, require_role

router = APIRouter(prefix="/masjid")


def masjid_id(request: Request) -> int:
    """The logged-in masjid's id (also checks the role)."""
    require_role(request, "masjid")
    return request.session["masjid_id"]


def own_night(session: Session, mid: int, night_id: int) -> Night:
    night = session.get(Night, night_id)
    if night is None or night.masjid_id != mid:
        raise sv.RuleError("Night not found.")
    return night


# ---------------- Dashboard ----------------
@router.get("")
def dashboard(request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    sv.expire_holds(session)
    pending = session.exec(
        select(func.count()).select_from(Donation).join(Night).where(
            Night.masjid_id == mid, Donation.status == DonationStatus.PENDING)
    ).one()
    nights = [(n, sv.plate_counts(session, n)) for n in sv.upcoming_nights(session, mid)]
    return render(request, "masjid/dashboard.html", masjid=sv.get_masjid(session, mid),
                  pending=pending, nights=nights)


# ---------------- Nights ----------------
@router.get("/nights")
def nights_list(request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    sv.expire_holds(session)
    nights = session.exec(select(Night).where(Night.masjid_id == mid).order_by(Night.date.desc())).all()
    rows = [(n, sv.plate_counts(session, n)) for n in nights]
    return render(request, "masjid/nights.html", rows=rows)


def night_form_page(request: Request, session: Session, mid: int, night: Night | None, form: dict | None = None):
    has_donations = night is not None and session.exec(
        select(Donation).where(Donation.night_id == night.id)).first() is not None
    return render(request, "masjid/night_form.html", night=night, form=form or {},
                  price_locked=has_donations)


@router.get("/nights/new")
def night_new(request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    return night_form_page(request, session, mid, None)


@router.get("/nights/{night_id}/edit")
def night_edit(night_id: int, request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    return night_form_page(request, session, mid, own_night(session, mid, night_id))


@router.post("/nights/save")
def night_save(request: Request, session: Session = Depends(get_session),
               night_id: int | None = Form(None), title: str = Form(""),
               night_date: date = Form(...), dish: str = Form(""), dish_tba: bool = Form(False),
               price: int = Form(...), target: int = Form(...), deadline: str = Form("")):
    mid = masjid_id(request)
    night = own_night(session, mid, night_id) if night_id else None
    try:
        deadline_dt = datetime.fromisoformat(deadline) if deadline else None
        saved = sv.save_night(session, mid, night, title=title, night_date=night_date, dish=dish,
                              dish_tba=dish_tba, price=price, target=target, deadline=deadline_dt)
    except sv.RuleError as e:
        session.rollback()
        flash(request, str(e), "danger")
        form = {"title": title, "night_date": night_date, "dish": dish, "dish_tba": dish_tba,
                "price": price, "target": target, "deadline": deadline}
        return night_form_page(request, session, mid, night, form)
    flash(request, f"{saved.title} saved.")
    return go("/masjid/nights")


@router.post("/nights/{night_id}/status")
def night_status(night_id: int, request: Request, status: str = Form(...),
                 session: Session = Depends(get_session)):
    mid = masjid_id(request)
    try:
        sv.set_night_status(session, own_night(session, mid, night_id), status)
        flash(request, f"Night marked {status}.")
    except sv.RuleError as e:
        flash(request, str(e), "danger")
    return go("/masjid/nights")


# ---------------- Public profile (what donors see) ----------------
@router.get("/profile")
def profile(request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    return render(request, "profile.html", **sv.public_profile(session, sv.get_masjid(session, mid)))


# ---------------- Donations review ----------------
@router.get("/donations")
def donations_review(request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    sv.expire_holds(session)
    pending = session.exec(select(Donation).join(Night).where(
        Night.masjid_id == mid, Donation.status == DonationStatus.PENDING
    ).order_by(Donation.created_at)).all()
    rows = [(d, session.get(Night, d.night_id), sv.donor_label(session, d)) for d in pending]
    recent = session.exec(select(Donation).join(Night).where(
        Night.masjid_id == mid, Donation.status.in_([DonationStatus.VERIFIED, DonationStatus.REJECTED])
    ).order_by(Donation.id.desc()).limit(10)).all()
    recent_rows = [(d, session.get(Night, d.night_id), sv.donor_label(session, d)) for d in recent]
    return render(request, "masjid/donations.html", rows=rows, recent=recent_rows)


def own_donation(session: Session, mid: int, donation_id: int) -> Donation:
    d = session.get(Donation, donation_id)
    if d is None or session.get(Night, d.night_id).masjid_id != mid:
        raise sv.RuleError("Donation not found.")
    return d


@router.post("/donations/{donation_id}/verify")
def donation_verify(donation_id: int, request: Request, session: Session = Depends(get_session),
                    plates: int | None = Form(None)):
    mid = masjid_id(request)
    try:
        sv.verify_donation(session, own_donation(session, mid, donation_id), plates)
        flash(request, "Donation verified. The progress bar is updated.")
    except sv.RuleError as e:
        flash(request, str(e), "danger")
    return go("/masjid/donations")


@router.post("/donations/{donation_id}/reject")
def donation_reject(donation_id: int, request: Request, session: Session = Depends(get_session),
                    reason: str = Form("")):
    mid = masjid_id(request)
    try:
        sv.reject_donation(session, own_donation(session, mid, donation_id), reason)
        flash(request, "Donation rejected. The donor can resubmit once.", "warning")
    except sv.RuleError as e:
        flash(request, str(e), "danger")
    return go("/masjid/donations")
