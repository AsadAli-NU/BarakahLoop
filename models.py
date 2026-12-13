"""Database tables for BarakahLoop (SQLModel = SQLAlchemy + Pydantic).

All datetimes are stored as "naive" Pakistan time (Asia/Karachi).
Use services.now() to get the current time in the same format.
"""
from datetime import date

from pydantic import NaiveDatetime  # stored without timezone (Pakistan time)
from typing import Optional

from sqlmodel import Field, SQLModel


# ---------- Status values (plain strings keep the database easy to read) ----------
class NightStatus:
    OPEN = "Open"
    CLOSED = "Closed"
    SERVED = "Served"
    CANCELLED = "Cancelled"


class DonationStatus:
    HELD = "Held"
    PENDING = "Pending"
    VERIFIED = "Verified"
    REJECTED = "Rejected"
    EXPIRED = "Expired"
    REFUND_DUE = "Refund due"


class ReservationStatus:
    RESERVED = "Reserved"
    COLLECTED = "Collected"
    EXPIRED = "Expired"


# ---------- Tables ----------
class Masjid(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    address: str
    area: str = ""
    approved: bool = True
    # ---- Location ----
    country: str = "PK"          # ISO code, see countries.py
    city: str = ""
    lat: Optional[float] = None  # used for "Near me" (distance is worked out in the browser)
    lon: Optional[float] = None
    timezone: str = "Asia/Karachi"  # times are shown to visitors in the masjid's local time
    # ---- Money: prices are in the masjid's own currency ----
    currency: str = "PKR"
    # ---- Payment details shown to donors. The app never holds money. ----
    account_title: str = ""
    bank_name: str = ""
    iban: str = ""               # for international transfers
    swift: str = ""              # SWIFT / BIC code of the bank
    local_wallets: str = ""      # e.g. Raast ID, Easypaisa, JazzCash
    # served_nights_count is computed in services.served_nights_count()


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    phone: str = ""   # international form, e.g. +923001234567
    country: str = "PK"
    role: str  # "donor" (masjid and receiver roles need no user row)


class ApprovedGroup(SQLModel, table=True):
    """A trusted group (e.g. a hostel) whose phone may reserve up to 20 servings."""
    id: Optional[int] = Field(default=None, primary_key=True)
    name: str
    phone: str = Field(unique=True)


class Night(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    masjid_id: int = Field(foreign_key="masjid.id")
    title: str = ""  # e.g. "Night 12"
    date: date
    dish: str = ""
    dish_tba: bool = False
    price: int  # per plate, in the masjid's currency (whole units)
    target: int  # plates
    deadline: NaiveDatetime  # last moment to start a donation
    status: str = NightStatus.OPEN
    # Night report numbers (typed in by the masjid after iftar)
    cooked: Optional[int] = None
    served: Optional[int] = None
    collected_via_app: Optional[int] = None
    given_out: Optional[int] = None
    discarded: Optional[int] = None


class Donation(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    night_id: int = Field(foreign_key="night.id")
    donor_id: int = Field(foreign_key="user.id")
    plates_requested: int
    plates_verified: Optional[int] = None
    amount: int  # plates_requested x price, in the masjid's currency
    dedication: str = ""
    hide_name: bool = False
    receipt_path: str = ""
    transaction_id: Optional[str] = Field(default=None, unique=True)
    status: str = DonationStatus.HELD
    reject_reason: str = ""
    resubmitted: bool = False
    held_until: Optional[NaiveDatetime] = None
    created_at: NaiveDatetime


class LeftoverPost(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    night_id: int = Field(foreign_key="night.id")
    dish: str
    total_servings: int
    cooked_time: NaiveDatetime
    pickup_place: str
    reserve_by: NaiveDatetime
    collect_by: NaiveDatetime


class Reservation(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    post_id: int = Field(foreign_key="leftoverpost.id")
    phone: str  # international form, e.g. +923001234567
    servings: int
    code: str = Field(unique=True)  # format BL-NNNN
    status: str = ReservationStatus.RESERVED
    collect_by: NaiveDatetime
    extension_used: bool = False
    created_at: NaiveDatetime


class Feedback(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    masjid_id: int = Field(foreign_key="masjid.id")
    author_type: str  # "donor" or "receiver"
    # Which donation / reservation earned the right to leave feedback (stops duplicates)
    source_ref: str = ""
    stars: int
    comment: str = ""
    created_at: NaiveDatetime


class Notification(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id")
    message: str
    created_at: NaiveDatetime


class ActivityLog(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    masjid_id: int = Field(foreign_key="masjid.id")
    action: str
    detail: str = ""
    created_at: NaiveDatetime
