"""Business rules for BarakahLoop.

Every rule from the brief lives here, so the routes stay thin and the
rules are easy to test with pytest.
"""
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from sqlmodel import Session, func, select

from models import (
    ActivityLog, Donation, DonationStatus, Feedback, Masjid, Night, NightStatus,
    Notification,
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
