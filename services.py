"""Business rules for BarakahLoop.

Every rule from the brief lives here, so the routes stay thin and the
rules are easy to test with pytest.
"""
import math
import secrets
from fractions import Fraction
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlmodel import Session, func, select, text

from countries import normalize_phone
from models import (
    ActivityLog, ApprovedGroup, Donation, DonationStatus, Feedback, LeftoverPost,
    Masjid, Night, NightStatus, Notification, Reservation, ReservationStatus, User,
)

PKT = ZoneInfo("Asia/Karachi")


def now() -> datetime:
    """Current Pakistan time, without tzinfo (that is how we store it)."""
    return datetime.now(PKT).replace(tzinfo=None, microsecond=0)


# ---------------- Activity log ----------------
def log(session: Session, masjid_id: int, action: str, detail: str = "") -> None:
    """Record a masjid action (verify, reject, post, collect, edit...)."""
    session.add(ActivityLog(masjid_id=masjid_id, action=action, detail=detail, created_at=now()))


# ---------------- Masjid helpers ----------------
def served_nights_count(session: Session, masjid_id: int) -> int:
    return session.exec(
        select(func.count()).select_from(Night).where(
            Night.masjid_id == masjid_id, Night.status == NightStatus.SERVED
        )
    ).one()


def get_masjid(session: Session, masjid_id: int) -> Masjid | None:
    return session.get(Masjid, masjid_id)


class RuleError(Exception):
    """A business rule was broken. The message is shown to the user as is."""


# ---------------- Lazy expiry (no background timers) ----------------
def expire_holds(session: Session) -> None:
    """Held donations without proof after 2 hours become Expired (plates reopen)."""
    t = now()
    for d in session.exec(select(Donation).where(
        Donation.status == DonationStatus.HELD, Donation.held_until <= t
    )).all():
        d.status = DonationStatus.EXPIRED
        session.add(d)
    session.commit()


# ---------------- Plate counts for a night ----------------
def plate_counts(session: Session, night: Night) -> dict:
    """verified, pending, held and open plates for the progress bar.

    open_plates = target - verified - pending - active Held plates
    """
    donations = session.exec(select(Donation).where(Donation.night_id == night.id)).all()
    t = now()
    verified = sum(d.plates_verified or 0 for d in donations if d.status == DonationStatus.VERIFIED)
    pending = sum(d.plates_requested for d in donations if d.status == DonationStatus.PENDING)
    held = sum(d.plates_requested for d in donations
               if d.status == DonationStatus.HELD and d.held_until and d.held_until > t)
    open_plates = max(night.target - verified - pending - held, 0)

    def pct(n):  # share of the target, for the bar widths
        return round(100 * n / night.target, 1) if night.target else 0

    return {
        "verified": verified, "pending": pending, "held": held, "open": open_plates,
        "target": night.target,
        "verified_pct": pct(verified), "pending_pct": pct(pending + held),
    }


def accepts_donations(night: Night) -> bool:
    """A night takes new donations only while Open and before its deadline."""
    return night.status == NightStatus.OPEN and now() < night.deadline


# ---------------- Notifications ----------------
def notify(session: Session, user_id: int, message: str) -> None:
    session.add(Notification(user_id=user_id, message=message, created_at=now()))


def donor_ids_for_night(session: Session, night_id: int) -> set[int]:
    return {d.donor_id for d in session.exec(select(Donation).where(Donation.night_id == night_id)).all()}


# ---------------- Masjid: create and edit nights ----------------
def default_deadline(night_date: date) -> datetime:
    """Default donation deadline: 10:00 a.m. on the night's date."""
    return datetime.combine(night_date, time(10, 0))


def save_night(session: Session, masjid_id: int, night: Night | None, *, title: str,
               night_date: date, dish: str, dish_tba: bool, price: int, target: int,
               deadline: datetime | None) -> Night:
    """Create a new night (night=None) or edit an existing one, applying the rules."""
    if price <= 0 or target <= 0:
        raise RuleError("Price and target must be more than zero.")
    if not dish_tba and not dish.strip():
        raise RuleError("Enter the dish, or tick 'To be announced'.")
    deadline = deadline or default_deadline(night_date)
    title = title.strip() or f"Iftar {night_date.strftime('%d %b')}"
    dish = "" if dish_tba else dish.strip()

    if night is None:
        night = Night(masjid_id=masjid_id, title=title, date=night_date, dish=dish,
                      dish_tba=dish_tba, price=price, target=target, deadline=deadline)
        session.add(night)
        session.flush()
        log(session, masjid_id, "Post night", f"{title}: {target} plates at Rs {price}")
        session.commit()
        return night

    # ---- Editing ----
    has_donations = session.exec(select(Donation).where(Donation.night_id == night.id)).first() is not None
    if has_donations and price != night.price:
        raise RuleError("The price per plate is locked after the first donation.")
    counts = plate_counts(session, night)
    minimum = counts["verified"] + counts["pending"]
    if target < minimum:
        raise RuleError(f"Target cannot be below {minimum} (verified + pending plates).")

    dish_changed = (dish_tba != night.dish_tba) or (dish != night.dish)
    date_changed = night_date != night.date
    night.title, night.date, night.dish, night.dish_tba = title, night_date, dish, dish_tba
    night.price, night.target, night.deadline = price, target, deadline
    session.add(night)

    # On a dish or date change, tell every donor of this night.
    if dish_changed or date_changed:
        what = []
        if dish_changed:
            what.append(f"the dish is now {dish if not dish_tba else 'to be announced'}")
        if date_changed:
            what.append(f"the date is now {night_date.strftime('%a %d %b')}")
        for donor_id in donor_ids_for_night(session, night.id):
            notify(session, donor_id, f"Update for {title}: {' and '.join(what)}.")
    log(session, masjid_id, "Edit night", f"{title}: target {target}, price Rs {price}")
    session.commit()
    return night


def set_night_status(session: Session, night: Night, status: str) -> None:
    """Close, mark Served or Cancel a night. Cancelling marks donations 'Refund due'."""
    if status not in (NightStatus.OPEN, NightStatus.CLOSED, NightStatus.SERVED, NightStatus.CANCELLED):
        raise RuleError("Unknown status.")
    if night.status == NightStatus.CANCELLED:
        raise RuleError("This night is cancelled and cannot change again.")
    night.status = status
    session.add(night)
    if status == NightStatus.CANCELLED:
        for d in session.exec(select(Donation).where(Donation.night_id == night.id)).all():
            if d.status in (DonationStatus.PENDING, DonationStatus.VERIFIED):
                d.status = DonationStatus.REFUND_DUE
                session.add(d)
                notify(session, d.donor_id, f"{night.title} was cancelled. The masjid will refund you.")
            elif d.status == DonationStatus.HELD:
                d.status = DonationStatus.EXPIRED
                session.add(d)
    log(session, night.masjid_id, f"Night {status.lower()}", night.title)
    session.commit()


# ---------------- Masjid public stats ----------------
def plates_served_total(session: Session, masjid_id: int) -> int:
    nights = session.exec(select(Night).where(Night.masjid_id == masjid_id,
                                              Night.status == NightStatus.SERVED)).all()
    return sum(n.served or 0 for n in nights)


def rating(session: Session, masjid_id: int) -> tuple[float | None, int]:
    """(average stars rounded to 1 decimal, number of ratings)"""
    stars = [f.stars for f in session.exec(select(Feedback).where(Feedback.masjid_id == masjid_id)).all()]
    if not stars:
        return None, 0
    return round(sum(stars) / len(stars), 1), len(stars)


NEW_BADGE_UNTIL = 10  # served nights


def masjid_card(session: Session, masjid: Masjid) -> dict:
    """Everything a donor sees about a masjid on a card or profile."""
    served_nights = served_nights_count(session, masjid.id)
    avg, n = rating(session, masjid.id)
    return {
        "masjid": masjid,
        "is_new": served_nights < NEW_BADGE_UNTIL,
        "served_nights": served_nights,
        "plates_served": plates_served_total(session, masjid.id),
        "rating": avg, "rating_count": n,
    }


def upcoming_nights(session: Session, masjid_id: int) -> list[Night]:
    """Nights from today onward that are not Served or Cancelled, soonest first."""
    return session.exec(select(Night).where(
        Night.masjid_id == masjid_id, Night.date >= now().date(),
        Night.status.in_([NightStatus.OPEN, NightStatus.CLOSED]),
    ).order_by(Night.date)).all()


GALLERY = ["/static/img/gallery1.svg", "/static/img/gallery2.svg", "/static/img/gallery3.svg"]


def public_profile(session: Session, masjid: Masjid) -> dict:
    """Public masjid profile: card stats, 'Last Ramadan' gallery and comments."""
    comments = session.exec(select(Feedback).where(
        Feedback.masjid_id == masjid.id, Feedback.comment != ""
    ).order_by(Feedback.created_at.desc())).all()
    return {**masjid_card(session, masjid), "gallery": GALLERY, "comments": comments}


# ================= Phase 4: sponsor flow and donation review =================
HOLD_HOURS = 2


def hold_plates(session: Session, night: Night, donor_id: int, plates: int,
                dedication: str = "", hide_name: bool = False) -> Donation:
    """Donor chooses plates: create a Held donation for 2 hours (plates count as taken)."""
    expire_holds(session)
    if not accepts_donations(night):
        raise RuleError("Donations are closed for this night.")
    open_plates = plate_counts(session, night)["open"]
    if plates < 1:
        raise RuleError("Choose at least 1 plate.")
    if plates > open_plates:
        raise RuleError(f"Only {open_plates} plates are open for this night.")
    t = now()
    d = Donation(night_id=night.id, donor_id=donor_id, plates_requested=plates,
                 amount=plates * night.price, dedication=dedication.strip()[:200],
                 hide_name=hide_name, status=DonationStatus.HELD,
                 held_until=t + timedelta(hours=HOLD_HOURS), created_at=t)
    session.add(d)
    session.commit()
    session.refresh(d)
    return d


def transaction_id_used(session: Session, txn: str, except_id: int | None = None) -> bool:
    q = select(Donation).where(Donation.transaction_id == txn)
    if except_id:
        q = q.where(Donation.id != except_id)
    return session.exec(q).first() is not None


def submit_proof(session: Session, donation: Donation, receipt_path: str, transaction_id: str) -> None:
    """Upload receipt + transaction ID.

    Held (within 2 hours)  -> Pending
    Rejected (first time)  -> Pending again, marked resubmitted
    """
    expire_holds(session)
    session.refresh(donation)
    txn = transaction_id.strip().upper()
    if not txn:
        raise RuleError("Enter the transaction ID from your receipt.")
    if not receipt_path:
        raise RuleError("Upload a receipt image (or use the sample receipt).")

    if donation.status == DonationStatus.HELD:
        pass  # still inside the 2-hour hold
    elif donation.status == DonationStatus.REJECTED:
        if donation.resubmitted:
            raise RuleError("This donation was already resubmitted once.")
        night = session.get(Night, donation.night_id)
        if not accepts_donations(night):
            raise RuleError("Donations are closed for this night.")
        if donation.plates_requested > plate_counts(session, night)["open"]:
            raise RuleError("Those plates have been taken by other donors in the meantime.")
        donation.resubmitted = True
        donation.reject_reason = ""
    elif donation.status == DonationStatus.EXPIRED:
        raise RuleError("This hold expired after 2 hours and the plates were reopened. Please sponsor again.")
    else:
        raise RuleError("Proof has already been sent for this donation.")

    if transaction_id_used(session, txn, except_id=donation.id):
        raise RuleError("This transaction ID has already been used.")

    donation.transaction_id = txn
    donation.receipt_path = receipt_path
    donation.status = DonationStatus.PENDING
    session.add(donation)
    session.commit()


def donor_label(session: Session, donation: Donation) -> str:
    """Name shown to the masjid and on lists: the donor's name or 'Anonymous donor'."""
    if donation.hide_name:
        return "Anonymous donor"
    user = session.get(User, donation.donor_id)
    return user.name if user else "Donor"


def verify_donation(session: Session, donation: Donation, plates: int | None = None) -> None:
    """Masjid checked its own account. plates=None verifies all; a smaller number = 'Verify fewer'."""
    if donation.status != DonationStatus.PENDING:
        raise RuleError("Only Pending donations can be verified.")
    if plates is None:
        plates = donation.plates_requested
    if plates < 1 or plates > donation.plates_requested:
        raise RuleError(f"Enter a number between 1 and {donation.plates_requested}.")
    night = session.get(Night, donation.night_id)
    donation.plates_verified = plates
    donation.status = DonationStatus.VERIFIED
    session.add(donation)
    fewer = plates < donation.plates_requested
    notify(session, donation.donor_id,
           f"Your donation for {night.title} was verified: {plates} plate(s)"
           + (f" (of {donation.plates_requested} requested)." if fewer else ". JazakAllah khair!"))
    log(session, night.masjid_id, "Verify fewer" if fewer else "Verify",
        f"{donor_label(session, donation)}: {plates} plates, {donation.transaction_id}")
    session.commit()


def reject_donation(session: Session, donation: Donation, reason: str) -> None:
    if donation.status != DonationStatus.PENDING:
        raise RuleError("Only Pending donations can be rejected.")
    if not reason.strip():
        raise RuleError("A reason is required to reject a donation.")
    night = session.get(Night, donation.night_id)
    donation.status = DonationStatus.REJECTED
    donation.reject_reason = reason.strip()[:300]
    session.add(donation)
    notify(session, donation.donor_id,
           f"Your donation for {night.title} was rejected: {donation.reject_reason}")
    log(session, night.masjid_id, "Reject", f"{donor_label(session, donation)}: {donation.reject_reason}")
    session.commit()


# ================= Phase 5: RizqRelay (leftovers and reservations) =================
MAX_SERVINGS = 5          # normal receiver
MAX_SERVINGS_GROUP = 20   # Approved group phone
EXTENSION_MINUTES = 10


def clean_phone(phone: str, country: str = "PK") -> str:
    """International form, e.g. '0300-0000000' (Pakistan) -> '+923000000000'. '' if not valid."""
    return normalize_phone(phone, country) or ""


def expire_reservations(session: Session) -> None:
    """Reserved but not collected after collect_by -> Expired (servings go back to the masjid)."""
    t = now()
    for r in session.exec(select(Reservation).where(
        Reservation.status == ReservationStatus.RESERVED, Reservation.collect_by <= t
    )).all():
        r.status = ReservationStatus.EXPIRED
        session.add(r)
    session.commit()


def serving_counts(session: Session, post: LeftoverPost) -> dict:
    """servings_left = total - Reserved - Collected (the brief's formula).

    Servings of Expired reservations go back to the masjid, NOT the public feed,
    so the public can only reserve public_left = servings_left - returned.
    """
    rows = session.exec(select(Reservation).where(Reservation.post_id == post.id)).all()
    reserved = sum(r.servings for r in rows if r.status == ReservationStatus.RESERVED)
    collected = sum(r.servings for r in rows if r.status == ReservationStatus.COLLECTED)
    returned = sum(r.servings for r in rows if r.status == ReservationStatus.EXPIRED)
    servings_left = post.total_servings - reserved - collected
    return {"reserved": reserved, "collected": collected, "returned": returned,
            "servings_left": servings_left, "public_left": max(servings_left - returned, 0)}


def post_is_live(session: Session, post: LeftoverPost) -> bool:
    """On the public feed until no servings are left or collect_by has passed."""
    return serving_counts(session, post)["public_left"] > 0 and now() < post.collect_by


def can_reserve(post: LeftoverPost) -> bool:
    return now() < post.reserve_by


def post_masjid_id(session: Session, post: LeftoverPost) -> int:
    return session.get(Night, post.night_id).masjid_id


def create_post(session: Session, masjid_id: int, *, night_id: int, dish: str, total_servings: int,
                cooked_time: datetime, pickup_place: str, reserve_by: datetime,
                collect_by: datetime) -> LeftoverPost:
    night = session.get(Night, night_id)
    if night is None or night.masjid_id != masjid_id:
        raise RuleError("Choose one of your nights.")
    if total_servings < 1:
        raise RuleError("Servings must be at least 1.")
    if not dish.strip() or not pickup_place.strip():
        raise RuleError("Dish and pickup place are required.")
    if reserve_by <= now():
        raise RuleError("'Reserve by' must be in the future.")
    if collect_by <= reserve_by:
        raise RuleError("'Collect by' must be after 'Reserve by'.")
    post = LeftoverPost(night_id=night_id, dish=dish.strip(), total_servings=total_servings,
                        cooked_time=cooked_time, pickup_place=pickup_place.strip(),
                        reserve_by=reserve_by, collect_by=collect_by)
    session.add(post)
    log(session, masjid_id, "Post leftovers", f"{total_servings} servings of {post.dish}")
    session.commit()
    session.refresh(post)
    return post


def is_approved_group(session: Session, phone: str) -> bool:
    return session.exec(select(ApprovedGroup).where(ApprovedGroup.phone == phone)).first() is not None


def new_code(session: Session) -> str:
    """A unique one-time code like BL-4821."""
    while True:
        code = f"BL-{secrets.randbelow(9000) + 1000}"
        if session.exec(select(Reservation).where(Reservation.code == code)).first() is None:
            return code


def reserve(session: Session, post_id: int, phone: str, servings: int, country: str = "PK") -> Reservation:
    """Reserve servings ATOMICALLY.

    The first statement is a dummy UPDATE on the post row. In SQLite that takes the
    database write lock, so a second request for the same food waits here until we
    commit, and then re-checks servings_left. Only one of two requests for the
    last servings can succeed; the other gets 'Not available'.
    """
    expire_reservations(session)
    phone = clean_phone(phone, country)
    if not phone:
        raise RuleError("Enter a valid phone number, e.g. 0300 1234567 or +44 7700 900123.")
    limit = MAX_SERVINGS_GROUP if is_approved_group(session, phone) else MAX_SERVINGS
    if servings < 1 or servings > limit:
        raise RuleError(f"You can reserve 1 to {limit} servings.")

    try:
        # --- start of the locked transaction ---
        session.exec(text("UPDATE leftoverpost SET total_servings = total_servings WHERE id = :id")
                     .bindparams(id=post_id))
        post = session.get(LeftoverPost, post_id, populate_existing=True)
        if post is None or not can_reserve(post) or now() >= post.collect_by:
            raise RuleError("Not available. Reservations for this food are closed.")
        active = session.exec(select(Reservation).where(
            Reservation.post_id == post_id, Reservation.phone == phone,
            Reservation.status == ReservationStatus.RESERVED)).first()
        if active:
            raise RuleError(f"This phone already has an active reservation ({active.code}) for this food.")
        if servings > serving_counts(session, post)["public_left"]:
            raise RuleError("Not available. Someone reserved these servings just before you.")
        r = Reservation(post_id=post_id, phone=phone, servings=servings, code=new_code(session),
                        status=ReservationStatus.RESERVED, collect_by=post.collect_by, created_at=now())
        session.add(r)
        session.commit()  # --- releases the lock ---
    except Exception:
        session.rollback()
        raise
    session.refresh(r)
    return r


def collect(session: Session, masjid_id: int, code: str) -> Reservation:
    """Masjid enters the receiver's code at pickup."""
    expire_reservations(session)
    code = code.strip().upper()
    if code and not code.startswith("BL-"):
        code = "BL-" + code
    r = session.exec(select(Reservation).where(Reservation.code == code)).first()
    if r is None or post_masjid_id(session, session.get(LeftoverPost, r.post_id)) != masjid_id:
        raise RuleError(f"Code {code or '(empty)'} is not known.")
    if r.status == ReservationStatus.COLLECTED:
        raise RuleError(f"Code {code} was already collected.")
    if r.status == ReservationStatus.EXPIRED:
        raise RuleError(f"Code {code} has expired. The food was not collected in time.")
    r.status = ReservationStatus.COLLECTED
    session.add(r)
    log(session, masjid_id, "Collect", f"{code}: {r.servings} servings")
    session.commit()
    return r


def give_extra_time(session: Session, masjid_id: int, reservation: Reservation) -> None:
    """'Give 10 extra minutes': works ONCE per reservation."""
    expire_reservations(session)
    session.refresh(reservation)
    if reservation.status != ReservationStatus.RESERVED:
        raise RuleError("Extra time can only be given to an active reservation.")
    if reservation.extension_used:
        raise RuleError("Extra time was already given once for this reservation.")
    reservation.collect_by += timedelta(minutes=EXTENSION_MINUTES)
    reservation.extension_used = True
    session.add(reservation)
    log(session, masjid_id, "Extra 10 minutes", f"{reservation.code}: collect by {reservation.collect_by:%I:%M %p}")
    session.commit()


# ================= Phase 6: report, smart estimate, ratings =================
def suggested_plates(session: Session, masjid_id: int) -> int | None:
    """Plain arithmetic, NOT AI: average served on the last 3 Served nights, plus 5%, rounded up.

    Example: 150, 140, 160 -> average 150 -> +5% = 157.5 -> 158.
    Returns None when there are fewer than 3 Served nights.
    """
    nights = session.exec(select(Night).where(
        Night.masjid_id == masjid_id, Night.status == NightStatus.SERVED, Night.served != None  # noqa: E711
    ).order_by(Night.date.desc()).limit(3)).all()
    if len(nights) < 3:
        return None
    # Fractions avoid float rounding surprises (e.g. 100 * 1.05 = 105.00000000000001).
    value = Fraction(sum(n.served for n in nights), 3) * Fraction(105, 100)
    return math.ceil(value)


def collected_via_app(session: Session, night_id: int) -> int:
    """Servings collected with a code, for all leftover posts of this night."""
    total = 0
    for post in session.exec(select(LeftoverPost).where(LeftoverPost.night_id == night_id)).all():
        total += serving_counts(session, post)["collected"]
    return total


def save_report(session: Session, night: Night, *, cooked: int, served: int, collected: int,
                given_out: int, discarded: int) -> None:
    values = [cooked, served, collected, given_out, discarded]
    if any(v < 0 for v in values):
        raise RuleError("Numbers cannot be negative.")
    if served + collected + given_out + discarded > cooked:
        raise RuleError("Served + collected + given out + thrown away cannot be more than cooked.")
    night.cooked, night.served, night.collected_via_app = cooked, served, collected
    night.given_out, night.discarded = given_out, discarded
    session.add(night)
    log(session, night.masjid_id, "Night report", f"{night.title}: cooked {cooked}, served {served}")
    session.commit()


# ---------------- Feedback (1-5 stars + comment) ----------------
def can_rate_donation(session: Session, donation: Donation) -> bool:
    """Only a donor with a Verified donation to a Served night, once."""
    night = session.get(Night, donation.night_id)
    return (donation.status == DonationStatus.VERIFIED and night.status == NightStatus.SERVED
            and not already_rated(session, f"donation:{donation.id}"))


def can_rate_reservation(session: Session, reservation: Reservation) -> bool:
    """Only a receiver with a Collected reservation, once."""
    return (reservation.status == ReservationStatus.COLLECTED
            and not already_rated(session, f"reservation:{reservation.id}"))


def already_rated(session: Session, ref: str) -> bool:
    return session.exec(select(Feedback).where(Feedback.source_ref == ref)).first() is not None


def add_feedback(session: Session, masjid_id: int, author_type: str, ref: str, stars: int, comment: str) -> None:
    if stars < 1 or stars > 5:
        raise RuleError("Choose 1 to 5 stars.")
    session.add(Feedback(masjid_id=masjid_id, author_type=author_type, source_ref=ref,
                         stars=stars, comment=comment.strip()[:300], created_at=now()))
    session.commit()


def rate_donation(session: Session, donation: Donation, stars: int, comment: str) -> None:
    if not can_rate_donation(session, donation):
        raise RuleError("You can rate after your verified donation's night is served (once).")
    night = session.get(Night, donation.night_id)
    add_feedback(session, night.masjid_id, "donor", f"donation:{donation.id}", stars, comment)


def rate_reservation(session: Session, reservation: Reservation, stars: int, comment: str) -> None:
    if not can_rate_reservation(session, reservation):
        raise RuleError("You can rate once, after collecting your food.")
    masjid_id = post_masjid_id(session, session.get(LeftoverPost, reservation.post_id))
    add_feedback(session, masjid_id, "receiver", f"reservation:{reservation.id}", stars, comment)


# ================= International: countries, sorting, payment settings =================
def countries_with_masjids(session: Session) -> list[str]:
    return sorted({m.country for m in session.exec(select(Masjid).where(Masjid.approved == True)).all()})  # noqa: E712


def own_country_first(items: list, country_of, visitor_country: str) -> list:
    """Put things in the visitor's own country first, keep the rest in order."""
    return sorted(items, key=lambda i: country_of(i) != visitor_country)


def masjid_has_donations(session: Session, masjid_id: int) -> bool:
    return session.exec(select(Donation).join(Night).where(Night.masjid_id == masjid_id)).first() is not None


def update_masjid_settings(session: Session, masjid: Masjid, *, address: str, city: str, country: str,
                           currency: str, lat: float | None, lon: float | None, account_title: str,
                           bank_name: str, iban: str, swift: str, local_wallets: str) -> None:
    """Masjid edits its location, currency and payment details."""
    from countries import COUNTRIES, CURRENCIES, iban_is_valid
    if country not in COUNTRIES:
        raise RuleError("Choose a country from the list.")
    if currency not in CURRENCIES:
        raise RuleError("Choose a currency from the list.")
    if currency != masjid.currency and masjid_has_donations(session, masjid.id):
        raise RuleError("The currency is locked after the first donation, so past amounts stay correct.")
    if (lat is None) != (lon is None) or (lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180)):
        raise RuleError("Location must have both latitude and longitude, or neither.")
    iban = iban.replace(" ", "").upper()
    if iban and not iban_is_valid(iban):
        raise RuleError("That IBAN does not look right. Please check it for typos.")
    swift = swift.replace(" ", "").upper()
    if swift and not (len(swift) in (8, 11) and swift[:6].isalpha() and swift.isalnum()):
        raise RuleError("A SWIFT / BIC code has 8 or 11 letters and numbers, e.g. ABCDPKKA.")
    if not (iban or local_wallets.strip() or bank_name.strip()):
        raise RuleError("Add at least one way for donors to pay (IBAN, bank or local option).")
    masjid.address, masjid.city, masjid.country, masjid.currency = address.strip(), city.strip(), country, currency
    masjid.lat, masjid.lon = lat, lon
    masjid.account_title, masjid.bank_name, masjid.iban = account_title.strip(), bank_name.strip(), iban
    masjid.swift, masjid.local_wallets = swift, local_wallets.strip()
    session.add(masjid)
    log(session, masjid.id, "Edit settings", f"{city}, {country}, {currency}")
    session.commit()


# ================= Optional sign-in (name + phone, no password) =================
def sign_in(session: Session, name: str, phone: str, country: str) -> dict:
    """Checks the details and returns what we keep in the session. No password: this is a demo."""
    from countries import COUNTRIES
    name = " ".join(name.split())[:60]
    if not name:
        raise RuleError("Please enter your name.")
    if country not in COUNTRIES:
        raise RuleError("Choose your country from the list.")
    full = normalize_phone(phone, country)
    if not full:
        raise RuleError("Enter a valid phone number for your country.")
    return {"name": name, "phone": full, "country": country}


def donor_for(session: Session, me: dict) -> User:
    """The donor account for a signed-in person (created the first time)."""
    user = session.exec(select(User).where(User.phone == me["phone"], User.role == "donor")).first()
    if user is None:
        user = User(name=me["name"], phone=me["phone"], country=me["country"], role="donor")
    else:
        user.name = me["name"]
    session.add(user)
    session.commit()
    session.refresh(user)
    return user
