"""Business rules for BarakahLoop.

Every rule from the brief lives here, so the routes stay thin and the
rules are easy to test with pytest.
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlmodel import Session, func, select

from models import (
    ActivityLog, Donation, DonationStatus, Feedback, Masjid, Night, NightStatus,
    Notification, User,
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
