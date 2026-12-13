"""Pages for the Donor role (acts as demo donor Omar)."""
import uuid

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from sqlmodel import Session, select

import services as sv
from database import get_session
from models import Donation, DonationStatus, Masjid, Night, Notification
from seed import SAMPLE_RECEIPT
import fx
from web import BASE_DIR, flash, go, render, require_role, view_currency, visitor_country

UPLOAD_DIR = BASE_DIR / "static" / "uploads"
ALLOWED_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif"}
MAX_UPLOAD = 5 * 1024 * 1024  # 5 MB

router = APIRouter(prefix="/donor")


def donor_id(request: Request) -> int:
    """The logged-in donor's user id (also checks the role)."""
    require_role(request, "donor")
    return request.session["user_id"]


# ---------------- Browse masjids ----------------
@router.get("")
def browse(request: Request, session: Session = Depends(get_session), country: str = "all"):
    donor_id(request)
    q = select(Masjid).where(Masjid.approved == True)  # noqa: E712
    if country != "all":
        q = q.where(Masjid.country == country)
    masjids = sv.own_country_first(session.exec(q).all(), lambda m: m.country, visitor_country(request))
    return render(request, "donor/masjids.html", cards=[sv.masjid_card(session, m) for m in masjids],
                  filter_country=country, filter_options=sv.countries_with_masjids(session))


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


# ---------------- Sponsor flow ----------------
@router.get("/night/{night_id}/sponsor")
def sponsor_form(night_id: int, request: Request, session: Session = Depends(get_session)):
    donor_id(request)
    night = session.get(Night, night_id)
    if night is None:
        return go("/donor")
    sv.expire_holds(session)
    masjid = session.get(Masjid, night.masjid_id)
    target = view_currency(request)
    rate = fx.convert(1, masjid.currency, target) if target != masjid.currency else None
    return render(request, "donor/sponsor.html", night=night, masjid=masjid,
                  c=sv.plate_counts(session, night), rate_to_view=rate)


@router.post("/night/{night_id}/sponsor")
def sponsor_submit(night_id: int, request: Request, session: Session = Depends(get_session),
                   plates: int = Form(...), dedication: str = Form(""), hide_name: bool = Form(False)):
    uid = donor_id(request)
    night = session.get(Night, night_id)
    try:
        d = sv.hold_plates(session, night, uid, plates, dedication, hide_name)
    except sv.RuleError as e:
        flash(request, str(e), "danger")
        return go(f"/donor/night/{night_id}/sponsor")
    flash(request, f"{plates} plate(s) held for you for 2 hours. Please pay the masjid and upload proof.")
    return go(f"/donor/donation/{d.id}/pay")


def own_donation(session: Session, uid: int, donation_id: int) -> Donation:
    d = session.get(Donation, donation_id)
    if d is None or d.donor_id != uid:
        raise sv.RuleError("Donation not found.")
    return d


@router.get("/donation/{donation_id}/pay")
def pay_page(donation_id: int, request: Request, session: Session = Depends(get_session)):
    uid = donor_id(request)
    sv.expire_holds(session)
    d = own_donation(session, uid, donation_id)
    night = session.get(Night, d.night_id)
    return render(request, "donor/pay.html", d=d, night=night, masjid=session.get(Masjid, night.masjid_id))


@router.get("/donation/{donation_id}/receipt")
def receipt_page(donation_id: int, request: Request, session: Session = Depends(get_session)):
    uid = donor_id(request)
    sv.expire_holds(session)
    d = own_donation(session, uid, donation_id)
    night = session.get(Night, d.night_id)
    return render(request, "donor/receipt.html", d=d, night=night, masjid=session.get(Masjid, night.masjid_id))


async def save_upload(file: UploadFile) -> str:
    """Save an uploaded receipt image under static/uploads and return its URL."""
    ext = ALLOWED_TYPES.get(file.content_type or "")
    if ext is None:
        raise sv.RuleError("Please upload a PNG, JPG, WEBP or GIF image.")
    data = await file.read()
    if len(data) > MAX_UPLOAD:
        raise sv.RuleError("The image is too large (max 5 MB).")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"
    (UPLOAD_DIR / name).write_bytes(data)
    return f"/static/uploads/{name}"


@router.post("/donation/{donation_id}/receipt")
async def receipt_submit(donation_id: int, request: Request, session: Session = Depends(get_session),
                         transaction_id: str = Form(""), use_sample: bool = Form(False),
                         receipt: UploadFile | None = File(None)):
    uid = donor_id(request)
    d = own_donation(session, uid, donation_id)
    try:
        if use_sample:
            path = SAMPLE_RECEIPT
        elif receipt is not None and receipt.filename:
            path = await save_upload(receipt)
        else:
            path = ""
        sv.submit_proof(session, d, path, transaction_id)
    except sv.RuleError as e:
        session.rollback()
        flash(request, str(e), "danger")
        return go(f"/donor/donation/{donation_id}/receipt")
    flash(request, "Thank you! The masjid will check its account and verify your donation.")
    return go("/donor/donations")


# ---------------- My donations and notifications ----------------
@router.get("/donations")
def my_donations(request: Request, session: Session = Depends(get_session)):
    uid = donor_id(request)
    sv.expire_holds(session)
    donations = session.exec(select(Donation).where(Donation.donor_id == uid)
                             .order_by(Donation.created_at.desc())).all()
    rows = []
    for d in donations:
        night = session.get(Night, d.night_id)
        rows.append((d, night, session.get(Masjid, night.masjid_id), sv.can_rate_donation(session, d)))
    return render(request, "donor/donations.html", rows=rows, now=sv.now())


@router.post("/donation/{donation_id}/rate")
def rate(donation_id: int, request: Request, session: Session = Depends(get_session),
         stars: int = Form(...), comment: str = Form("")):
    uid = donor_id(request)
    try:
        sv.rate_donation(session, own_donation(session, uid, donation_id), stars, comment)
        flash(request, "Thank you for your feedback!")
    except sv.RuleError as e:
        flash(request, str(e), "danger")
    return go("/donor/donations")


@router.get("/notifications")
def notifications(request: Request, session: Session = Depends(get_session)):
    uid = donor_id(request)
    items = session.exec(select(Notification).where(Notification.user_id == uid)
                         .order_by(Notification.created_at.desc())).all()
    return render(request, "donor/notifications.html", items=items)
