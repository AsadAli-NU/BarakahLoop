"""Business rules for BarakahLoop.

Every rule from the brief lives here, so the routes stay thin and the
rules are easy to test with pytest.
"""
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlmodel import Session, func, select

from models import ActivityLog, Masjid, Night, NightStatus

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
