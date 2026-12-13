"""Sample data for the demo.

seed_if_empty() runs when the app starts. reset_demo() wipes everything
and seeds again (used by the "Reset demo data" button).
All times are set RELATIVE TO NOW so the demo never looks "closed".
"""
from datetime import timedelta

from sqlmodel import Session, select

from database import create_tables, drop_tables, engine
from models import (
    ApprovedGroup, Donation, DonationStatus, Feedback, LeftoverPost, Masjid,
    Night, NightStatus, User,
)
from services import log, now

SAMPLE_RECEIPT = "/static/img/sample_receipt.svg"
SAMPLE_PAYMENT = (
    "SAMPLE DETAILS - for the demo only\n"
    "Bank transfer: Sample Bank, Account title: {name}, Account no. 0000-0000-1234\n"
    "Raast ID / Easypaisa / JazzCash: 0300-0000001"
)


def seed(session: Session) -> None:
    t = now()
    today = t.date()

    # ---- Masjids ----
    noor = Masjid(name="Masjid Al-Noor, Islamabad", address="Street 12, G-9/2, Islamabad",
                  area="G-9, Islamabad", approved=True,
                  payment_details=SAMPLE_PAYMENT.format(name="Masjid Al-Noor"))
    bilal = Masjid(name="Masjid Bilal, Rawalpindi", address="Murree Road, Satellite Town, Rawalpindi",
                   area="Satellite Town, Rawalpindi", approved=True,
                   payment_details=SAMPLE_PAYMENT.format(name="Masjid Bilal"))
    session.add_all([noor, bilal])

    # ---- Donor users (Omar is the demo donor) ----
    omar = User(name="Omar", phone="0300-1111111", role="donor")
    ayesha = User(name="Ayesha", phone="0300-2222222", role="donor")
    hamza = User(name="Hamza", phone="0300-3333333", role="donor")
    fatima = User(name="Fatima", phone="0300-4444444", role="donor")
    usman = User(name="Usman", phone="0300-5555555", role="donor")
    zainab = User(name="Zainab", phone="0300-6666666", role="donor")
    session.add_all([omar, ayesha, hamza, fatima, usman, zainab])

    session.add(ApprovedGroup(name="Hostel Group", phone="0300-0000000"))
    session.flush()  # gives every row its id

    # ---- Six past Served nights at Al-Noor (the last three served 150, 140, 160) ----
    served_numbers = [120, 135, 130, 150, 140, 160]
    for i, served in enumerate(served_numbers):
        night_date = today - timedelta(days=6 - i)
        session.add(Night(
            masjid_id=noor.id, title=f"Night {6 + i}", date=night_date,
            dish=["Chicken Pulao", "Daal Chawal", "Aloo Keema", "Chicken Biryani",
                  "Chana Pulao", "Beef Qorma with Naan"][i],
            price=300, target=served + 10,
            deadline=t - timedelta(days=6 - i, hours=4),
            status=NightStatus.SERVED,
            cooked=served + 10, served=served, collected_via_app=6,
            given_out=4, discarded=0,
        ))

    # ---- Night 12 (tonight): Chicken Biryani, Rs 300, target 200 ----
    night12 = Night(masjid_id=noor.id, title="Night 12", date=today, dish="Chicken Biryani",
                    price=300, target=200, deadline=t + timedelta(days=2),
                    status=NightStatus.OPEN)
    # ---- Night 13 (tomorrow): dish to be announced ----
    night13 = Night(masjid_id=noor.id, title="Night 13", date=today + timedelta(days=1),
                    dish="", dish_tba=True, price=300, target=200,
                    deadline=t + timedelta(days=2), status=NightStatus.OPEN)
    session.add_all([night12, night13])
    session.flush()

    # ---- Night 12 donations: 150 Verified, 20 Pending (two donations), 30 open ----
    def donation(user, plates, status, txn, **extra):
        session.add(Donation(
            night_id=night12.id, donor_id=user.id, plates_requested=plates,
            plates_verified=plates if status == DonationStatus.VERIFIED else None,
            amount=plates * night12.price, receipt_path=SAMPLE_RECEIPT,
            transaction_id=txn, status=status,
            created_at=t - timedelta(hours=5), **extra,
        ))

    donation(omar, 20, DonationStatus.VERIFIED, "TXN-100001", dedication="In memory of my father")
    donation(ayesha, 50, DonationStatus.VERIFIED, "TXN-100002")
    donation(hamza, 50, DonationStatus.VERIFIED, "TXN-100003", hide_name=True)
    donation(zainab, 30, DonationStatus.VERIFIED, "TXN-100004")
    donation(fatima, 10, DonationStatus.PENDING, "TXN-100005")
    donation(usman, 10, DonationStatus.PENDING, "TXN-100006", dedication="For my parents")

    # ---- One live leftover post at Al-Noor ----
    session.add(LeftoverPost(
        night_id=night12.id, dish="Chicken Biryani", total_servings=30,
        cooked_time=t - timedelta(minutes=30), pickup_place="Masjid Al-Noor, back gate (Street 12)",
        reserve_by=t + timedelta(hours=1), collect_by=t + timedelta(hours=2),
    ))

    # ---- Ratings for Al-Noor: average 4.6 (5 ratings, 3 with comments) ----
    for stars, comment, who in [
        (5, "Food was fresh and the pickup was quick.", "receiver"),
        (5, "Clear updates on how many plates were funded.", "donor"),
        (5, "", "donor"),
        (4, "Very organised, the code system works well.", "receiver"),
        (4, "", "receiver"),
    ]:
        session.add(Feedback(masjid_id=noor.id, author_type=who, stars=stars,
                             comment=comment, source_ref="seed", created_at=t - timedelta(days=1)))

    log(session, noor.id, "Seed", "Demo data loaded")
    session.commit()


def seed_if_empty() -> None:
    create_tables()
    with Session(engine) as session:
        if session.exec(select(Masjid)).first() is None:
            seed(session)


def reset_demo() -> None:
    drop_tables()
    create_tables()
    with Session(engine) as session:
        seed(session)


def demo_ids(session: Session) -> dict:
    """Ids of the demo masjid (Al-Noor) and the demo donor (Omar)."""
    noor = session.exec(select(Masjid).where(Masjid.name.startswith("Masjid Al-Noor"))).first()
    omar = session.exec(select(User).where(User.name == "Omar")).first()
    return {"masjid_id": noor.id, "donor_id": omar.id}
