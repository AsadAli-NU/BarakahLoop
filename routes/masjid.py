"""Pages for the Masjid role (acts as admin of Masjid Al-Noor)."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Form, Request
from sqlmodel import Session, func, select

import services as sv
from database import get_session
from models import ActivityLog, Donation, DonationStatus, LeftoverPost, Night, NightStatus, Reservation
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
    sv.expire_reservations(session)
    posts = [(p, sv.serving_counts(session, p)) for p in live_posts(session, mid)]
    return render(request, "masjid/dashboard.html", masjid=sv.get_masjid(session, mid),
                  pending=pending, nights=nights, live_posts=posts)


# ---------------- Nights ----------------
@router.get("/nights")
def nights_list(request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    sv.expire_holds(session)
    nights = session.exec(select(Night).where(Night.masjid_id == mid).order_by(Night.date.desc())).all()
    rows = [(n, sv.plate_counts(session, n)) for n in nights]
    return render(request, "masjid/nights.html", rows=rows, masjid=sv.get_masjid(session, mid))


def night_form_page(request: Request, session: Session, mid: int, night: Night | None, form: dict | None = None):
    has_donations = night is not None and session.exec(
        select(Donation).where(Donation.night_id == night.id)).first() is not None
    return render(request, "masjid/night_form.html", night=night, form=form or {},
                  price_locked=has_donations, suggested=sv.suggested_plates(session, mid))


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
    return render(request, "masjid/donations.html", rows=rows, recent=recent_rows, masjid=sv.get_masjid(session, mid))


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


# ---------------- Leftovers (RizqRelay) ----------------
def live_posts(session: Session, mid: int) -> list[LeftoverPost]:
    posts = session.exec(select(LeftoverPost).join(Night).where(Night.masjid_id == mid)).all()
    return [p for p in posts if sv.post_is_live(session, p)]


@router.get("/leftovers")
def leftovers(request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    sv.expire_reservations(session)
    posts = session.exec(select(LeftoverPost).join(Night).where(Night.masjid_id == mid)
                         .order_by(LeftoverPost.collect_by.desc())).all()
    rows = []
    for p in posts:
        res = session.exec(select(Reservation).where(Reservation.post_id == p.id)
                           .order_by(Reservation.id.desc())).all()
        rows.append({"post": p, "c": sv.serving_counts(session, p), "live": sv.post_is_live(session, p),
                     "can_reserve": sv.can_reserve(p), "reservations": res})
    nights = session.exec(select(Night).where(Night.masjid_id == mid, Night.status != NightStatus.CANCELLED)
                          .order_by(Night.date.desc())).all()
    t = sv.now()
    defaults = {"cooked": t, "reserve_by": t + timedelta(hours=1), "collect_by": t + timedelta(hours=2)}
    return render(request, "masjid/leftovers.html", rows=rows, nights=nights, defaults=defaults)


@router.post("/leftovers")
def leftovers_post(request: Request, session: Session = Depends(get_session),
                   night_id: int = Form(...), dish: str = Form(""), total_servings: int = Form(...),
                   cooked_time: datetime = Form(...), pickup_place: str = Form(""),
                   reserve_by: datetime = Form(...), collect_by: datetime = Form(...)):
    mid = masjid_id(request)
    try:
        sv.create_post(session, mid, night_id=night_id, dish=dish, total_servings=total_servings,
                       cooked_time=cooked_time, pickup_place=pickup_place,
                       reserve_by=reserve_by, collect_by=collect_by)
        flash(request, "Leftovers posted. Receivers nearby can reserve now.")
    except sv.RuleError as e:
        flash(request, str(e), "danger")
    return go("/masjid/leftovers")


@router.post("/leftovers/collect")
def leftovers_collect(request: Request, session: Session = Depends(get_session), code: str = Form("")):
    mid = masjid_id(request)
    try:
        r = sv.collect(session, mid, code)
        flash(request, f"{r.code} collected: {r.servings} serving(s). Bismillah!")
    except sv.RuleError as e:
        flash(request, str(e), "danger")
    return go("/masjid/leftovers")


@router.post("/reservations/{rid}/extend")
def reservation_extend(rid: int, request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    r = session.get(Reservation, rid)
    try:
        if r is None or sv.post_masjid_id(session, session.get(LeftoverPost, r.post_id)) != mid:
            raise sv.RuleError("Reservation not found.")
        sv.give_extra_time(session, mid, r)
        flash(request, f"{r.code} has 10 extra minutes.")
    except sv.RuleError as e:
        flash(request, str(e), "danger")
    return go("/masjid/leftovers")


# ---------------- Night report ----------------
@router.get("/nights/{night_id}/report")
def report_form(night_id: int, request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    night = own_night(session, mid, night_id)
    return render(request, "masjid/report.html", night=night,
                  app_collected=sv.collected_via_app(session, night.id))


@router.post("/nights/{night_id}/report")
def report_save(night_id: int, request: Request, session: Session = Depends(get_session),
                cooked: int = Form(0), served: int = Form(0), collected: int = Form(0),
                given_out: int = Form(0), discarded: int = Form(0)):
    mid = masjid_id(request)
    night = own_night(session, mid, night_id)
    try:
        sv.save_report(session, night, cooked=cooked, served=served, collected=collected,
                       given_out=given_out, discarded=discarded)
        flash(request, f"Report for {night.title} saved.")
    except sv.RuleError as e:
        flash(request, str(e), "danger")
        return go(f"/masjid/nights/{night_id}/report")
    return go("/masjid/nights")


# ---------------- Activity log ----------------
@router.get("/log")
def activity_log(request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    items = session.exec(select(ActivityLog).where(ActivityLog.masjid_id == mid)
                         .order_by(ActivityLog.id.desc()).limit(200)).all()
    return render(request, "masjid/log.html", items=items)


# ---------------- Settings: location, currency, payment details ----------------
@router.get("/settings")
def settings_page(request: Request, session: Session = Depends(get_session)):
    mid = masjid_id(request)
    return render(request, "masjid/settings.html", masjid=sv.get_masjid(session, mid),
                  currency_locked=sv.masjid_has_donations(session, mid))


@router.post("/settings")
def settings_save(request: Request, session: Session = Depends(get_session),
                  address: str = Form(""), city: str = Form(""), country: str = Form("PK"),
                  currency: str = Form("PKR"), lat: str = Form(""), lon: str = Form(""),
                  account_title: str = Form(""), bank_name: str = Form(""), iban: str = Form(""),
                  swift: str = Form(""), local_wallets: str = Form("")):
    mid = masjid_id(request)
    masjid = sv.get_masjid(session, mid)
    try:
        try:
            lat_v = float(lat) if lat.strip() else None
            lon_v = float(lon) if lon.strip() else None
        except ValueError:
            raise sv.RuleError("Latitude and longitude must be numbers, e.g. 33.69 and 73.03.")
        sv.update_masjid_settings(session, masjid, address=address, city=city, country=country,
                                  currency=currency, lat=lat_v, lon=lon_v, account_title=account_title,
                                  bank_name=bank_name, iban=iban, swift=swift, local_wallets=local_wallets)
        flash(request, "Settings saved.")
    except sv.RuleError as e:
        session.rollback()
        flash(request, str(e), "danger")
    return go("/masjid/settings")
