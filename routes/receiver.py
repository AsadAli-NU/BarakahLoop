"""Pages for the Receiver role. Only a phone number is asked, when reserving."""
from fastapi import APIRouter, Depends, Form, Request
from sqlmodel import Session, select

import services as sv
from database import get_session
from models import LeftoverPost, Masjid, Night, Reservation
from web import flash, go, render, require_role

router = APIRouter(prefix="/receiver")


def receiver(request: Request) -> str:
    """Checks the role and returns the remembered phone ('' if none yet)."""
    require_role(request, "receiver")
    return request.session.get("phone", "")


def post_info(session: Session, post: LeftoverPost) -> dict:
    night = session.get(Night, post.night_id)
    return {"post": post, "masjid": session.get(Masjid, night.masjid_id),
            "c": sv.serving_counts(session, post), "can_reserve": sv.can_reserve(post)}


# ---------------- Leftover feed ----------------
@router.get("")
def feed(request: Request, session: Session = Depends(get_session)):
    receiver(request)
    sv.expire_reservations(session)
    posts = session.exec(select(LeftoverPost).order_by(LeftoverPost.collect_by)).all()
    live = [post_info(session, p) for p in posts if sv.post_is_live(session, p)]
    return render(request, "receiver/feed.html", posts=live)


# ---------------- Reserve ----------------
@router.get("/post/{post_id}")
def reserve_form(post_id: int, request: Request, session: Session = Depends(get_session)):
    phone = receiver(request)
    sv.expire_reservations(session)
    post = session.get(LeftoverPost, post_id)
    if post is None or not sv.post_is_live(session, post):
        flash(request, "This food is no longer available.", "warning")
        return go("/receiver")
    return render(request, "receiver/reserve.html", **post_info(session, post), phone=phone,
                  is_group=bool(phone) and sv.is_approved_group(session, sv.clean_phone(phone)))


@router.post("/post/{post_id}")
def reserve_submit(post_id: int, request: Request, session: Session = Depends(get_session),
                   phone: str = Form(...), servings: int = Form(...)):
    receiver(request)
    try:
        r = sv.reserve(session, post_id, phone, servings)
    except sv.RuleError as e:
        flash(request, str(e), "danger")
        return go(f"/receiver/post/{post_id}")
    request.session["phone"] = phone  # remembered for next time
    flash(request, "Reserved! Show this code at the masjid.")
    return go(f"/receiver/reservation/{r.id}")


# ---------------- My reservations ----------------
def my_reservations_query(phone: str):
    return select(Reservation).where(Reservation.phone == sv.clean_phone(phone)).order_by(Reservation.id.desc())


@router.get("/reservations")
def my_reservations(request: Request, session: Session = Depends(get_session)):
    phone = receiver(request)
    sv.expire_reservations(session)
    rows = []
    if phone:
        for r in session.exec(my_reservations_query(phone)).all():
            rows.append((r, post_info(session, session.get(LeftoverPost, r.post_id))))
    return render(request, "receiver/reservations.html", rows=rows, phone=phone)


@router.get("/reservation/{rid}")
def reservation_page(rid: int, request: Request, session: Session = Depends(get_session)):
    phone = receiver(request)
    sv.expire_reservations(session)
    r = session.get(Reservation, rid)
    if r is None or r.phone != sv.clean_phone(phone):
        flash(request, "Reservation not found.", "warning")
        return go("/receiver/reservations")
    return render(request, "receiver/reservation.html", r=r, can_rate=sv.can_rate_reservation(session, r),
                  **post_info(session, session.get(LeftoverPost, r.post_id)))


@router.post("/reservation/{rid}/rate")
def rate(rid: int, request: Request, session: Session = Depends(get_session),
         stars: int = Form(...), comment: str = Form("")):
    phone = receiver(request)
    r = session.get(Reservation, rid)
    try:
        if r is None or r.phone != sv.clean_phone(phone):
            raise sv.RuleError("Reservation not found.")
        sv.rate_reservation(session, r, stars, comment)
        flash(request, "Thank you for your feedback!")
    except sv.RuleError as e:
        flash(request, str(e), "danger")
    return go(f"/receiver/reservation/{rid}")
