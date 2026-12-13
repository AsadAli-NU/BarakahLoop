"""Sample data for the demo.

seed_if_empty() runs when the app starts. reset_demo() wipes everything
and seeds again (used by the "Reset demo data" button).
All times are set RELATIVE TO NOW so the demo never looks "closed".
"""
from datetime import timedelta

from sqlalchemy import inspect
from sqlmodel import Session, select

from database import create_tables, drop_tables, engine
from models import (
    ApprovedGroup, Donation, DonationStatus, Feedback, LeftoverPost, Masjid,
    Night, NightStatus, User,
)
from countries import make_sample_iban
from services import log, now

SAMPLE_RECEIPT = "/static/img/sample_receipt.svg"



def seed(session: Session) -> None:
    t = now()
    today = t.date()

    # ---- Masjids ----
    # All payment details are SAMPLE values for the demo (IBANs only pass the format check).
    noor = Masjid(name="Masjid Al-Noor, Islamabad", address="Street 12, G-9/2, Islamabad",
                  area="G-9, Islamabad", approved=True, country="PK", city="Islamabad",
                  lat=33.6938, lon=73.0280, currency="PKR", timezone="Asia/Karachi",
                  account_title="Masjid Al-Noor Trust (SAMPLE)", bank_name="Sample Bank Pakistan",
                  iban=make_sample_iban("PK", "SAMP0000001234567890"), swift="SAMPPKKA",
                  local_wallets="Raast ID / Easypaisa / JazzCash: 0300-0000001 (SAMPLE)")
    bilal = Masjid(name="Masjid Bilal, Rawalpindi", address="Murree Road, Satellite Town, Rawalpindi",
                   area="Satellite Town, Rawalpindi", approved=True, country="PK", city="Rawalpindi",
                   lat=33.6413, lon=73.0712, currency="PKR", timezone="Asia/Karachi",
                   account_title="Masjid Bilal Committee (SAMPLE)", bank_name="Sample Bank Pakistan",
                   iban=make_sample_iban("PK", "SAMP0000009876543210"), swift="SAMPPKKA",
                   local_wallets="Easypaisa / JazzCash: 0300-0000002 (SAMPLE)")
    salam = Masjid(name="Masjid As-Salam, London", address="12 Sample Road, Whitechapel, London",
                   area="Whitechapel, London", approved=True, country="GB", city="London",
                   lat=51.5170, lon=-0.0650, currency="GBP", timezone="Europe/London",
                   account_title="As-Salam Community Trust (SAMPLE)", bank_name="Sample Bank UK",
                   iban=make_sample_iban("GB", "SAMP00000012345678"), swift="SAMPGB2L",
                   local_wallets="UK bank transfer: sort code 00-00-00, account 12345678 (SAMPLE)")
    rahman = Masjid(name="Masjid Ar-Rahman, Kuala Lumpur", address="Jalan Contoh 8, Kampung Baru, Kuala Lumpur",
                    area="Kampung Baru, Kuala Lumpur", approved=True, country="MY", city="Kuala Lumpur",
                    lat=3.1640, lon=101.7020, currency="MYR", timezone="Asia/Kuala_Lumpur",
                    account_title="Ar-Rahman Iftar Fund (SAMPLE)", bank_name="Sample Bank Malaysia",
                    swift="SAMPMYKL", local_wallets="DuitNow / bank account 0000 1234 5678 (SAMPLE)")
    huda = Masjid(name="Masjid Al-Huda, Toronto", address="45 Example Avenue, North York, Toronto",
                  area="North York, Toronto", approved=True, country="CA", city="Toronto",
                  lat=43.7615, lon=-79.4111, currency="CAD", timezone="America/Toronto",
                  account_title="Al-Huda Community Centre (SAMPLE)", bank_name="Sample Bank Canada",
                  swift="SAMPCATT", local_wallets="Interac e-Transfer: iftar@example.org (SAMPLE)")
    session.add_all([noor, bilal, salam, rahman, huda])

    # ---- Donor users (Omar is the demo donor) ----
    omar = User(name="Omar", phone="+923001111111", role="donor")
    ayesha = User(name="Ayesha", phone="+923002222222", role="donor")
    hamza = User(name="Hamza", phone="+923003333333", role="donor")
    fatima = User(name="Fatima", phone="+923004444444", role="donor")
    usman = User(name="Usman", phone="+923005555555", role="donor")
    zainab = User(name="Zainab", phone="+923006666666", role="donor")
    yusuf = User(name="Yusuf", phone="+447700900001", country="GB", role="donor")
    aminah = User(name="Aminah", phone="+60123000001", country="MY", role="donor")
    session.add_all([omar, ayesha, hamza, fatima, usman, zainab, yusuf, aminah])

    session.add(ApprovedGroup(name="Hostel Group", phone="+923000000000"))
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

    # ---- International sample nights (prices in each masjid's own currency) ----
    for m, title, dish, price, target, verified_by, verified in [
        (salam, "Night 12", "Lamb curry with rice", 4, 120, yusuf, 45),
        (rahman, "Night 12", "Nasi lemak", 8, 150, aminah, 60),
        (huda, "Night 12", "Chicken shawarma plates", 5, 100, None, 0),
    ]:
        n = Night(masjid_id=m.id, title=title, date=today, dish=dish, price=price, target=target,
                  deadline=t + timedelta(days=2), status=NightStatus.OPEN)
        session.add(n)
        session.flush()
        if verified_by:
            session.add(Donation(night_id=n.id, donor_id=verified_by.id, plates_requested=verified,
                                 plates_verified=verified, amount=verified * price,
                                 receipt_path=SAMPLE_RECEIPT, transaction_id=f"TXN-{m.country}-0001",
                                 status=DonationStatus.VERIFIED, created_at=t - timedelta(hours=3)))
        if m is salam:  # a live leftover post in London too
            session.add(LeftoverPost(
                night_id=n.id, dish="Lamb curry with rice", total_servings=20,
                cooked_time=t - timedelta(minutes=20), pickup_place="Masjid As-Salam, side entrance",
                reserve_by=t + timedelta(hours=1), collect_by=t + timedelta(hours=2)))

    log(session, noor.id, "Seed", "Demo data loaded")
    session.commit()


def schema_is_current() -> bool:
    """True if the database already has the newest columns (else we rebuild the demo data)."""
    columns = {c["name"] for c in inspect(engine).get_columns("masjid")} if inspect(engine).has_table("masjid") else set()
    return not columns or {"currency", "iban", "timezone"} <= columns


def seed_if_empty() -> None:
    if not schema_is_current():
        drop_tables()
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
